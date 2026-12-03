"use client";

import { Editor, loader } from "@monaco-editor/react";
import {
  AlertCircle,
  Archive,
  Check,
  CheckCircle2,
  ChevronRight,
  ClipboardList,
  Code2,
  Download,
  FileCode2,
  FileText,
  Folder,
  GitCompare,
  LoaderCircle,
  Play,
  RotateCcw,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useEffect, useRef, useState } from "react";
import {
  counts,
  severityOrder,
  type Change,
  type Check as CheckData,
  type Detail,
  type Finding,
  type Job,
  type Plan,
  type Settings,
} from "@/lib/api";

loader.config({ paths: { vs: "/vendor/monaco/vs" } });

export function Button({
  children,
  onClick,
  primary,
  disabled,
  title,
}: {
  children: React.ReactNode;
  onClick?: () => void;
  primary?: boolean;
  disabled?: boolean;
  title?: string;
}) {
  return (
    <button
      type="button"
      className={"btn " + (primary ? "primary" : "")}
      onClick={onClick}
      disabled={disabled}
      title={title}
    >
      {children}
    </button>
  );
}

export function Empty({
  title,
  detail,
  icon: Icon = ClipboardList,
  children,
}: {
  title: string;
  detail: string;
  icon?: typeof ClipboardList;
  children?: React.ReactNode;
}) {
  return (
    <div className="empty">
      <div className="empty-icon">
        <Icon size={23} />
      </div>
      <h3>{title}</h3>
      <p>{detail}</p>
      {children}
    </div>
  );
}

export function Severity({ value }: { value: string }) {
  return (
    <span className={"severity " + value}>
      <i />
      {value}
    </span>
  );
}

export function Status({ value }: { value: string }) {
  return (
    <span className={"status " + value}>
      <i />
      {value.replaceAll("_", " ")}
    </span>
  );
}

export function FindingList({
  findings,
  select,
}: {
  findings: Finding[];
  select: (finding: Finding) => void;
}) {
  if (!findings.length)
    return <div className="quiet">No findings in this scope.</div>;
  return (
    <div className="findings">
      {findings.map((item) => (
        <button className="finding" key={item.id} onClick={() => select(item)}>
          <span className={"finding-icon " + item.severity}>
            <AlertCircle size={15} />
          </span>
          <span>
            <strong>{item.title}</strong>
            <small>
              {item.path}:{item.line} · {item.method}
            </small>
          </span>
          <Severity value={item.severity} />
        </button>
      ))}
    </div>
  );
}

export function SourceEditor({
  path,
  content,
  dark,
  line,
}: {
  path: string;
  content: string;
  dark: boolean;
  line?: number;
}) {
  return (
    <div className="source-editor">
      <Editor
        key={path + ":" + line}
        path={path}
        value={content}
        theme={dark ? "vs-dark" : "light"}
        language={
          path.endsWith(".json")
            ? "json"
            : /\.(js|jsx|mjs|cjs)$/.test(path)
              ? "javascript"
              : "plaintext"
        }
        onMount={(editor) => {
          if (line) {
            editor.setPosition({ lineNumber: line, column: 1 });
            editor.revealLineInCenter(line);
          }
        }}
        options={{
          readOnly: true,
          domReadOnly: true,
          minimap: { enabled: false },
          scrollBeyondLastLine: false,
          fontSize: 13,
          automaticLayout: true,
        }}
      />
    </div>
  );
}

type TreeFolder = {
  folders: Map<string, TreeFolder>;
  files: Detail["analysis"]["files"];
};

