"use client";

import {
  Activity,
  AlertCircle,
  ArrowDownToLine,
  Box,
  ChevronDown,
  ChevronRight,
  CircleDot,
  ClipboardList,
  Code2,
  FileCode2,
  FileText,
  FolderGit2,
  GitBranch,
  GitCompare,
  GitFork,
  Layers3,
  LoaderCircle,
  Menu,
  Moon,
  PanelLeftClose,
  PanelRightClose,
  Plus,
  Settings2,
  Sun,
  Terminal,
  Trash2,
  Workflow,
  X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import ArchitectureGraph from "@/components/architecture";
import {
  Button,
  ChangesView,
  Empty,
  Execution,
  FindingList,
  Overview,
  PlanView,
  Reports,
  SettingsView,
  Severity,
  SourceEditor,
} from "@/components/views";
import {
  api,
  counts,
  type Demo,
  type Detail,
  type Finding,
  type Impact,
  type Job,
  type Plan,
  type Project,
  type Settings,
} from "@/lib/api";

const navigation = [
  {
    id: "overview",
    label: "Overview",
    icon: Layers3,
    description: "Repository inventory and deterministic findings.",
  },
  {
    id: "architecture",
    label: "Architecture",
    icon: Workflow,
    description:
      "Trace dependencies and inspect the files that shape this repository.",
  },
  {
    id: "plan",
    label: "Modernization plan",
    icon: ClipboardList,
    description: "Review the proposed scope, risks, and verification strategy.",
  },
  {
    id: "changes",
    label: "Code changes",
    icon: GitCompare,
    description:
      "Review proposed source edits before they reach the isolated workspace.",
  },
  {
    id: "execution",
    label: "Execution",
    icon: Terminal,
    description:
      "Follow isolated runs and compare baseline checks with the modified snapshot.",
  },
  {
    id: "reports",
    label: "Reports",
    icon: FileText,
    description:
      "Review measured outcomes and export the verification evidence.",
  },
  {
    id: "settings",
    label: "Settings",
    icon: Settings2,
    description: "Manage local runtime connections and workspace preferences.",
  },
] as const;
type View = (typeof navigation)[number]["id"];
type ModalName = "import" | "plan" | "source" | "delete" | "rollback" | null;

function Dialog({
  title,
  close,
  children,
  wide,
}: {
  title: string;
  close: () => void;
  children: React.ReactNode;
  wide?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      className={wide ? "wide-dialog" : ""}
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
    >
      <div className="dialog-head">
        <h2>{title}</h2>
        <button className="icon-btn" aria-label="Close dialog" onClick={close}>
          <X size={19} />
        </button>
      </div>
      {children}
    </dialog>
  );
}

function Inspector({
  project,
  path,
  selectedFinding,
  impact,
  content,
  choose,
  chooseFinding,
  close,
  openSource,
  plan,
}: {
  project: Detail;
  path: string | null;
  selectedFinding: Finding | null;
  impact: Impact | null;
  content: string | null;
  choose: (path: string) => void;
  chooseFinding: (finding: Finding) => void;
  close: () => void;
  openSource: (path: string, line?: number) => void;
  plan?: () => void;
}) {
  const node = project.analysis.nodes.find((item) => item.id === path);
  const issues = project.analysis.findings.filter((item) => item.path === path);
  const [tab, setTab] = useState<"details" | "findings">("details");
  if (!path)
    return (
      <aside className="inspector" aria-label="File inspector">
        <div className="inspector-header">
          <span>
            <Box size={15} /> Inspector
          </span>
          <button
            aria-label="Close inspector"
            className="icon-btn"
            onClick={close}
          >
            <PanelRightClose size={16} />
          </button>
        </div>
        <Empty
          title="Select a file"
          detail="Inspect its source, findings, and connected files."
          icon={FileCode2}
        />
        <div className="inspector-section">
          <div className="inspector-label">Repository findings</div>
          <FindingList
            findings={project.analysis.findings.slice(0, 5)}
            select={chooseFinding}
          />
        </div>
      </aside>
    );
  return (
    <aside className="inspector" aria-label="File inspector">
      <div className="inspector-header">
        <span>
          <Box size={15} /> Inspector
        </span>
        <button
          aria-label="Close inspector"
          className="icon-btn"
          onClick={close}
        >
          <PanelRightClose size={16} />
        </button>
      </div>
      <div className="inspector-file">
        <div className="inspector-file-icon">
          <FileCode2 size={20} />
        </div>
        <div>
          <h2>{node?.label ?? path.split("/").at(-1)}</h2>
          <p title={path}>{path}</p>
        </div>
      </div>
      <div className="inspector-tabs">
        <button
          className={tab === "details" && !selectedFinding ? "active" : ""}
          onClick={() => {
            setTab("details");
            choose(path);
          }}
        >
          Details
        </button>
        <button
          className={tab === "findings" || selectedFinding ? "active" : ""}
          onClick={() => setTab("findings")}
        >
          Findings <span>{issues.length}</span>
        </button>
      </div>
      {tab === "findings" || selectedFinding ? (
        <div className="inspector-section">
          {selectedFinding && (
            <div className="finding-detail">
              <Severity value={selectedFinding.severity} />
              <h3>{selectedFinding.title}</h3>
              <p>{selectedFinding.evidence}</p>
              <p>{selectedFinding.recommendation}</p>
              <small>
                {selectedFinding.method} · Lines {selectedFinding.line}–
                {selectedFinding.end_line}
              </small>
              <Button onClick={() => openSource(path, selectedFinding.line)}>
                <Code2 size={14} /> View line
              </Button>
            </div>
          )}
          <FindingList findings={issues} select={chooseFinding} />
        </div>
      ) : (
        <>
          <div className="inspector-section">
            <div className="inspector-label">File metadata</div>
            <dl className="file-meta">
              <dt>Language</dt>
              <dd>{node ? "JavaScript" : "JSON"}</dd>
              <dt>Lines of code</dt>
              <dd>{node?.lines ?? content?.split("\n").length ?? "—"}</dd>
              <dt>Symbols</dt>
              <dd>{node?.symbols.length ?? 0}</dd>
            </dl>
          </div>
          {impact && (
            <div className="inspector-section">
              <div className="inspector-label">Dependencies</div>
              <dl className="file-meta">
                <dt>Incoming</dt>
                <dd>{impact.incoming.length}</dd>
                <dt>Outgoing</dt>
                <dd>{impact.outgoing.length}</dd>
                <dt>Transitive dependents</dt>
                <dd>{impact.transitive.length}</dd>
              </dl>
              <div className="related">
                {[...new Set([...impact.incoming, ...impact.outgoing])].map(
                  (file) => (
                    <button onClick={() => choose(file)} key={file}>
                      <GitFork size={13} />
                      {file.split("/").at(-1)}
                    </button>
                  ),
                )}
              </div>
            </div>
          )}
          {!!node?.symbols.length && (
            <div className="inspector-section">
              <div className="inspector-label">Symbols</div>
              <div className="related">
                {node.symbols.map((symbol, i) => (
                  <button
                    key={symbol.name + i}
                    onClick={() => openSource(path, symbol.line)}
                  >
                    <CircleDot size={12} />
                    {symbol.name}
                    {symbol.exported ? " · export" : ""}
                  </button>
                ))}
              </div>
            </div>
          )}
          {content !== null && (
            <div className="inspector-section">
              <div className="inspector-label">Source preview</div>
              <pre className="preview-code">
                {content.split("\n").slice(0, 7).join("\n")}
              </pre>
              <Button onClick={() => openSource(path)}>
                <Code2 size={14} /> Open source
              </Button>
            </div>
          )}
        </>
      )}
      {plan && <div className="inspector-actions">
        <Button
          primary
          onClick={plan}
          disabled={
            node?.test ||
            project.plans.some(
              (item) =>
                item.id === project.active_plan && item.status !== "verified",
            )
          }
        >
          <ClipboardList size={15} /> Plan modernization
        </Button>
      </div>}
    </aside>
  );
}

export default function Home() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [demos, setDemos] = useState<Demo[]>([]);
  const [project, setProject] = useState<Detail | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [view, setView] = useState<View>("architecture");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [modalError, setModalError] = useState("");
  const [modal, setModal] = useState<ModalName>(null);
  const [dark, setDark] = useState(false);
  const [sidebar, setSidebar] = useState(true);
  const [inspector, setInspector] = useState(true);
  const [selected, setSelected] = useState<string | null>(null);
  const [finding, setFinding] = useState<Finding | null>(null);
  const [impact, setImpact] = useState<Impact | null>(null);
  const [content, setContent] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [planId, setPlanId] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [kind, setKind] = useState<"github" | "local" | "demo">("github");
  const [input, setInput] = useState("");
  const [request, setRequest] = useState("");
  const [planScope, setPlanScope] = useState<{
    path?: string;
    issue?: Finding;
  }>({});
  const [source, setSource] = useState<{
    path: string;
    content: string | null;
    line?: number;
  }>({ path: "", content: null });
  const graphSearch = useRef<HTMLDivElement>(null);
  const projectId = project?.id;
  const showcase = settings?.showcase === true;
  const currentPage = navigation.find((item) => item.id === view)!;
  const plan =
    project?.plans.find((item) => item.id === planId) ??
    project?.plans.find((item) => item.id === project.active_plan) ??
    project?.plans[0];
  const active = project?.plans.find((item) => item.id === project.active_plan);
  const needsRollback = !!active && active.status !== "verified";
  const working = !!job && ["queued", "running"].includes(job.state);

  const refreshSettings = useCallback(() => {
    void api<Settings>("/settings")
      .then(setSettings)
      .catch(() => setSettings(null));
  }, []);

  const fetchProject = useCallback(async (id: string, reset = false) => {
    const detail = await api<Detail>("/projects/" + id);
    setProject(detail);
    setJob(detail.job);
    if (reset) {
      setSelected(null);
      setFinding(null);
      setQuery("");
      setPlanId(null);
      setView("architecture");
      localStorage.setItem("modernize-project", id);
      const address = new URL(window.location.href);
      if (address.searchParams.has("project")) {
        address.searchParams.set("project", id);
        window.history.replaceState(null, "", address);
      }
    }
  }, []);

  const initialize = useCallback(async () => {
    refreshSettings();
    setLoading(true);
    setError("");
    try {
      const [all, examples] = await Promise.all([
        api<Project[]>("/projects"),
        api<Demo[]>("/demos"),
      ]);
      setProjects(all);
      setDemos(examples);
      const projectLink = new URLSearchParams(window.location.search).get("project");
      const last =
        all.find((item) => item.id === projectLink) ??
        all.find(
          (item) => item.id === localStorage.getItem("modernize-project"),
        ) ?? all[0];
      if (last) await fetchProject(last.id);
    } catch (exception) {
      setError((exception as Error).message);
    } finally {
      setLoading(false);
    }
  }, [fetchProject, refreshSettings]);

  useEffect(() => {
    void Promise.resolve().then(() => {
      const saved = localStorage.getItem("modernize-theme") === "dark";
      setDark(saved);
      document.documentElement.dataset.theme = saved ? "dark" : "light";
      void initialize();
    });
  }, [initialize]);

  useEffect(() => {
    if (!selected || !projectId) return;
    const controller = new AbortController();
    const path = encodeURIComponent(selected);
    void api<{ content: string }>(
      "/projects/" + projectId + "/source?path=" + path,
    )
      .then((data) => {
        if (!controller.signal.aborted) setContent(data.content);
      })
      .catch(() => {});
    void api<Impact>("/projects/" + projectId + "/impact?path=" + path)
      .then((data) => {
        if (!controller.signal.aborted) setImpact(data);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [projectId, selected, project?.active_plan]);

  const jobId = working ? job.id : null;
  useEffect(() => {
    if (!jobId || !projectId) return;
    const stream = new EventSource("/api/jobs/" + jobId + "/events");
    stream.onmessage = (event) => {
      const next = JSON.parse(event.data) as Job;
      setJob(next);
      if (["complete", "failed"].includes(next.state)) {
        stream.close();
        void fetchProject(projectId).catch((exception) =>
          setError(exception.message),
        );
      }
    };
    return () => stream.close();
  }, [fetchProject, jobId, projectId]);

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (view === "architecture")
          graphSearch.current
            ?.querySelector<HTMLInputElement>("[aria-label='Search files']")
            ?.focus();
        else setView("architecture");
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [view]);

  function toggleTheme() {
    const next = !dark;
    setDark(next);
    document.documentElement.dataset.theme = next ? "dark" : "light";
    localStorage.setItem("modernize-theme", next ? "dark" : "light");
  }

  function choose(path: string | null) {
    if (path !== selected) {
      setImpact(null);
      setContent(null);
    }
    setSelected(path);
    setFinding(null);
    if (path) setInspector(true);
  }

  function chooseFinding(item: Finding) {
    choose(item.path);
    setFinding(item);
    setView("architecture");
  }

  function openModal(next: ModalName) {
    setModalError("");
    setModal(next);
  }
  function closeModal() {
    if (!busy) openModal(null);
  }

  async function perform(action: () => Promise<void>, inDialog = false) {
    setBusy(true);
    setError("");
    setModalError("");
    try {
      await action();
    } catch (exception) {
      (inDialog ? setModalError : setError)((exception as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function importProject(type: typeof kind, value: string, inDialog = false) {
    void perform(async () => {
      const imported = await api<Project>("/projects", "POST", {
        kind: type,
        source: value,
      });
      setProjects((previous) => [imported, ...previous]);
      await fetchProject(imported.id, true);
      openModal(null);
    }, inDialog);
  }

  function openSource(path: string, line?: number) {
    setSource({ path, content: null, line });
    openModal("source");
    void api<{ content: string }>(
      "/projects/" + projectId + "/source?path=" + encodeURIComponent(path),
    )
      .then((data) =>
        setSource((previous) =>
          previous.path === path
            ? { ...previous, content: data.content }
            : previous,
        ),
      )
      .catch((exception) => setModalError(exception.message));
  }

  function newPlan(scoped = false) {
    setPlanScope(
      scoped && selected ? { path: selected, issue: finding ?? undefined } : {},
    );
    setRequest("");
    openModal("plan");
  }

  function createPlan(demo: boolean) {
    void perform(async () => {
      const created = await api<Plan>(
        "/projects/" + projectId + "/plans",
        "POST",
        {
          path: planScope.path,
          finding_id: planScope.issue?.id,
          request:
            request.trim() ||
            "Modernize the selected code while preserving its behavior.",
          demo,
        },
      );
      await fetchProject(projectId!);
      setPlanId(created.id);
      setView("plan");
      openModal(null);
    }, true);
  }

  function changePlan(action: "approve" | "reject" | "apply" | "rollback") {
    if (!plan || !projectId) return;
    void perform(async () => {
      const result = await api<Job | Plan>(
        "/plans/" + plan.id + "/" + action,
        "POST",
      );
      if (action === "apply") {
        setJob(result as Job);
        setView("execution");
      } else await fetchProject(projectId);
      if (action === "approve") setView("changes");
      if (action === "rollback") openModal(null);
    }, action === "rollback");
  }

  function runInventory() {
    void perform(async () => {
      setJob(await api<Job>("/projects/" + projectId + "/inventory", "POST"));
      setView("execution");
    });
  }

  function deleteProject() {
    void perform(async () => {
      await api("/projects/" + projectId, "DELETE");
      const remaining = projects.filter((item) => item.id !== projectId);
      setProjects(remaining);
      if (remaining[0]) await fetchProject(remaining[0].id, true);
      else {
        setProject(null);
        setJob(null);
        setView("architecture");
        localStorage.removeItem("modernize-project");
      }
      openModal(null);
    }, true);
  }

  const summary = project ? counts(project.analysis.findings) : null;
  const usableDemo =
    project?.kind === "demo" && planScope.issue?.rule === "legacy-buffer";
  const openImport = () => {
    setKind("github");
    setInput("");
    openModal("import");
  };

  return (
    <div className={"app-shell " + (sidebar ? "" : "sidebar-closed")}>
      <a className="skip-link" href="#workspace">
        Skip to workspace
      </a>
      <aside className="sidebar" aria-label="Workspace navigation">
        <div className="brand">
          <div className="brand-mark">
            <GitFork size={19} strokeWidth={2.25} />
          </div>
          <strong>
            Modernize<span>AI</span>
          </strong>
          <button
            className="icon-btn"
            aria-label="Collapse navigation"
            onClick={() => setSidebar(false)}
          >
            <PanelLeftClose size={17} />
          </button>
        </div>
        <div className="repo-switch">
          <label htmlFor="repo-selector">Repository</label>
          <div className="repo-switch-row">
            <FolderGit2 size={17} />
            <select
              id="repo-selector"
              value={project?.id ?? ""}
              onChange={(event) =>
                void perform(() => fetchProject(event.target.value, true))
              }
            >
              {!project && <option value="">Select a repository</option>}
              {projects.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
            <ChevronDown size={14} />
          </div>
          {!showcase && <Button onClick={openImport}>
            <Plus size={15} /> Import repository
          </Button>}
        </div>
        <nav>
          <div className="nav-label">Workspace</div>
          {navigation
            .filter((item) => item.id !== "settings")
            .map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                className={"nav-link " + (view === id ? "active" : "")}
                aria-current={view === id ? "page" : undefined}
                onClick={() => setView(id)}
              >
                <Icon size={17} />
                {label}
                {id === "execution" && working && <span className="pulse" />}
              </button>
            ))}
        </nav>
        <div className="sidebar-end">
          {!showcase && (
            <button
              onClick={() => setView("settings")}
              className={"nav-link " + (view === "settings" ? "active" : "")}
              aria-current={view === "settings" ? "page" : undefined}
            >
              <Settings2 size={17} /> Settings
            </button>
          )}
          <div className="runtime">
            <span className="signal" />
            <span>{showcase ? "Public showcase" : "Local workspace"}</span>
            <button
              aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
              title="Toggle theme"
              className="icon-btn"
              onClick={toggleTheme}
            >
              {dark ? <Sun size={16} /> : <Moon size={16} />}
            </button>
          </div>
        </div>
      </aside>
      <main id="workspace" className="workspace">
        <header className="topbar">
          <div className="breadcrumbs">
            {!sidebar && (
              <button
                className="icon-btn"
                aria-label="Expand navigation"
                onClick={() => setSidebar(true)}
              >
                <Menu size={19} />
              </button>
            )}
            <FolderGit2 size={16} />
            <span>{project?.name ?? "Workspace"}</span>
            <ChevronRight size={13} />
            <strong>{currentPage.label}</strong>
          </div>
          <div className="top-actions">
            {project?.kind === "demo" && (
              <span className="demo-label">Demo</span>
            )}
            {project && (
              <span className="branch">
                <GitBranch size={14} />
                {project.branch}
              </span>
            )}
            {!showcase && (
              <button
                className="icon-btn mobile-import"
                aria-label="Import another repository"
                title="Import repository"
                onClick={openImport}
              >
                <Plus size={18} />
              </button>
            )}
            {view === "architecture" && project && !inspector && (
              <button
                className="icon-btn"
                aria-label="Open inspector"
                onClick={() => setInspector(true)}
              >
                <Box size={18} />
              </button>
            )}
            {!showcase && project && view === "overview" && (
              <button
                className="icon-btn danger-icon"
                aria-label="Remove workspace"
                title="Remove workspace"
                onClick={() => openModal("delete")}
              >
                <Trash2 size={17} />
              </button>
            )}
            {!showcase && (
              <button
                className="icon-btn"
                aria-label="Runtime settings"
                title="Runtime settings"
                onClick={() => setView("settings")}
              >
                <Activity size={17} />
              </button>
            )}
          </div>
        </header>
        <div className="workspace-body">
          <div className="page-heading">
            <div>
              <h1>{currentPage.label}</h1>
              <p>{currentPage.description}</p>
            </div>
            {!showcase && project && (view === "architecture" || view === "overview") && (
              <Button
                primary
                onClick={() => newPlan(view === "architecture")}
                disabled={needsRollback || working}
              >
                <Plus size={16} /> New plan
              </Button>
            )}
          </div>
          {showcase && (
            <div className="showcase-notice">
              <span>Read-only Commerce demo. Verification results are from a recorded Docker run.</span>
              <a className="btn" href="/showcase.mp4">Watch walkthrough</a>
            </div>
          )}
          {error && (
            <div className="error-banner" role="alert">
              <AlertCircle size={17} />
              <span>{error}</span>
              <Button
                onClick={() => (project ? setError("") : void initialize())}
              >
                {project ? "Dismiss" : "Retry"}
              </Button>
            </div>
          )}
          {view === "settings" ? (
            <SettingsView
              status={settings}
              refresh={refreshSettings}
              dark={dark}
              toggleTheme={toggleTheme}
            />
          ) : loading ? (
            <div className="skeleton loading-panel" role="status">
              <LoaderCircle className="spin" size={19} /> Loading workspace
            </div>
          ) : !project ? (
            <div className="welcome">
              <Empty
                icon={Workflow}
                title="Explore a repository"
                detail="Import a JavaScript repository to map its dependencies and review modernization findings."
              >
                <div className="actions">
                  <Button primary onClick={openImport}>
                    <ArrowDownToLine size={16} /> Import repository
                  </Button>
                  {demos[0] && (
                    <Button
                      disabled={busy}
                      onClick={() => importProject("demo", demos[0].id)}
                    >
                      {busy ? (
                        <LoaderCircle size={16} className="spin" />
                      ) : (
                        <FolderGit2 size={16} />
                      )}{" "}
                      Load Commerce demo
                    </Button>
                  )}
                </div>
              </Empty>
            </div>
          ) : (
            <>
              {view === "architecture" && (
                <div className="architecture-page" ref={graphSearch}>
                  <div className="graph-context">
                    <div>
                      <span className="graph-context-icon">
                        <Workflow size={19} aria-hidden="true" />
                      </span>
                      <div className="graph-context-title">
                        <strong>Dependency graph</strong>
                        <span className="graph-context-count">
                          {project.analysis.nodes.length} JavaScript files
                        </span>
                      </div>
                    </div>
                    <div className="context-risk" aria-label="Repository findings">
                      {summary &&
                        Object.entries(summary)
                          .filter(([, count]) => count > 0)
                          .map(([level, count]) => (
                            <span
                              key={level}
                              className={"risk-summary " + level}
                            >
                              <b>{count}</b> {level}
                            </span>
                          ))}
                    </div>
                  </div>
                  <div
                    className={
                      "graph-workspace " + (inspector ? "with-inspector" : "")
                    }
                  >
                    <ArchitectureGraph
                      key={project.id}
                      analysis={project.analysis}
                      selected={selected}
                      impact={impact}
                      plans={project.plans}
                      select={choose}
                      query={query}
                      setQuery={setQuery}
                    />
                    {inspector && (
                      <Inspector
                        key={selected ?? "none"}
                        project={project}
                        path={selected}
                        selectedFinding={finding}
                        impact={impact}
                        content={content}
                        choose={choose}
                        chooseFinding={chooseFinding}
                        close={() => setInspector(false)}
                        openSource={openSource}
                        plan={showcase ? undefined : () => newPlan(true)}
                      />
                    )}
                  </div>
                </div>
              )}
              {view === "overview" && (
                <Overview
                  project={project}
                  openFinding={chooseFinding}
                  openSource={openSource}
                  inventory={runInventory}
                  busy={working || busy}
                  settings={settings}
                />
              )}
              {view === "plan" && (
                <PlanView
                  plan={plan}
                  plans={project.plans}
                  choose={setPlanId}
                  start={showcase ? undefined : () => newPlan()}
                  busy={working || busy}
                  approve={() => changePlan("approve")}
                  reject={() => changePlan("reject")}
                  review={() => setView("changes")}
                />
              )}
              {view === "changes" && (
                <ChangesView
                  plan={plan}
                  dark={dark}
                  current={!!plan && project.active_plan === plan.id}
                  busy={working || busy}
                  docker={!!settings?.docker}
                  apply={() => changePlan("apply")}
                  reject={() => changePlan("reject")}
                  rollback={showcase ? undefined : () => openModal("rollback")}
                />
              )}
              {view === "execution" && (
                <Execution
                  job={job}
                  plan={plan}
                  inventory={project.inventory}
                />
              )}
              {view === "reports" && (
                <Reports plan={plan} openFinding={chooseFinding} />
              )}
            </>
          )}
        </div>
      </main>
      {modal === "import" && (
        <Dialog title="Import repository" close={closeModal}>
          <form
            className="dialog-body"
            onSubmit={(event) => {
              event.preventDefault();
              importProject(kind, input, true);
            }}
          >
            <div className="segmented" aria-label="Repository source">
              {(["github", "local", "demo"] as const).map((type) => (
                <button
                  key={type}
                  type="button"
                  aria-pressed={kind === type}
                  onClick={() => {
                    setKind(type);
                    setInput(type === "demo" ? (demos[0]?.id ?? "") : "");
                  }}
                >
                  {type === "github"
                    ? "GitHub"
                    : type === "local"
                      ? "Local path"
                      : "Demo"}
                </button>
              ))}
            </div>
            <label className="field">
              {kind === "github"
                ? "Public GitHub URL"
                : kind === "local"
                  ? "Local repository path"
                  : "Demo repository"}
              {kind === "demo" ? (
                <select
                  value={input}
                  onChange={(event) => setInput(event.target.value)}
                >
                  {demos.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  autoFocus
                  value={input}
                  placeholder={
                    kind === "github"
                      ? "https://github.com/owner/repository"
                      : "Path within the configured import root"
                  }
                  onChange={(event) => setInput(event.target.value)}
                  required
                />
              )}
            </label>
            {kind === "local" && !settings?.local_imports && (
              <p className="muted">
                Set MODERNIZE_IMPORT_ROOT before starting the backend to enable
                local imports.
              </p>
            )}
            {modalError && (
              <p className="error-text" role="alert">
                {modalError}
              </p>
            )}
            <button
              type="submit"
              className="btn primary"
              disabled={
                busy ||
                !input.trim() ||
                (kind === "local" && !settings?.local_imports)
              }
            >
              {busy ? (
                <LoaderCircle size={16} className="spin" />
              ) : (
                <FolderGit2 size={16} />
              )}
              {busy ? "Importing and analyzing" : "Import and analyze"}
            </button>
          </form>
        </Dialog>
      )}
      {modal === "plan" && (
        <Dialog title="New modernization plan" close={closeModal}>
          <div className="dialog-body">
            {planScope.path && (
              <p className="scope-line">
                <FileCode2 size={15} />
                <code>{planScope.path}</code>
                {planScope.issue && (
                  <Severity value={planScope.issue.severity} />
                )}
              </p>
            )}
            {planScope.issue && <p>{planScope.issue.title}</p>}
            <label className="field">
              Modernization request
              <textarea
                autoFocus
                value={request}
                onChange={(event) => setRequest(event.target.value)}
                maxLength={1200}
                placeholder="Describe the behavior you want to preserve and the change you want to explore."
              />
            </label>
            {settings?.ai.provider === "gemini" && (
              <p className="muted">
                Gemini sends selected source snippets and your request to Google.
                Google may use free-tier content to improve its products.
              </p>
            )}
            {settings && !settings.ai.available && (
              <p className="muted">
                {settings.ai.detail}
                {usableDemo
                  ? " This finding also supports a built-in demo recipe."
                  : ""}
              </p>
            )}
            {modalError && (
              <p className="error-text" role="alert">
                {modalError}
              </p>
            )}
            <div className="actions">
              <Button
                primary
                disabled={
                  busy ||
                  !settings?.ai.available ||
                  needsRollback ||
                  working
                }
                onClick={() => createPlan(false)}
              >
                {busy ? (
                  <LoaderCircle size={16} className="spin" />
                ) : (
                  <ClipboardList size={16} />
                )}{" "}
                {settings?.ai.provider === "gemini"
                  ? "Generate plan with Gemini"
                  : "Generate AI plan"}
              </Button>
              {usableDemo && (
                <Button
                  disabled={busy || needsRollback || working}
                  onClick={() => createPlan(true)}
                >
                  Use demo recipe
                </Button>
              )}
            </div>
          </div>
        </Dialog>
      )}
      {modal === "source" && (
        <Dialog title={source.path} close={closeModal} wide>
          {modalError ? (
            <p className="dialog-body error-text">{modalError}</p>
          ) : source.content === null ? (
            <div className="dialog-body">
              <LoaderCircle className="spin" size={20} /> Loading source
            </div>
          ) : (
            <SourceEditor
              path={source.path}
              line={source.line}
              content={source.content}
              dark={dark}
            />
          )}
        </Dialog>
      )}
      {(modal === "delete" || modal === "rollback") && (
        <Dialog
          title={
            modal === "delete"
              ? "Remove isolated workspace?"
              : "Roll back applied changes?"
          }
          close={closeModal}
        >
          <div className="dialog-body">
            <p>
              {modal === "delete"
                ? "This removes the imported snapshot and its local analysis, plans, and execution records. Your source repository is preserved."
                : "Restore the isolated Git snapshot to the commit recorded before application. The execution report stays in the workspace."}
            </p>
            {modalError && (
              <p className="error-text" role="alert">
                {modalError}
              </p>
            )}
            <div className="actions">
              <Button onClick={closeModal} disabled={busy}>
                Cancel
              </Button>
              <Button
                primary
                disabled={busy || working}
                onClick={
                  modal === "delete"
                    ? deleteProject
                    : () => changePlan("rollback")
                }
              >
                {modal === "delete" ? "Remove workspace" : "Roll back"}
              </Button>
            </div>
          </div>
        </Dialog>
      )}
    </div>
  );
}
