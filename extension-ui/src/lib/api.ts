// Talks to the background worker (connection state) and the backend HTTP API.
export type Conn = { status: string; server: string; error?: string };

export type Step = {
  step: number;
  url: string;
  action: { kind: string; ref?: number; text?: string; option?: string; url?: string; direction?: string; answer?: string; source?: string; confidence?: number;
            fields?: { kind: string; text?: string; option?: string; target?: { name?: string } }[] };
  escalated?: string | null;
  error?: string | null;
  approval?: string | null;
  target?: { role?: string; name?: string; ctx?: string } | null;
  ms: number;
};

export type Approval = { kind: string; title: string; detail: string; url: string; options: string[] };
export type ExtractData = { columns: string[]; rows: Record<string, string>[]; csv?: string; error?: string; url?: string };

export type Job = {
  id: string;
  goal: string;
  kind: string;
  status: string;
  steps: Step[];
  usage: { decision_calls?: number; llm_calls?: number; input_tokens?: number; output_tokens?: number; cost_usd?: number };
  result: { answer?: string; steps?: Step[]; data?: ExtractData | null; slots?: Record<string, string> } | null;
  approval: Approval | null;
  tab_id?: number | null;
  mode?: Mode;
  team?: string | null;
  estimate?: { screenshot_agent_usd?: number };
};

export type Mode = "strict" | "ask" | "auto";
export const MODES: { value: Mode; label: string; hint: string }[] = [
  { value: "strict", label: "Strict", hint: "Asks before every action." },
  { value: "ask", label: "Ask", hint: "Asks before logins, payments, sending and deleting." },
  { value: "auto", label: "Auto", hint: "Never asks. Payments, sending and deleting go ahead; login walls stop the run." },
];

export type Team = {
  id: string; goal: string; mode: Mode; status: string; live: boolean;
  plan: { goal: string; start_url: string | null; collect: string | null }[];
  members: { id: string; goal: string; status: string; tab_id?: number | null }[];
  answer: string | null; data: ExtractData | null;
  usage: { cost_usd?: number; input_tokens?: number; output_tokens?: number; decision_calls?: number; llm_calls?: number };
};

// Same palette and rule as the page cursor (bg.js), so a run's colour matches its cursor.
const CURSOR_COLORS = ["#6a4ce2", "#2f6feb", "#0e9f9a", "#c026d3", "#d97706"];
export const tabColor = (tabId?: number | null) => (tabId == null ? "#6a4ce2" : CURSOR_COLORS[Math.abs(tabId) % CURSOR_COLORS.length]);

export type Agents = "one" | "auto" | "many";
export type Layout = "tabs" | "windows";
export async function loadPrefs(): Promise<{ agents: Agents; layout: Layout }> {
  const { agents, layout } = await chrome.storage.local.get(["agents", "layout"]);
  return { agents: (["one", "auto", "many"].includes(agents as string) ? agents : "auto") as Agents,
           layout: (layout === "windows" ? "windows" : "tabs") as Layout };
}
export const savePrefs = (p: Partial<{ agents: Agents; layout: Layout; closeWhenDone: boolean }>) => chrome.storage.local.set(p);
export async function loadCloseWhenDone(): Promise<boolean> {
  const { closeWhenDone } = await chrome.storage.local.get("closeWhenDone");
  return closeWhenDone === true;
}
export type Rules = { auto_payments?: boolean; daily_budget_usd?: number | null; allow?: string[]; block?: string[] };

export async function loadMode(): Promise<Mode> {
  const { mode } = await chrome.storage.local.get("mode");
  return (["strict", "ask", "auto"].includes(mode as string) ? mode : "ask") as Mode;
}
export const saveMode = (m: Mode) => chrome.storage.local.set({ mode: m });

export type Workflow = { id: string; name: string; goal: string; steps: number; runs: number; slots: Record<string, string> };

let cfg = { server: "ws://127.0.0.1:8000/ext", token: "" };

export async function loadSettings() {
  const s = await chrome.storage.local.get(["server", "token"]);
  cfg = { server: (s.server as string) || cfg.server, token: (s.token as string) || "" };
  return cfg;
}
export async function saveSettings(server: string, token: string) {
  await chrome.storage.local.set({ server: server.trim() || cfg.server, token: token.trim() });
  return loadSettings();
}
export const settings = () => cfg;
export const httpBase = () => cfg.server.replace(/^ws/, "http").replace(/\/ext\/?$/, "");
const headers = () => ({ "content-type": "application/json", ...(cfg.token ? { "x-db-token": cfg.token } : {}) });