function FileTree({
  files,
  open,
}: {
  files: TreeFolder["files"];
  open: (path: string) => void;
}) {
  const root: TreeFolder = { folders: new Map(), files: [] };
  for (const file of files) {
    let current = root;
    for (const part of file.path.split("/").slice(0, -1)) {
      const existing = current.folders.get(part);
      const child = existing ?? { folders: new Map(), files: [] };
      if (!existing) current.folders.set(part, child);
      current = child;
    }
    current.files.push(file);
  }
  function branch(folder: TreeFolder, depth: number): React.ReactNode {
    return (
      <>
        {[...folder.folders.entries()]
          .sort(([a], [b]) => a.localeCompare(b))
          .map(([name, children]) => (
            <details key={name} open={depth === 0}>
              <summary>
                <ChevronRight size={13} />
                <Folder size={15} />
                {name}
              </summary>
              {branch(children, depth + 1)}
            </details>
          ))}
        {folder.files.map((file) => (
          <button
            title={file.path}
            key={file.path}
            onClick={() => open(file.path)}
          >
            <FileCode2 size={15} />
            <span>{file.path.split("/").at(-1)}</span>
            <small>{(file.bytes / 1024).toFixed(1)} KB</small>
          </button>
        ))}
      </>
    );
  }
  return <div className="file-list file-tree">{branch(root, 0)}</div>;
}

