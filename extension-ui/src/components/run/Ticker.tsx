import { useEffect, useRef } from "react";
import { animate } from "animejs";
import { reducedMotion } from "@/lib/utils";

// Counts up to the new value instead of jumping (cost and tokens change every step).
export function Ticker({ value, format }: { value: number; format: (n: number) => string }) {
  const el = useRef<HTMLSpanElement>(null);
  const cur = useRef({ v: value });
  useEffect(() => {
    if (!el.current) return;
    if (reducedMotion() || cur.current.v === value) {
      cur.current.v = value;
      el.current.textContent = format(value);
      return;
    }
    const a = animate(cur.current, {
      v: value, duration: 650, ease: "outExpo",
      onUpdate: () => { if (el.current) el.current.textContent = format(cur.current.v); },
    });
    return () => { a.pause(); };
  }, [value]); // eslint-disable-line react-hooks/exhaustive-deps
  return <span ref={el} className="tnum">{format(value)}</span>;
}
