import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
