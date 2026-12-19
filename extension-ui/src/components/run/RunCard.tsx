import { useState } from "react";
import { Square, Bookmark, X, Check, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ShinyText } from "@/components/magicui/shiny-text";
import { useJob } from "@/hooks/useJob";
import { httpBase, LIVE, post, settings, STATUS, tabColor } from "@/lib/api";
import { AgentGlyph } from "./AgentGlyph";
import { TraceRail } from "./TraceRail";
import { ApprovalBox } from "./ApprovalBox";
import { DataTable } from "./DataTable";
import { Ticker } from "./Ticker";

export function RunCard({ id, onDismiss, onSaved, onRetry, compact = false }: {
  id: string; onDismiss: (id: string) => void; onSaved: () => void; onRetry?: (newId: string) => void; compact?: boolean }) {
  const { job, lost, refresh } = useJob(id, () => onDismiss(id));
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState("");
  const [saved, setSaved] = useState(false);
  const [err, setErr] = useState("");
  if (!job) return <div className="h-16 animate-pulse rounded-xl bg-sheet" />;

  const live = LIVE.has(job.status);
  const r = job.result ?? {};
  const steps = r.steps ?? job.steps ?? [];
  const u = job.usage ?? {};
  const st = STATUS[job.status] ?? { label: job.status, tone: "text-ink-2" };
  const tokens = (u.input_tokens ?? 0) + (u.output_tokens ?? 0);
  const canSave = (job.status === "finished" || job.status === "success") && job.kind === "task" && !saved;
  const tok = settings().token;
  const color = tabColor(job.tab_id);
  const est = job.estimate?.screenshot_agent_usd ?? 0;
  const ratio = !live && (u.cost_usd ?? 0) > 0 && est > (u.cost_usd ?? 0) ? est / (u.cost_usd ?? 1) : 0;
  const retryable = ["error", "needs_user", "max_steps", "budget", "cancelled"].includes(job.status) && steps.length > 0;
  const retry = async () => {
    setErr("");
    try { const r = await post<{ id: string }>(`/tasks/${id}/retry`, {}); onRetry?.(r.id); }
    catch (e) { setErr(String((e as Error).message)); }
  };

  const save = async () => {
    setErr("");
    try { await post(`/tasks/${id}/save_workflow`, { name: name.trim() || job.goal.slice(0, 40) }); setSaved(true); setNaming(false); onSaved(); }
    catch (e) { setErr(String((e as Error).message)); }
  };

  return (
    <article className={compact ? "group rounded-lg border border-line bg-paper/60 p-2.5" : "group rounded-xl border border-line bg-sheet p-3 shadow-[0_1px_0_rgba(25,23,51,.03)]"}>
      <header className="mb-2 flex items-start gap-2">
        {job.tab_id != null ? <span className="mt-0.5 shrink-0" title="This run's cursor colour"><AgentGlyph size={13} color={color} /></span> : null}
        <h3 className="min-w-0 flex-1 text-[13.5px] leading-snug font-medium text-ink">
          {job.kind === "workflow" ? <span className="text-replayed">Replay · </span> : job.kind === "schedule" ? <span className="text-ink-3">Scheduled · </span> : null}
          {job.goal}
          {job.mode && job.mode !== "ask" && !compact ? (
            <span className={job.mode === "auto" ? "ml-1.5 rounded bg-you-soft px-1 text-[11px] font-semibold text-[#9a6a00]" : "ml-1.5 rounded bg-agent-soft px-1 text-[11px] font-semibold text-agent"}>
              {job.mode === "auto" ? "Auto" : "Strict"}
            </span>
          ) : null}
        </h3>
        <span className={`shrink-0 text-[12px] font-semibold ${st.tone}`}>
          {job.status === "running" ? <ShinyText>{st.label}</ShinyText> : st.label}
        </span>
        {!live ? (
          <button aria-label="Dismiss" onClick={() => onDismiss(id)} className="-mt-0.5 -mr-1 rounded p-0.5 text-ink-3 opacity-0 transition-opacity group-hover:opacity-100 hover:text-ink focus-visible:opacity-100">
            <X className="size-3.5" />
          </button>
        ) : null}
      </header>

      {job.approval ? <ApprovalBox jobId={id} approval={job.approval} onDone={refresh} /> : null}
      <TraceRail steps={steps} live={live && !job.approval} color={color} />
      {r.answer && !live ? <p className="mt-2 rounded-lg bg-paper px-2.5 py-1.5 text-[12.5px] text-ink">{r.answer}</p> : null}
      {r.data ? <DataTable data={r.data} csvHref={`${httpBase()}/tasks/${id}/data.csv${tok ? `?token=${encodeURIComponent(tok)}` : ""}`} /> : null}
      {lost ? <p className="mt-2 text-[12px] text-model">Lost contact with the server. Retrying…</p> : null}
      {canSave && !naming && !compact ? (
        <button onClick={() => { setName(job.goal.slice(0, 40)); setNaming(true); }}
          className="mt-2 flex w-full items-center gap-2 rounded-lg border border-dashed border-replayed/40 bg-[#f1f5fe] px-2.5 py-1.5 text-left text-[12.5px] text-ink hover:border-replayed">
          <Bookmark className="size-3.5 text-replayed" />
          <span><b className="font-semibold">Save as workflow</b> to repeat this run later without model calls (about $0).</span>
        </button>
      ) : null}

      <footer className="mt-2.5 flex items-center gap-1 border-t border-line pt-2 text-[11.5px] text-ink-3">
        <span className="mr-auto">
          {steps.length} {steps.length === 1 ? "step" : "steps"} · <Ticker value={u.cost_usd ?? 0} format={(n) => `$${n.toFixed(4)}`} /> ·{" "}
          <Ticker value={tokens} format={(n) => `${Math.round(n).toLocaleString()} tokens`} />
          {ratio >= 1.5 ? <span className="text-decided" title={`A screenshot-only agent would cost about $${est.toFixed(4)} for these steps (estimate)`}> · ≈{ratio.toFixed(0)}× cheaper (est.)</span> : null}
        </span>
        {retryable && onRetry ? <Button size="sm" variant="ghost" onClick={retry}><RotateCcw />Retry from here</Button> : null}
        {live ? <Button size="sm" variant="ghost" onClick={() => post(`/tasks/${id}/cancel`).then(refresh)}><Square />Stop</Button> : null}

        {saved ? <span className="inline-flex items-center gap-1 text-decided"><Check className="size-3.5" />Saved</span> : null}
      </footer>
      {naming ? (
        <div className="mt-2 flex gap-1.5">
          <Input autoFocus value={name} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && save()} aria-label="Workflow name" />
          <Button size="default" variant="agent" onClick={save}>Save</Button>
          <Button size="default" variant="ghost" onClick={() => setNaming(false)}>Cancel</Button>
        </div>
      ) : null}
      {err ? <div className="mt-1 text-[11.5px] text-model">{err}</div> : null}
    </article>
  );
}