export async function api<T = unknown>(path: string, opts: RequestInit = {}): Promise<T> {
  const r = await fetch(httpBase() + path, { headers: headers(), ...opts });
  if (!r.ok) {
    let msg = await r.text();
    try { msg = JSON.parse(msg).detail ?? msg; } catch { /* plain text */ }
    throw new Error(`${r.status}: ${String(msg).slice(0, 200)}`);
  }
  return r.json() as Promise<T>;
}
export const post = <T = unknown>(path: string, body: unknown = {}) => api<T>(path, { method: "POST", body: JSON.stringify(body) });

export async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

export type Entry = { kind: "job" | "team"; id: string };
export async function rememberEntry(e: Entry) {
  const { entries = [] } = await chrome.storage.local.get("entries");
  await chrome.storage.local.set({ entries: [e, ...(entries as Entry[]).filter((x) => x.id !== e.id)].slice(0, 20) });
}
export async function recentEntries(): Promise<Entry[]> {
  const { entries, jobs } = await chrome.storage.local.get(["entries", "jobs"]);
  if (entries) return (entries as Entry[]).slice(0, 8);
  return ((jobs as string[]) ?? []).slice(-8).reverse().map((id) => ({ kind: "job" as const, id }));
}
export async function forgetEntry(id: string) {
  const { entries = [] } = await chrome.storage.local.get("entries");
  await chrome.storage.local.set({ entries: (entries as Entry[]).filter((x) => x.id !== id) });
}

export async function rememberJob(id: string) {
  const { jobs = [] } = await chrome.storage.local.get("jobs");
  await chrome.storage.local.set({ jobs: [...(jobs as string[]).filter((j) => j !== id), id].slice(-20) });
}
export async function recentJobs(): Promise<string[]> {
  const { jobs = [] } = await chrome.storage.local.get("jobs");
  return (jobs as string[]).slice(-8).reverse();
}
export async function forgetJob(id: string) {
  const { jobs = [] } = await chrome.storage.local.get("jobs");
  await chrome.storage.local.set({ jobs: (jobs as string[]).filter((j) => j !== id) });
}

export const LIVE = new Set(["running", "awaiting_approval"]);

// Plain-language labels -------------------------------------------------------------
export const SOURCE = {
  decision: { label: "decided", color: "var(--color-decided)" },
  llm: { label: "model", color: "var(--color-model)" },
  cache: { label: "remembered", color: "var(--color-replayed)" },
  replay: { label: "replayed", color: "var(--color-replayed)" },
  user: { label: "you", color: "var(--color-you)" },
  mcp: { label: "AI tool", color: "var(--color-agent)" },
} as Record<string, { label: string; color: string }>;

export function why(esc?: string | null): string {
  if (!esc) return "";
  const drift = esc.match(/^replay_drift@\d+\/?(.*)$/);
  if (drift) return "page changed since recording" + (drift[1] ? ` · ${why(drift[1])}` : "");
  return (
    {
      low_confidence: "not sure, asked the model",
      needs_text: "needed text to type",
      needs_option: "needed a dropdown choice",
      vision: "looked at the screen",
      think: "needed reasoning",
      loop_guard: "page didn't change, re-checked",
      decision_error: "decision service error",
      already_filled: "field already filled",
      bad_choice: "re-checked the choice",
      login: "waited for you to log in",
    } as Record<string, string>
  )[esc] ?? esc.replace(/_/g, " ");
}

export const STATUS: Record<string, { label: string; tone: string }> = {
  running: { label: "Running", tone: "text-[#b45309]" },
  awaiting_approval: { label: "Needs you", tone: "text-you" },
  finished: { label: "Done", tone: "text-decided" },
  success: { label: "Done", tone: "text-decided" },
  max_steps: { label: "Stopped at step limit", tone: "text-model" },
  needs_user: { label: "Stopped for you", tone: "text-model" },
  rejected: { label: "Rejected", tone: "text-ink-2" },
  blocked: { label: "Blocked by site rules", tone: "text-model" },
  cancelled: { label: "Stopped", tone: "text-ink-2" },
  budget: { label: "Spending limit reached", tone: "text-model" },
  error: { label: "Failed", tone: "text-model" },
};

export function describe(s: Step): string {
  const a = s.action;
  const target = s.target?.name ? `“${s.target.name}”` : "";
  switch (a.kind) {
    case "type": return `Type “${a.text ?? ""}”${target ? ` into ${target}` : ""}`;
    case "click": return `Click ${target || "element"}`;
    case "select": return `Choose “${a.option ?? ""}”${target ? ` in ${target}` : ""}`;
    case "scroll": return `Scroll ${a.direction ?? "down"}`;
    case "back": return "Go back";
    case "navigate": return `Open ${a.url ?? ""}`;
    case "finish": return a.answer ? `Finished: ${a.answer}` : "Finished";
    case "wait_user": return "Waited for you";
    case "fill_many": return `Filled ${a.fields?.length ?? 0} fields at once`;
    case "ask_user": return a.answer ?? "Asked you";
    case "fail": return a.answer ?? "Could not continue";
    default: return a.kind;
  }
}
