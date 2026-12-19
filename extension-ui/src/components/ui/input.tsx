import * as React from "react";
import { cn } from "@/lib/utils";

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(({ className, ...props }, ref) => (
  <input
    ref={ref}
    className={cn(
      "h-8 w-full rounded-lg border border-line bg-sheet px-2.5 text-[13px] text-ink placeholder:text-ink-3 outline-none transition-shadow focus:border-agent focus:shadow-[0_0_0_3px_var(--color-agent-soft)]",
      className,
    )}
    {...props}
  />
));
Input.displayName = "Input";