export function Overview({
  project,
  openFinding,
  openSource,
  inventory,
  busy,
  settings,
}: {
  project: Detail;
  openFinding: (item: Finding) => void;
  openSource: (path: string) => void;
  inventory: () => void;
  busy: boolean;
  settings: Settings | null;
}) {
  const facts = counts(project.analysis.findings);
  return (
    <div className="content-grid">
      <div className="metrics full">
        <article>
          <small>Analyzed files</small>
          <strong>{project.analysis.nodes.length}</strong>
          <span>{project.analysis.files.length} files in snapshot</span>
        </article>
        <article>
          <small>Dependency links</small>
          <strong>{project.analysis.edges.length}</strong>
          <span>{project.analysis.cycles.length} circular groups</span>
        </article>
        <article>
          <small>High severity</small>
          <strong>{facts.high}</strong>
          <span>
            {facts.medium} medium · {facts.low} low
          </span>
        </article>
        <article>
          <small>npm vulnerabilities</small>
          <strong>{project.inventory?.audit?.total ?? "—"}</strong>
          <span>
            {project.inventory?.audit ? "From npm audit" : "Unavailable"}
          </span>
        </article>
      </div>
      <section className="panel">
        <div className="section-head">
          <h2>Detected findings</h2>
          {!settings?.showcase && <Button onClick={inventory} disabled={busy || !settings?.docker}>
            <ShieldCheck size={15} /> Scan dependencies
          </Button>}
        </div>
        <FindingList
          findings={[...project.analysis.findings].sort(
            (a, b) =>
              severityOrder.indexOf(a.severity) -
              severityOrder.indexOf(b.severity),
          )}
          select={openFinding}
        />
      </section>
      <section className="panel">
        <div className="section-head">
          <h2>Repository files</h2>
          <span className="mono muted">{project.branch}</span>
        </div>
        <div className="tech-list">
          {project.analysis.technologies.map((technology) => (
            <span key={technology}>{technology}</span>
          ))}
        </div>
        <FileTree
          key={project.id}
          files={project.analysis.files}
          open={openSource}
        />
      </section>
      <section className="panel full">
        <div className="section-head">
          <h2>Analysis limitations</h2>
        </div>
        <ul className="plain-list">
          {project.analysis.limitations.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </section>
    </div>
  );
}

export function PlanView({
  plan,
  choose,
  plans,
  busy,
  start,
  approve,
  reject,
  review,
}: {
  plan?: Plan;
  choose: (id: string) => void;
  plans: Plan[];
  busy: boolean;
  start?: () => void;
  approve: () => void;
  reject: () => void;
  review: () => void;
}) {
  return (
    <div className="split-view">
      <section className="panel">
        <div className="section-head">
          <h2>Plans</h2>
          {start && <Button onClick={start}>
            <ClipboardList size={15} /> New plan
          </Button>}
        </div>
        <div className="file-list">
          {plans.map((item) => (
            <button
              key={item.id}
              className={item.id === plan?.id ? "selected-row" : ""}
              onClick={() => choose(item.id)}
            >
              <FileText size={15} />
              <span>{item.plan.problem}</span>
              <Status value={item.status} />
            </button>
          ))}
        </div>
        {!plans.length && (
          <div className="quiet">
            Select a graph finding or create a request.
          </div>
        )}
      </section>
      <section className="panel">
        {!plan ? (
          <Empty
            title="No modernization plan"
            detail="Start with a file or finding to generate an actionable plan."
          />
        ) : (
          <>
            <div className="section-head">
              <h2>Modernization plan</h2>
              <Status value={plan.status} />
            </div>
            <div className="plan-body">
              <div className="eyeline">
                <span>
                  {{
                    ollama: "Ollama suggestion",
                    gemini: "Gemini suggestion",
                    demo: "Deterministic demo recipe",
                  }[plan.engine]}
                </span>
                <Severity value={plan.plan.risk} />
              </div>
              <h3>{plan.plan.problem}</h3>
              <p>{plan.plan.solution}</p>
              <h4>Affected files</h4>
              <div className="tech-list no-padding">
                {plan.plan.affected_files.map((file) => (
                  <code key={file}>{file}</code>
                ))}
              </div>
              <h4>Risk assessment</h4>
              <p>{plan.plan.reasoning}</p>
              <h4>Expected benefits</h4>
              <ul>
                {plan.plan.benefits.map((benefit, i) => (
                  <li key={i}>{benefit}</li>
                ))}
              </ul>
              <h4>Verification strategy</h4>
              <p>{plan.plan.verification}</p>
              <div className="actions">
                {plan.status === "draft" && (
                  <>
                    <Button primary disabled={busy} onClick={approve}>
                      {busy ? (
                        <LoaderCircle className="spin" size={16} />
                      ) : (
                        <Check size={16} />
                      )}{" "}
                      Approve plan
                    </Button>
                    <Button disabled={busy} onClick={reject}>
                      Reject
                    </Button>
                  </>
                )}
                {plan.changes.length > 0 && (
                  <Button onClick={review}>
                    <GitCompare size={16} /> Review patch
                  </Button>
                )}
              </div>
            </div>
          </>
        )}
      </section>
    </div>
  );
}

export function ChangesView({
  plan,
  dark,
  current,
  busy,
  docker,
  apply,
  reject,
  rollback,
}: {
  plan?: Plan;
  dark: boolean;
  current: boolean;
  busy: boolean;
  docker: boolean;
  apply: () => void;
  reject: () => void;
  rollback?: () => void;
}) {
  const [first, ...rest] = plan?.changes ?? [];
  if (!plan || !first)
    return (
      <div className="panel">
        <Empty
          title="No proposed changes"
          detail="Approve a modernization plan to generate a patch for review."
          icon={GitCompare}
        />
      </div>
    );
  return (
    <PatchReview
      key={plan.id}
      plan={plan}
      entries={[first, ...rest]}
      dark={dark}
      current={current}
      busy={busy}
      docker={docker}
      apply={apply}
      reject={reject}
      rollback={rollback}
    />
  );
}

function MonacoDiff({ file, dark }: { file: Change; dark: boolean }) {
  const container = useRef<HTMLDivElement>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    let active = true;
    let dispose: (() => void) | undefined;
    void loader
      .init()
      .then((monaco) => {
        if (!active || !container.current) return;
        const language = file.path.endsWith(".json") ? "json" : "javascript";
        const original = monaco.editor.createModel(file.original, language);
        const modified = monaco.editor.createModel(file.modified, language);
        const editor = monaco.editor.createDiffEditor(container.current, {
          readOnly: true,
          originalEditable: false,
          minimap: { enabled: false },
          scrollBeyondLastLine: false,
          automaticLayout: true,
          fontSize: 13,
          theme: dark ? "vs-dark" : "light",
        });
        editor.setModel({ original, modified });
        dispose = () => {
          editor.setModel(null);
          editor.dispose();
          original.dispose();
          modified.dispose();
        };
      })
      .catch(() => {
        if (active) setError(true);
      });
    return () => {
      active = false;
      dispose?.();
    };
  }, [file, dark]);
  return error ? (
    <div className="diff-editor quiet">
      Monaco could not load. Open the unified diff to review this file.
    </div>
  ) : (
    <div
      className="diff-editor"
      ref={container}
      aria-label="Side-by-side source diff"
    />
  );
}

