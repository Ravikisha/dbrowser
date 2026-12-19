import { useCallback, useEffect, useState } from "react";
import { Tabs } from "@/components/ui/tabs";
import { Composer, type ComposerValue } from "@/components/Composer";
import { EmptyState } from "@/components/EmptyState";
import { Workflows } from "@/components/Workflows";
import { Settings } from "@/components/Settings";
import { RunCard } from "@/components/run/RunCard";
import { TeamCard } from "@/components/run/TeamCard";
import { DataTable } from "@/components/run/DataTable";
import { AgentGlyph } from "@/components/run/AgentGlyph";
import { useConnection } from "@/hooks/useConnection";
import { activeTab, type Agents, api, type Entry, forgetEntry, type Layout, loadCloseWhenDone, loadMode, loadPrefs, loadSettings, type Mode, post, recentEntries, rememberEntry, saveMode, savePrefs, type ExtractData, LIVE, type Job, type Team } from "@/lib/api";
import { cn } from "@/lib/utils";

type View = "runs" | "workflows" | "settings";
type Extract = { id: string; instruction: string; data?: ExtractData; error?: string };

export default function App() {
  const conn = useConnection();
  const [ready, setReady] = useState(false);
  const [view, setView] = useState<View>("runs");
  const [entries, setEntries] = useState<Entry[]>([]);
  const [mode, setModeState] = useState<Mode>("ask");
  const setMode = (m: Mode) => { setModeState(m); saveMode(m); };
  const [agents, setAgentsState] = useState<Agents>("auto");
  const [layout, setLayoutState] = useState<Layout>("tabs");
  const setAgents = (a: Agents) => { setAgentsState(a); savePrefs({ agents: a }); };
  const setLayout = (l: Layout) => { setLayoutState(l); savePrefs({ layout: l }); };
  const [selectedTabs, setSelectedTabs] = useState<number[]>([]);
  const [extracts, setExtracts] = useState<Extract[]>([]);
  const [host, setHost] = useState("");
  const [preset, setPreset] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [wfVersion, setWfVersion] = useState(0);

  useEffect(() => {
    loadSettings().then(async () => {
      setEntries(await recentEntries()); setModeState(await loadMode());
      const pr = await loadPrefs(); setAgentsState(pr.agents); setLayoutState(pr.layout); setReady(true);
    });
    // Ctrl/Shift-click several tabs in Chrome: the panel offers to run in all of them at once.
    const refreshSelected = () => chrome.tabs.query({ highlighted: true, currentWindow: true })
      .then((ts) => setSelectedTabs(ts.filter((t) => /^https?:/.test(t.url ?? "")).map((t) => t.id!)))
      .catch(() => {});
    refreshSelected();
    chrome.tabs.onHighlighted.addListener(refreshSelected);
    const refreshHost = () => activeTab().then((t) => {
      try {
        const u = new URL(t?.url ?? "");
        setHost(/^https?:$/.test(u.protocol) ? u.host.replace(/^www\./, "") : "");
      } catch { setHost(""); }
    });
    refreshHost();
    chrome.tabs.onActivated.addListener(refreshHost);
    chrome.tabs.onUpdated.addListener(refreshHost);
    const onEvent = (m: { type: string; event?: { kind: string; task_id?: string } }) => {
      if (m.type === "event" && m.event?.task_id && m.event.kind === "approval") addEntry({ kind: "job", id: m.event.task_id });
    };
    chrome.runtime.onMessage.addListener(onEvent);
    return () => {
      chrome.tabs.onActivated.removeListener(refreshHost);
      chrome.tabs.onUpdated.removeListener(refreshHost);
      chrome.runtime.onMessage.removeListener(onEvent);
      chrome.tabs.onHighlighted.removeListener(refreshSelected);
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Keep the composer's beam honest: is any visible run still live?
  useEffect(() => {
    if (!entries.length) return setBusy(false);
    let alive = true;
    const check = async () => {
      const states = await Promise.all(entries.slice(0, 5).map((e) => e.kind === "team"
        ? api<Team>(`/teams/${e.id}`).then((t) => (t.live ? "running" : t.status)).catch(() => "")
        : api<Job>(`/tasks/${e.id}`).then((j) => j.status).catch(() => "")));
      if (alive) setBusy(states.some((s) => LIVE.has(s)));
    };
    check();
    const t = setInterval(check, 1500);
    return () => { alive = false; clearInterval(t); };
  }, [entries]);

  const addEntry = useCallback(async (e: Entry) => {
    await rememberEntry(e);
    setEntries((x) => [e, ...x.filter((y) => y.id !== e.id)]);
    setView("runs");
  }, []);
  const addJob = useCallback((id: string) => addEntry({ kind: "job", id }), [addEntry]);
  const dismiss = useCallback(async (id: string) => {
    await forgetEntry(id);
    setEntries((x) => x.filter((y) => y.id !== id));
  }, []);

  const run = async (v: ComposerValue) => {
    setError("");
    try {
      const body: Record<string, unknown> = { goal: v.goal, browser: "extension", show: v.show, start_url: v.url || null,
        extract: v.extract || null, mode, agents: v.agents, layout, tab_ids: v.tabIds, close_when_done: await loadCloseWhenDone() };
      if (!v.newTab && !v.tabIds) body.tab_id = (await activeTab())?.id;
      const r = await post<{ id: string; kind: "team" | "task" }>("/tasks", body);
      await addEntry({ kind: r.kind === "team" ? "team" : "job", id: r.id });
    } catch (e) { setError(String((e as Error).message)); }
  };

  const extractOnly = async (instruction: string) => {
    setError("");
    const local: Extract = { id: crypto.randomUUID(), instruction };
    setExtracts((x) => [local, ...x]);
    setView("runs");
    try {
      const d = await post<ExtractData>("/extract", { instruction, tab_id: (await activeTab())?.id });
      setExtracts((x) => x.map((e) => (e.id === local.id ? { ...e, data: d } : e)));
    } catch (e) {
      setExtracts((x) => x.map((it) => (it.id === local.id ? { ...it, error: String((e as Error).message) } : it)));
    }
  };

  const connected = conn.status === "connected";
  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-2 border-b border-line bg-sheet/80 px-3 py-2 backdrop-blur">
        <AgentGlyph size={16} />
        <span className="text-[14px] font-semibold tracking-[-0.01em]">dbrowser</span>
        <span className={cn("ml-1 inline-flex items-center gap-1 text-[11.5px]", connected ? "text-decided" : conn.status === "connecting" ? "text-[#b45309]" : "text-model")}
          title={conn.error || conn.status}>
          <span className={cn("size-1.5 rounded-full", connected ? "bg-decided" : conn.status === "connecting" ? "bg-[#b45309] animate-pulse" : "bg-model")} />
          {connected ? "connected" : conn.status === "connecting" ? "connecting" : conn.error === "server not running" ? "server not running" : "offline"}
        </span>
        <div className="ml-auto">
          <Tabs value={view} onChange={setView} items={[{ value: "runs", label: "Runs" }, { value: "workflows", label: "Workflows" }, { value: "settings", label: "Settings" }]} />
        </div>
      </header>

      <main className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
        {view === "runs" ? (
          <div className="space-y-2.5">
            {!connected && ready ? (
              <div className="rounded-xl border border-model/30 bg-[#fdeeea] p-3 text-[12.5px] text-ink">
                <b className="font-semibold">Can't reach the dbrowser server.</b> Start it with <code className="rounded bg-sheet px-1">start.bat</code> (or <code className="rounded bg-sheet px-1">python -m dbrowser.cli serve</code>), then wait a few seconds.
              </div>
            ) : null}
            {extracts.map((x) => (
              <article key={x.id} className="rounded-xl border border-line bg-sheet p-3">
                <div className="flex items-start gap-2">
                  <h3 className="flex-1 text-[13.5px] font-medium">Collect: {x.instruction}</h3>
                  <button className="text-[11.5px] text-ink-3 hover:text-ink" onClick={() => setExtracts((e) => e.filter((i) => i.id !== x.id))}>Dismiss</button>
                </div>
                {x.error ? <p className="mt-1 text-[12px] text-model">{x.error}</p> : x.data ? <DataTable data={x.data} /> : <p className="mt-1 animate-pulse text-[12px] text-ink-3">Reading the page…</p>}
              </article>
            ))}
            {entries.map((e) => e.kind === "team"
              ? <TeamCard key={e.id} id={e.id} onDismiss={dismiss} onSaved={() => setWfVersion((v) => v + 1)} />
              : <RunCard key={e.id} id={e.id} onDismiss={dismiss} onSaved={() => setWfVersion((v) => v + 1)} onRetry={(nid) => addEntry({ kind: "job", id: nid })} />)}
            {ready && !entries.length && !extracts.length ? <EmptyState host={host} mode={mode} onPick={(t) => setPreset(t + " ")} /> : null}
          </div>
        ) : view === "workflows" ? (
          <Workflows onStarted={addJob} version={wfVersion} />
        ) : (
          <Settings conn={conn} layout={layout} onLayout={setLayout} />
        )}
      </main>

      {view === "runs" ? (
        <footer className="border-t border-line bg-paper px-3 pt-2 pb-3">
          {error ? <p className="mb-1.5 text-[12px] text-model">{error}</p> : null}
          <Composer disabled={!connected} busy={busy} onRun={run} onExtractOnly={extractOnly} preset={preset} mode={mode} onMode={setMode}
            agents={agents} onAgents={setAgents} selectedTabs={selectedTabs} />
        </footer>
      ) : null}
    </div>
  );
}
