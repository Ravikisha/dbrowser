// Magic UI "Animated Shiny Text" (MIT), adapted: a sheen sweeping across live status text.
import { cn } from "@/lib/utils";

export function ShinyText({ children, className, color = "#b45309" }: { children: React.ReactNode; className?: string; color?: string }) {
  return (
    <span
      className={cn(
        "animate-shiny bg-clip-text [background-size:200%_100%]",
        "bg-[linear-gradient(110deg,var(--shine)_35%,#ffffff_50%,var(--shine)_65%)]",
        className,
      )}
      style={{ "--shine": color, color: "transparent", WebkitTextFillColor: "transparent" } as React.CSSProperties}
    >
      {children}
    </span>
  );
}
