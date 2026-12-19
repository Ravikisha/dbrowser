import { cn } from "@/lib/utils";

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { value: T; label: string; count?: number }[] }) {
  return (
    <div role="tablist" className="flex gap-0.5 rounded-lg bg-paper p-0.5">
      {items.map((it) => (
        <button
          key={it.value}
          role="tab"
          aria-selected={value === it.value}
          onClick={() => onChange(it.value)}
          className={cn(
            "rounded-md px-2.5 py-1 text-[12.5px] font-medium transition-colors",
            value === it.value ? "bg-sheet text-ink shadow-[0_1px_2px_rgba(25,23,51,.08)]" : "text-ink-2 hover:text-ink",
          )}
        >
          {it.label}
          {it.count ? <span className="tnum ml-1 text-ink-3">{it.count}</span> : null}
        </button>
      ))}
    </div>
  );
}
