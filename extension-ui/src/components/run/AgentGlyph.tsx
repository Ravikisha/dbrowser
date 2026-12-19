// The agent's cursor: the same shape the page overlay draws, so panel and page read as one agent.
export function AgentGlyph({ size = 14, color = "var(--color-agent)" }: { size?: number; color?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden>
      <path d="M2 1.5 L14 7.2 L8.6 8.6 L6.6 14.2 Z" fill={color} stroke="white" strokeWidth="1.2" strokeLinejoin="round" />
    </svg>
  );
}
