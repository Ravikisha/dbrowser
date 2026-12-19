import { useEffect, useRef, useState } from "react";
import { animate, stagger } from "animejs";
import { Square, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ShinyText } from "@/components/magicui/shiny-text";
import { api, post, tabColor, type Team } from "@/lib/api";
import { reducedMotion } from "@/lib/utils";
import { RunCard } from "./RunCard";
import { DataTable } from "./DataTable";
import { Ticker } from "./Ticker";
import { AgentGlyph } from "./AgentGlyph";

const PHASE: Record<string, string> = { planning: "Splitting the work", running: "Agents working", merging: "Combining results" };

export function TeamCard({ id, onDismiss, onSaved }: { id: string; onDismiss: (id: string) => void; onSaved: () => void }) {
  const [team, setTeam] = useState<Team | null>(null);
  const [err, setErr] = useState("");
  const cursors = useRef<HTMLDivElement>(null);
  const shown = useRef(0);

  useEffect(() => {
    let alive = true, t: number | undefined;
    const load = async () => {
      try {
        const v = await api<Team>(`/teams/${id}`);
        if (!alive) return;
        setTeam(v); setErr("");
        if (v.live) t = window.setTimeout(load, 900);
      } catch (e) {
        if (!alive) return;
        if (String(e).includes("404")) return onDismiss(id);
        setErr(String((e as Error).message)); t = window.setTimeout(load, 3000);
      }
    };
    load();
    return () => { alive = false; clearTimeout(t); };
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  // When the agents appear, their cursors fan out from one point (one orchestrated moment).
  useEffect(() => {
    const n = team?.members.length ?? 0;
    if (!cursors.current || n === shown.current || reducedMotion()) return;
    shown.current = n;
    animate(cursors.current.querySelectorAll("[data-c]"), { x: [-12 * 2, 0], opacity: [0, 1], rotate: [-25, 0], duration: 600, ease: "outBack(1.8)", delay: stagger(90) });
  }, [team?.members.length]);

  if (!team) return <div className="h-20 animate-pulse rounded-xl bg-sheet" />;
  const u = team.usage ?? {};
  return (
    <article className="group rounded-xl border border-agent/25 bg-sheet p-3 shadow-[0_10px_30px_-18px_rgba(106,76,226,.6)]">
      <header className="flex items-start gap-2">
        <div ref={cursors} className="mt-0.5 flex -space-x-1">
          {(team.members.length ? team.members : [{ id: "p", tab_id: null }]).map((m, i) => (
            <span key={m.id} data-c style={{ zIndex: 10 - i }}>
              <AgentGlyph size={15} color={tabColor(m.tab_id)} />
            </span>
          ))}
        </div>
        <h3 className="min-w-0 flex-1 text-[13.5px] leading-snug font-medium text-ink">
          <span className="text-agent">Team · </span>{team.goal}
          {team.mode !== "ask" ? <span className="ml-1.5 rounded bg-you-soft px-1 text-[11px] font-semibold text-[#9a6a00]">{team.mode === "auto" ? "Auto" : "Strict"}</span> : null}
        </h3>
        <span className="shrink-0 text-[12px] font-semibold">
          {team.live ? <ShinyText color="#6a4ce2">{PHASE[team.status] ?? team.status}</ShinyText>
            : <span className={team.status === "finished" ? "text-decided" : "text-model"}>{team.status === "finished" ? "Done" : team.status}</span>}
        </span>
        {!team.live ? <button aria-label="Dismiss" onClick={() => onDismiss(id)} className="rounded p-0.5 text-ink-3 opacity-0 group-hover:opacity-100 hover:text-ink focus-visible:opacity-100"><X className="size-3.5" /></button> : null}
      </header>

      {team.members.length ? (
        <p className="mt-1 text-[12px] text-ink-3">{team.members.length} agents, each in its own window. Their cursors use these colours.</p>
      ) : null}
      <div className="mt-2 space-y-1.5">
        {team.members.map((m) => <RunCard key={m.id} id={m.id} compact onDismiss={() => {}} onSaved={onSaved} />)}
      </div>

      {team.answer ? <p className="mt-2.5 rounded-lg bg-agent-soft px-2.5 py-2 text-[13px] text-ink">{team.answer}</p> : null}
      {team.data ? <DataTable data={team.data} /> : null}
      {err ? <p className="mt-1 text-[12px] text-model">{err}</p> : null}

      <footer className="mt-2.5 flex items-center gap-1 border-t border-line pt-2 text-[11.5px] text-ink-3">
        <span className="mr-auto">
          {team.members.length} agents · <Ticker value={u.cost_usd ?? 0} format={(n) => `$${n.toFixed(4)}`} /> ·{" "}
          <Ticker value={(u.input_tokens ?? 0) + (u.output_tokens ?? 0)} format={(n) => `${Math.round(n).toLocaleString()} tokens`} />
        </span>
        {team.live ? <Button size="sm" variant="ghost" onClick={() => post(`/teams/${id}/cancel`)}><Square />Stop all</Button> : null}
      </footer>
    </article>
  );
}
