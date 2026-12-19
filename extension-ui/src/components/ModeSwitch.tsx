import { MODES, type Mode } from "@/lib/api";
import { cn } from "@/lib/utils";

export function ModeSwitch({ value, onChange }: { value: Mode; onChange: (m: Mode) => void }) {
  return (
    <div role="radiogroup" aria-label="Mode" className="inline-flex rounded-lg bg-paper p-0.5">
      {MODES.map((m) => (
        <button key={m.value} role="radio" aria-checked={value === m.value} title={m.hint} onClick={() => onChange(m.value)}
          className={cn("rounded-md px-2 py-0.5 text-[12px] font-medium transition-colors",
            value === m.value
              ? m.value === "auto" ? "bg-you text-white" : m.value === "strict" ? "bg-agent text-white" : "bg-sheet text-ink shadow-[0_1px_2px_rgba(25,23,51,.1)]"
              : "text-ink-2 hover:text-ink")}>
          {m.label}
        </button>
      ))}
    </div>
  );
}
