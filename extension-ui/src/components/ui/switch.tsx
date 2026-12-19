import { cn } from "@/lib/utils";

export function Switch({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className="group inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-1 py-0.5 text-[12.5px] text-ink-2 hover:text-ink"
    >
      <span className={cn("relative h-4 w-7 shrink-0 rounded-full transition-colors", checked ? "bg-agent" : "bg-line")}>
        <span className={cn("absolute top-0.5 left-0 size-3 rounded-full bg-white shadow transition-transform", checked ? "translate-x-[14px]" : "translate-x-[2px]")} />
      </span>
      {label}
    </button>
  );
}