function PatchReview({
  plan,
  entries,
  dark,
  current,
  busy,
  docker,
  apply,
  reject,
  rollback,
}: {
  plan: Plan;
  entries: Change[];
  dark: boolean;
  current: boolean;
  busy: boolean;
  docker: boolean;
  apply: () => void;
  reject: () => void;
  rollback?: () => void;
}) {
  const [path, setPath] = useState(entries[0].path);
  const [unified, setUnified] = useState(false);
  const file = entries.find((item) => item.path === path) ?? entries[0];
  return (
    <div className="panel change-panel">
      <div className="section-head">
        <div>
          <h2>Patch review</h2>
          <p>{plan.explanation}</p>
        </div>
        <Status value={plan.status} />
      </div>
      <div className="change-toolbar">
        <label>
          Changed file{" "}
          <select
            value={file.path}
            onChange={(event) => setPath(event.target.value)}
          >
            {entries.map((item) => (
              <option key={item.path}>{item.path}</option>
            ))}
          </select>
        </label>
        <span className="diff-count">
          <b>+{file.added}</b>
          <b>−{file.removed}</b>
        </span>
        <Button onClick={() => setUnified(!unified)}>
          <Code2 size={15} /> {unified ? "Side by side" : "Unified diff"}
        </Button>
      </div>
      {unified ? (
        <pre className="unified">
          {file.unified.split("\n").map((line, i) => (
            <span
              className={
                i < 2 || line.startsWith("@@")
                  ? "diff-header"
                  : line.startsWith("+")
                    ? "addition"
                    : line.startsWith("-")
                      ? "removal"
                      : ""
              }
              key={i}
            >
              {line}
            </span>
          ))}
        </pre>
      ) : (
        <MonacoDiff key={file.path} file={file} dark={dark} />
      )}
      <div className="actions panel-actions">
        {plan.status === "ready" && (
          <>
            <Button primary onClick={apply} disabled={busy || !docker}>
              <Play size={15} /> Apply and verify
            </Button>
            <Button onClick={reject} disabled={busy}>
              Reject patch
            </Button>
            {!docker && (
              <span className="muted">
                Start a Linux Docker engine to apply this patch.
              </span>
            )}
          </>
        )}
        {current && rollback && (
          <Button onClick={rollback} disabled={busy}>
            <RotateCcw size={15} /> Roll back
          </Button>
        )}
        {current && plan.status === "verified" && (
          <>
            <a className="btn" href={"/api/plans/" + plan.id + "/export/patch"}>
              <Download size={15} /> Git patch
            </a>
            <a
              className="btn"
              href={"/api/plans/" + plan.id + "/export/archive"}
            >
              <Archive size={15} /> Source archive
            </a>
          </>
        )}
      </div>
    </div>
  );
}

function Checks({ label, checks }: { label: string; checks: CheckData[] }) {
  return (
    <section>
      <h3>{label}</h3>
      {!checks.length && <p className="muted">No checks recorded.</p>}
      {checks.map((item, i) => (
        <details key={item.phase + i} className="check">
          <summary>
            <Terminal size={15} />
            <strong>{item.phase}</strong>
            <Status value={item.state} />
            <small>
              Exit {item.exit_code ?? "—"} · {item.seconds}s
            </small>
          </summary>
          <pre>{item.log || "No output."}</pre>
        </details>
      ))}
    </section>
  );
}

