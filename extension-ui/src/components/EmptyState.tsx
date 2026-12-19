import { useEffect, useRef } from "react";
import { animate } from "animejs";
import { AgentGlyph } from "./run/AgentGlyph";
import { reducedMotion } from "@/lib/utils";

const EXAMPLES = [
  "Search this site for wireless earbuds and open the top result",
  "Add the first item on this page to the cart",
  "Collect every product name and price on this page",
];

export function EmptyState({ host, onPick, mode }: { host: string; onPick: (t: string) => void; mode: string }) {
  const glyph = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!glyph.current || reducedMotion()) return;
    // one quiet entrance: the cursor drifts in and "clicks" once
    animate(glyph.current, { x: [-28, 0], y: [18, 0], opacity: [0, 1], duration: 900, ease: "outExpo" });
    animate(glyph.current, { scale: [1, 0.82, 1], duration: 260, delay: 950, ease: "inOutSine" });
  }, []);
  return (
    <div className="px-1 pt-6 pb-2">
      <span ref={glyph} className="inline-block"><AgentGlyph size={28} /></span>
      <h2 className="mt-3 text-[19px] leading-tight font-semibold tracking-[-0.01em] text-ink">
        What should I do{host ? ` on ${host}` : ""}?
      </h2>
      <p className="mt-1 max-w-[34ch] text-[13px] text-ink-2">
        {mode === "auto"
          ? "I work in this tab with your logins. Auto mode: I won't stop to ask, except at a login wall."
          : mode === "strict"
            ? "I work in this tab with your logins, and show you every action for approval first."
            : "I work in this tab with your logins, and stop to ask before anything you'd want to approve."}
      </p>
      <div className="mt-4 flex flex-col items-start gap-1.5">
        {EXAMPLES.map((e) => (
          <button key={e} onClick={() => onPick(e)}
            className="rounded-lg border border-line bg-sheet px-2.5 py-1.5 text-left text-[12.5px] text-ink-2 transition-colors hover:border-agent/40 hover:text-ink">
            {e}
          </button>
        ))}
      </div>
    </div>
  );
}
