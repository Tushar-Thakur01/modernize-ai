export type Severity = "high" | "medium" | "low";
export type Finding = {
  id: string;
  path: string;
  line: number;
  end_line: number;
  rule: string;
  severity: Severity;
  title: string;
  evidence: string;
  recommendation: string;
  method: string;
  origin: string;
};
export type SymbolInfo = {
  name: string;
  kind: string;
  line: number;
  exported: boolean;
};
export type Module = {
  id: string;
  label: string;
  group: string;
  lines: number;
  test: boolean;
  symbols: SymbolInfo[];
};
export type Link = {
  source: string;
  target: string;
  lines: number[];
  circular: boolean;
};
export type Analysis = {
  nodes: Module[];
  edges: Link[];
  findings: Finding[];
  cycles: string[][];
  files: { path: string; bytes: number }[];
  technologies: string[];
  scripts: string[];
  has_tests: boolean;
  limitations: string[];
};
export type Project = {
  id: string;
  name: string;
  kind: "github" | "local" | "demo";
  source: string;
  branch: string;
  origin_commit: string | null;
  created: string;
  active_plan: string | null;
};
export type Job = {
  id: string;
  action: string;
  plan_id: string | null;
  state: string;
  error: string | null;
  events: { time: string; message: string }[];
};
export type Change = {
  path: string;
  original: string;
  modified: string;
  unified: string;
  added: number;
  removed: number;
};
export type Check = {
  phase: string;
  state: string;
  exit_code: number | null;
  seconds: number;
  log: string;
};
export type TestCount = {
  total: number;
  passed: number;
  failed: number;
  skipped: number;
};
export type Verification = {
  checks: Check[];
  audit: Record<string, number> | null;
  outdated: Record<
    string,
    { current?: string; wanted?: string; latest?: string }
  > | null;
  tests: TestCount | null;
  coverage: number | null;
  reason: string | null;
};
export type Report = {
  status: string;
  before: Verification;
  after: Verification;
  attempts: { number: number; status: string; checks: Check[] }[];
  duration: number;
  analyzed_files: number;
  modified_files: string[];
  resolved: Finding[];
  remaining: Finding[];
  before_findings: Finding[];
  after_findings: Finding[];
  limitations: string[];
  regressions: string[];
  pre_existing: string[];
  still_failing: string[];
  missing_checks: string[];
  new_vulnerabilities: string[];
};
export type Plan = {
  id: string;
  status: string;
  engine: "demo" | "ollama" | "gemini";
  finding: Finding | null;
  plan: {
    problem: string;
    solution: string;
    affected_files: string[];
    risk: Severity;
    reasoning: string;
    benefits: string[];
    verification: string;
  };
  changes: Change[];
  explanation: string | null;
  report: Report | null;
  error?: string;
};
export type Detail = Project & {
  analysis: Analysis;
  plans: Plan[];
  job: Job | null;
  inventory: Verification | null;
};
export type Settings = {
  showcase?: boolean;
  ai: {
    provider: "ollama" | "gemini" | "unknown";
    available: boolean;
    model: string;
    detail: string;
  };
  docker: boolean;
  local_imports: boolean;
  execution_image: string;
  project_limit: number;
  correction_limit: number;
};
export type Impact = {
  incoming: string[];
  outgoing: string[];
  transitive: string[];
};
export type Demo = { id: string; name: string };

export async function api<T>(
  url: string,
  method = "GET",
  data?: unknown,
): Promise<T> {
  const response = await fetch("/api" + url, {
    method,
    cache: "no-store",
    headers:
      data === undefined ? undefined : { "Content-Type": "application/json" },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(
      typeof error?.detail === "string"
        ? error.detail
        : "The local service could not complete this request.",
    );
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export const severityOrder: Severity[] = ["high", "medium", "low"];
export const counts = (findings: Finding[]) =>
  Object.fromEntries(
    severityOrder.map((level) => [
      level,
      findings.filter((item) => item.severity === level).length,
    ]),
  ) as Record<Severity, number>;