export function Execution({
  job,
  plan,
  inventory,
}: {
  job: Job | null;
  plan?: Plan;
  inventory: Detail["inventory"];
}) {
  return (
    <div className="content-grid">
      <section className="panel">
        <div className="section-head">
          <h2>Execution timeline</h2>
          {job && <Status value={job.state} />}
        </div>
        {!job ? (
          <Empty
            title="No execution runs"
            detail="Apply an approved patch or run a dependency scan to record execution events."
            icon={Terminal}
          />
        ) : (
          <div className="timeline" aria-live="polite">
            {job.events.map((event, index) => (
              <div key={index}>
                <span className="timeline-dot" />
                <time>{new Date(event.time).toLocaleTimeString()}</time>
                <strong>{event.message}</strong>
              </div>
            ))}
            {job.error && <p className="error-text">{job.error}</p>}
          </div>
        )}
      </section>
      <section className="panel execution-checks">
        <div className="section-head">
          <h2>Verification checks</h2>
          {plan?.report && <Status value={plan.report.status} />}
        </div>
        {plan?.report ? (
          <div className="check-body">
            <Checks label="Baseline" checks={plan.report.before.checks} />
            <Checks
              label="Modified snapshot"
              checks={plan.report.after.checks}
            />
            {plan.report.attempts.length > 1 &&
              plan.report.attempts
                .slice(0, -1)
                .map((item) => (
                  <Checks
                    key={item.number}
                    label={"Attempt " + item.number}
                    checks={item.checks}
                  />
                ))}
            <p>
              New regressions ·{" "}
              {plan.report.regressions.join(", ") || "None recorded"}
            </p>
            <p>
              Pre-existing failures ·{" "}
              {plan.report.pre_existing.join(", ") || "None recorded"}
            </p>
            <p>
              Missing checks ·{" "}
              {plan.report.missing_checks.join(", ") || "None recorded"}
            </p>
            {plan.report.after.reason && <p>{plan.report.after.reason}</p>}
          </div>
        ) : inventory ? (
          <div className="check-body">
            <Checks label="Dependency inventory" checks={inventory.checks} />
            {inventory.reason && <p>{inventory.reason}</p>}
          </div>
        ) : (
          <Empty
            title="No verification evidence"
            detail="Check output and exit codes appear here after an execution."
            icon={ShieldCheck}
          />
        )}
      </section>
    </div>
  );
}

