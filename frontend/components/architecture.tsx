"use client";

import dagre from "@dagrejs/dagre";
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  ReactFlowProvider,
  applyNodeChanges,
  useReactFlow,
  type Edge,
  type Node,
  type NodeChange,
  type NodeProps,
} from "@xyflow/react";
import {
  Box,
  CircleHelp,
  FileCode2,
  Focus,
  Layers3,
  Maximize,
  Search,
  Workflow,
} from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import type { Analysis, Impact, Plan, Severity } from "@/lib/api";
import { severityOrder } from "@/lib/api";
import "@xyflow/react/dist/style.css";

export type GraphMode = "architecture" | "risk" | "impact" | "progress";
const modes: { id: GraphMode; label: string; icon: typeof Workflow }[] = [
  { id: "architecture", label: "Architecture", icon: Workflow },
  { id: "risk", label: "Risk", icon: CircleHelp },
  { id: "impact", label: "Impact", icon: Focus },
  { id: "progress", label: "Progress", icon: Layers3 },
];

type GraphNode = Node<
  {
    label: string;
    meta: string;
    tone: string;
    faded: boolean;
    group: boolean;
    focused: boolean;
  },
  "module"
>;
const width = 154;
const height = 68;

function ModuleNode({ data, selected }: NodeProps<GraphNode>) {
  const risk = data.tone === "high" || data.tone === "medium";
  return (
    <div
      className={
        "module-node tone-" +
        data.tone +
        (data.faded ? " faded" : "") +
        (selected || data.focused ? " focused" : "")
      }
    >
      <Handle type="target" position={Position.Left} />
      <div className="node-icon">
        {data.group ? <Box size={14} /> : <FileCode2 size={14} />}
      </div>
      <div className="node-label">
        <strong>{data.label}</strong>
        <small>{data.meta}</small>
        {risk && <span className="node-risk">{data.tone} risk</span>}
      </div>
      {!risk && data.tone !== "none" && <span className="node-dot" />}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

const nodeTypes = { module: ModuleNode };
const groupName = (path: string) => {
  const parts = path.split("/");
  if (parts.length < 2) return "Root";
  return parts[0] === "src" && parts.length > 2
    ? parts.slice(0, 2).join("/")
    : parts[0];
};

export function graphData(
  analysis: Analysis,
  mode: GraphMode,
  selected: string | null,
  impact: Impact | null,
  plans: Plan[],
  search: string,
  severity: Severity | "all",
  collapsed: Set<string>,
) {
  const risk = new Map<string, Severity>();
  for (const issue of analysis.findings) {
    const previous = risk.get(issue.path);
    if (
      !previous ||
      severityOrder.indexOf(issue.severity) < severityOrder.indexOf(previous)
    )
      risk.set(issue.path, issue.severity);
  }
  const matches = new Set(
    analysis.findings
      .filter((item) => item.severity === severity)
      .map((item) => item.path),
  );
  const progress = new Map<string, string>();
  for (const plan of [...plans].reverse()) {
    if (["rejected", "rolled_back"].includes(plan.status)) continue;
    for (const file of plan.plan.affected_files) {
      const changed = plan.changes.some((change) => change.path === file);
      const status =
        plan.status === "draft"
          ? "pending"
          : plan.status === "ready"
            ? "proposed"
            : plan.status;
      if (changed || ["pending", "proposed", "applying"].includes(status))
        progress.set(file, status);
    }
  }
  const related = new Set([selected, ...(impact?.transitive ?? [])]);
  const nodes = new Map<string, GraphNode>();
  const references = new Map<string, string>();
  const count = new Map<string, number>();
  for (const file of analysis.nodes) {
    if (severity !== "all" && !matches.has(file.id)) continue;
    if (search && !file.id.toLowerCase().includes(search.toLowerCase().trim()))
      continue;
    const group = groupName(file.id);
    const grouped = collapsed.has(group) && !search;
    const id = grouped ? "group:" + group : file.id;
    references.set(file.id, id);
    count.set(id, (count.get(id) ?? 0) + 1);
    const previous = nodes.get(id);
    const priority = risk.get(file.id);
    let tone: string = "none";
    if (mode === "risk" || mode === "architecture") tone = priority ?? "none";
    if (mode === "progress") tone = progress.get(file.id) ?? "none";
    if (mode === "impact" && related.has(file.id)) tone = "impact";
    if (previous && tone === "none") tone = previous.data.tone;
    if (
      previous &&
      severityOrder.includes(previous.data.tone as Severity) &&
      severityOrder.includes(tone as Severity) &&
      severityOrder.indexOf(previous.data.tone as Severity) <
        severityOrder.indexOf(tone as Severity)
    )
      tone = previous.data.tone;
    nodes.set(id, {
      id,
      type: "module",
      position: { x: 0, y: 0 },
      selected: id === selected,
      width,
      height,
      ariaLabel:
        (grouped ? group + " module group" : file.id) +
        (tone === "none" ? "" : " · " + tone),
      data: {
        label: grouped ? group : file.label,
        meta: grouped
          ? count.get(id) + " files"
          : file.id.includes("/")
            ? file.id.slice(0, file.id.lastIndexOf("/"))
            : "Root",
        tone,
        group: grouped,
        focused: id === selected,
        faded:
          mode === "impact" &&
          !!selected &&
          !related.has(file.id) &&
          (previous?.data.faded ?? true),
      },
    });
  }
  const graph = new dagre.graphlib.Graph();
  graph.setDefaultEdgeLabel(() => ({}));
  graph.setGraph({
    rankdir: "LR",
    ranksep: 43,
    nodesep: 35,
    edgesep: 12,
    marginx: 15,
    marginy: 15,
  });
  nodes.forEach((_, id) => graph.setNode(id, { width, height }));
  const edges = new Map<string, Edge>();
  for (const link of analysis.edges) {
    const source = references.get(link.source);
    const target = references.get(link.target);
    if (
      !source ||
      !target ||
      (source === target && source.startsWith("group:"))
    )
      continue;
    const id = source + "→" + target;
    const highlighted =
      source === selected ||
      target === selected ||
      (mode === "impact" && related.has(source) && related.has(target));
    const circular =
      link.circular || edges.get(id)?.className?.includes("cycle");
    graph.setEdge(source, target);
    edges.set(id, {
      id,
      source,
      target,
      type: "smoothstep",
      className:
        (circular ? "edge-cycle " : "") + (highlighted ? "edge-selected" : ""),
      style: {
        opacity: mode === "impact" && selected && !highlighted ? 0.19 : 1,
      },
    });
  }
  dagre.layout(graph);
  return {
    nodes: Array.from(nodes.values()).map((node) => {
      const point = graph.node(node.id) as { x: number; y: number };
      return {
        ...node,
        position: { x: point.x - width / 2, y: point.y - height / 2 },
      };
    }),
    edges: Array.from(edges.values()),
  };
}

type Props = {
  analysis: Analysis;
  selected: string | null;
  impact: Impact | null;
  plans: Plan[];
  select: (path: string | null) => void;
  query: string;
  setQuery: (value: string) => void;
};

function GraphCanvas({
  analysis,
  selected,
  impact,
  plans,
  select,
  query,
  setQuery,
}: Props) {
  const [mode, setMode] = useState<GraphMode>("architecture");
  const [severity, setSeverity] = useState<Severity | "all">("all");
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [positions, setPositions] = useState<
    Record<string, { x: number; y: number }>
  >({});
  const [groupsOpen, setGroupsOpen] = useState(false);
  const { fitView } = useReactFlow<GraphNode>();
  const groups = useMemo(
    () => [...new Set(analysis.nodes.map((item) => groupName(item.id)))].sort(),
    [analysis.nodes],
  );
  const data = useMemo(
    () =>
      graphData(
        analysis,
        mode,
        selected,
        impact,
        plans,
        query,
        severity,
        collapsed,
      ),
    [analysis, mode, selected, impact, plans, query, severity, collapsed],
  );
  const nodes = data.nodes.map((node) =>
    positions[node.id] ? { ...node, position: positions[node.id] } : node,
  );

  const onNodeChange = useCallback(
    (changes: NodeChange<GraphNode>[]) => {
      if (
        !changes.some((change) => change.type === "position" && change.position)
      )
        return;
      setPositions((previous) => {
        const current = data.nodes.map((node) =>
          previous[node.id] ? { ...node, position: previous[node.id] } : node,
        );
        const after = applyNodeChanges(
          changes.filter((change) => change.type === "position"),
          current,
        );
        return {
          ...previous,
          ...Object.fromEntries(after.map((node) => [node.id, node.position])),
        };
      });
    },
    [data.nodes],
  );

  function recenter() {
    requestAnimationFrame(() =>
      requestAnimationFrame(
        () => void fitView({ padding: 0.1, maxZoom: 1.1, duration: 230 }),
      ),
    );
  }

  function toggleGroup(group: string) {
    setCollapsed((previous) => {
      const next = new Set(previous);
      if (next.has(group)) next.delete(group);
      else next.add(group);
      return next;
    });
    setPositions({});
    recenter();
  }

  return (
    <div className="graph-shell">
      <div className="graph-toolbar">
        <div className="view-tabs" aria-label="Graph mode">
          {modes.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              className={mode === id ? "on" : ""}
              aria-pressed={mode === id}
              onClick={() => setMode(id)}
            >
              <Icon size={15} />
              {label}
            </button>
          ))}
        </div>
        <div className="graph-filters">
          <label className="graph-search">
            <Search size={15} />
            <input
              aria-label="Search files"
              value={query}
              placeholder="Find file"
              onChange={(event) => {
                setQuery(event.target.value);
                setPositions({});
                recenter();
              }}
            />
          </label>
          <select
            aria-label="Filter by severity"
            value={severity}
            onChange={(event) => {
              setSeverity(event.target.value as Severity | "all");
              setPositions({});
              recenter();
            }}
          >
            <option value="all">All severities</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
          <div className="group-anchor">
            <button
              className="icon-btn"
              title="Module groups"
              aria-label="Module groups"
              aria-expanded={groupsOpen}
              onClick={() => setGroupsOpen(!groupsOpen)}
            >
              <Layers3 size={17} />
            </button>
            {groupsOpen && (
              <div className="group-menu">
                {groups.map((group) => (
                  <label key={group}>
                    <input
                      type="checkbox"
                      checked={collapsed.has(group)}
                      onChange={() => toggleGroup(group)}
                    />{" "}
                    Collapse {group}
                  </label>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
      <div
        className="graph-area"
        onKeyDownCapture={(event) => {
          if (event.key !== "Enter" || !(event.target instanceof HTMLElement))
            return;
          const id =
            event.target.closest<HTMLElement>(".react-flow__node")?.dataset.id;
          if (!id) return;
          event.preventDefault();
          event.stopPropagation();
          if (id.startsWith("group:")) toggleGroup(id.slice(6));
          else select(id);
        }}
      >
        <ReactFlow
          nodes={nodes}
          edges={data.edges}
          nodeTypes={nodeTypes}
          minZoom={0.12}
          maxZoom={2}
          onNodesChange={onNodeChange}
          onNodeClick={(_, node) =>
            node.data.group ? toggleGroup(node.id.slice(6)) : select(node.id)
          }
          onPaneClick={() => select(null)}
          onNodeDoubleClick={(_, node) => !node.data.group && select(node.id)}
          onNodeDragStop={(_, node) =>
            setPositions((previous) => ({
              ...previous,
              [node.id]: node.position,
            }))
          }
          fitView
          fitViewOptions={{ padding: 0.1, maxZoom: 1.1 }}
          nodesConnectable={false}
          edgesFocusable={false}
          onlyRenderVisibleElements={analysis.nodes.length > 100}
        >
          <Background
            variant={BackgroundVariant.Dots}
            gap={19}
            size={1.1}
            color="var(--dot-grid)"
          />
          <Controls
            position="bottom-left"
            showInteractive={false}
            showFitView={false}
          />
          <MiniMap
            position="bottom-right"
            pannable
            zoomable
            nodeColor="var(--mini-node)"
            maskColor="var(--mini-mask)"
            ariaLabel="Graph minimap"
          />
        </ReactFlow>
        <button
          className="icon-btn fit-button"
          aria-label="Fit graph to view"
          title="Fit graph to view"
          onClick={recenter}
        >
          <Maximize size={16} />
        </button>
        {!nodes.length && (
          <div className="graph-no-results">No files match these filters.</div>
        )}
      </div>
      <div className="graph-footer">
        <span>
          <span className="signal" /> {nodes.length}{" "}
          {nodes.length === 1 ? "node" : "nodes"}{" "}
          <span className="middot">·</span> {data.edges.length} connections
        </span>
        <span className="graph-legend">
          <i /> Dependency <i className="cycle" /> Circular dependency
        </span>
      </div>
    </div>
  );
}

export default function ArchitectureGraph(props: Props) {
  return (
    <ReactFlowProvider>
      <GraphCanvas {...props} />
    </ReactFlowProvider>
  );
}
