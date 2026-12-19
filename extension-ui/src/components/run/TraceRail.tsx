import { useLayoutEffect, useRef } from "react";
import { animate, stagger } from "animejs";
import { describe, SOURCE, why, type Step } from "@/lib/api";
import { reducedMotion } from "@/lib/utils";
import { AgentGlyph } from "./AgentGlyph";

export function TraceRail({ steps, live, color }: { steps: Step[]; live: boolean; color?: string }) {
  const list = useRef<HTMLOListElement>(null);
  const glyph = useRef<HTMLDivElement>(null);
  const seen = useRef(0);

  useLayoutEffect(() => {
    const ol = list.current;
    if (!ol) return;
    const items = Array.from(ol.querySelectorAll<HTMLElement>("[data-step]"));
    const fresh = items.slice(seen.current);
    const first = seen.current === 0;
    seen.current = items.length;
    if (!reducedMotion() && fresh.length) {
      animate(fresh, { opacity: [0, 1], x: [-6, 0], duration: 380, ease: "outExpo", delay: first ? stagger(45) : 0 });
      animate(fresh.map((li) => li.querySelector("[data-dot]")!), { scale: [0, 1], duration: 520, ease: "outBack(2.2)", delay: first ? stagger(45) : 80 });
    }
    // The cursor glides down to the slot under the newest step while the run is live.
    const g = glyph.current;
    if (g) {
      const last = items[items.length - 1];
      const y = last ? last.offsetTop + last.offsetHeight + 4 : 2;
      if (reducedMotion()) g.style.transform = `translateY(${y}px)`;
      else animate(g, { y, duration: 520, ease: "outExpo" });
    }
  }, [steps.length, live]);

  return (
    <div className="relative pl-5">
      <div className="absolute top-1.5 bottom-1.5 left-[6.5px] w-px bg-line" aria-hidden />
      <ol ref={list} className="relative space-y-1.5">
        {steps.map((s) => {
          const src = SOURCE[s.action.source ?? ""] ?? { label: s.action.source ?? "", color: "var(--color-ink-3)" };
          const reason = s.error ? s.error : why(s.escalated) || (s.approval ? approvalText(s.approval) : "");
          return (
            <li key={s.step + s.action.kind} data-step className="relative">
              <span
                data-dot
                className="absolute top-[5px] -left-5 size-[11px] rounded-full ring-[2.5px] ring-sheet"
                style={{ background: s.error ? "var(--color-model)" : src.color }}
              />
              <div className="flex items-baseline justify-between gap-2">
                <span className="min-w-0 truncate text-[13px] text-ink" title={describe(s)}>{describe(s)}</span>
                <span className="tnum shrink-0 text-[11.5px] font-medium" style={{ color: src.color }}>
                  {src.label}
                  {s.action.confidence != null && s.action.source === "decision" ? ` ${Math.round(s.action.confidence * 100)}%` : ""}
                </span>
              </div>
              {s.target?.ctx ? <div className="truncate text-[11.5px] text-ink-3">in “{s.target.ctx}”</div> : null}
              {s.action.fields?.length ? (
                <ul className="mt-0.5 space-y-px">
                  {s.action.fields.map((f, n) => (
                    <li key={n} className="flex items-center gap-1 truncate text-[11.5px] text-ink-2">
                      <AgentGlyph size={10} color={["var(--color-agent)", "#2f6feb", "#0e9f9a", "#c026d3", "#d97706"][n % 5]} />
                      {f.target?.name ? `${f.target.name}: ` : ""}“{f.text ?? f.option}”
                    </li>
                  ))}
                </ul>
              ) : null}
              {reason ? <div className={s.error ? "text-[11.5px] text-model" : "text-[11.5px] text-ink-3"}>{reason}</div> : null}
            </li>
          );
        })}
      </ol>
      {live ? (
        <div ref={glyph} className="pointer-events-none absolute top-0 -left-[1px] flex items-center gap-1.5" style={{ transform: "translateY(2px)" }}>
          <span className="animate-pulse"><AgentGlyph size={15} color={color} /></span>
          <span className="text-[11.5px] text-ink-3">{steps.length ? "working…" : "reading the page…"}</span>
        </div>
      ) : null}
      {live ? <div className="h-6" /> : null}
    </div>
  );
}

function approvalText(a: string) {
  const [kind, verdict] = a.split(":");
  const k = { login: "login", payment: "payment", send: "sending", delete: "deleting", injection: "suspicious page text", host: "site rule", risk: "risky step" }[kind] ?? kind;
  const v = { approve: "approved by you", reject: "rejected by you", continue: "you logged in", timeout: "no answer" }[verdict] ?? verdict;
  return `${k}: ${v}`;
}