export function Reports({
  plan,
  openFinding,
}: {
  plan?: Plan;
  openFinding: (item: Finding) => void;
}) {
  const report = plan?.report;
  if (!plan || !report)
    return (
      <div className="panel">
        <Empty
          title="No execution report"
          detail="Complete an execution run to generate an evidence-backed modernization report."
          icon={FileText}
        />
      </div>
    );
  const before = counts(report.before_findings);
  const after = counts(report.after_findings);
  const data = severityOrder.map((level) => ({
    level,
    Before: before[level],
    After: after[level],
  }));
  return (
    <div className="content-grid">
      <div className="report-head full">
        <Status value={report.status} />
        <a className="btn" href={"/api/plans/" + plan.id + "/export/markdown"}>
          <Download size={15} /> Markdown
        </a>
        <a className="btn" href={"/api/plans/" + plan.id + "/export/json"}>
          <Download size={15} /> JSON
        </a>
      </div>
      <div className="metrics full">
        <article>
          <small>Analyzed files</small>
          <strong>{report.analyzed_files}</strong>
          <span>{report.modified_files.length} modified</span>
        </article>
        <article>
          <small>Resolved findings</small>
          <strong>{report.resolved.length}</strong>
          <span>{report.remaining.length} remaining</span>
        </article>
        <article>
          <small>Tests passed</small>
          <strong>{report.after.tests?.passed ?? "—"}</strong>
          <span>
            {report.after.tests
              ? report.after.tests.failed +
                " failed · " +
                report.after.tests.skipped +
                " skipped"
              : "Unavailable"}
          </span>
        </article>
        <article>
          <small>Execution time</small>
          <strong>{report.duration}s</strong>
          <span>
            Coverage{" "}
            {report.after.coverage === null
              ? "unavailable"
              : report.after.coverage + "%"}
          </span>
        </article>
      </div>
      <section className="panel">
        <div className="section-head">
          <h2>Findings by severity</h2>
          <span className="muted">Before and after</span>
        </div>
        <div
          className="chart"
          aria-label="Findings by severity before and after"
        >
          <ResponsiveContainer width="100%" height={230}>
            <BarChart
              data={data}
              margin={{ top: 8, right: 22, left: -22, bottom: 4 }}
            >
              <CartesianGrid vertical={false} stroke="var(--border)" />
              <XAxis dataKey="level" tickLine={false} axisLine={false} />
              <YAxis allowDecimals={false} tickLine={false} axisLine={false} />
              <Tooltip
                contentStyle={{
                  background: "var(--panel)",
                  borderColor: "var(--border)",
                }}
              />
              <Bar
                dataKey="Before"
                fill="var(--chart-before)"
                radius={[3, 3, 0, 0]}
              />
              <Bar dataKey="After" fill="var(--accent)" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="chart-labels">
          <span>■ Before</span>
          <span>■ After</span>
        </div>
      </section>
      <section className="panel">
        <div className="section-head">
          <h2>Verification evidence</h2>
        </div>
        <div className="plan-body">
          <h4>Vulnerabilities</h4>
          <p>
            {report.before.audit?.total ?? "Unavailable"} before ·{" "}
            {report.after.audit?.total ?? "Unavailable"} after
          </p>
          <h4>Test execution</h4>
          <p>
            {report.before.tests?.total ?? "Unavailable"} before ·{" "}
            {report.after.tests?.total ?? "Unavailable"} after
          </p>
          <h4>Changed files</h4>
          <ul>
            {report.modified_files.map((path) => (
              <li key={path}>
                <code>{path}</code>
              </li>
            ))}
          </ul>
        </div>
      </section>
      <section className="panel full">
        <div className="section-head">
          <h2>Remaining findings</h2>
        </div>
        <FindingList findings={report.remaining} select={openFinding} />
      </section>
      <section className="panel full">
        <div className="section-head">
          <h2>Limitations</h2>
        </div>
        <ul className="plain-list">
          {report.limitations.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </section>
    </div>
  );
}

export function SettingsView({
  status,
  refresh,
  dark,
  toggleTheme,
}: {
  status: Settings | null;
  refresh: () => void;
  dark: boolean;
  toggleTheme: () => void;
}) {
  return (
    <div className="content-grid">
      <section className="panel">
        <div className="section-head">
          <h2>Runtime connections</h2>
          <Button onClick={refresh}>Refresh</Button>
        </div>
        <div className="setting-rows">
          <div>
            <span>
              <strong>
                {status?.ai.provider === "gemini"
                  ? "Google Gemini"
                  : status?.ai.provider === "ollama"
                    ? "Ollama"
                    : "AI provider"}
              </strong>
              <small>{status?.ai.model || "Checking model configuration"}</small>
            </span>
            <Status
              value={
                status
                  ? status.ai.available
                    ? status.ai.provider === "gemini"
                      ? "configured"
                      : "available"
                    : "offline"
                  : "checking"
              }
            />
          </div>
          <p>
            {status?.ai.detail ?? "Checking the configured model."}
          </p>
          <div>
            <span>
              <strong>Docker</strong>
              <small>
                {status?.execution_image ?? "Linux container engine"}
              </small>
            </span>
            <Status
              value={
                status ? (status.docker ? "available" : "offline") : "checking"
              }
            />
          </div>
          <p>
            Run Docker in Linux container mode. Imported project code executes
            in network-disabled containers.
          </p>
          <div>
            <span>
              <strong>Local imports</strong>
              <small>Configured workspace directory</small>
            </span>
            <Status
              value={
                status
                  ? status.local_imports
                    ? "available"
                    : "disabled"
                  : "checking"
              }
            />
          </div>
          <p>
            Set <code>MODERNIZE_IMPORT_ROOT</code> to a directory containing the
            Git repositories you want to import.
          </p>
        </div>
      </section>
      <section className="panel">
        <div className="section-head">
          <h2>Workspace preferences</h2>
        </div>
        <div className="setting-rows">
          <div>
            <span>
              <strong>Appearance</strong>
              <small>{dark ? "Dark" : "Light"}</small>
            </span>
            <Button onClick={toggleTheme}>
              Use {dark ? "light" : "dark"} mode
            </Button>
          </div>
          <div>
            <span>
              <strong>Correction attempts</strong>
              <small>Per approved modernization</small>
            </span>
            <span>{status?.correction_limit ?? "—"}</span>
          </div>
          <div>
            <span>
              <strong>Import file limit</strong>
              <small>Per repository snapshot</small>
            </span>
            <span>{status?.project_limit.toLocaleString() ?? "—"}</span>
          </div>
        </div>
        <div className="settings-foot">
          <CheckCircle2 size={16} /> Workspaces are stored locally.
        </div>
      </section>
    </div>
  );
}
