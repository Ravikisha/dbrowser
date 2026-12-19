import { useEffect, useRef, useState } from "react";
import { ArrowUp, Link2, Table2, Users } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { BorderBeam } from "@/components/magicui/border-beam";
import { ModeSwitch } from "@/components/ModeSwitch";
import { MODES, type Agents, type Mode } from "@/lib/api";
import { cn } from "@/lib/utils";

export type ComposerValue = { goal: string; extract: string; url: string; newTab: boolean; show: boolean; agents: Agents; tabIds: number[] | null };

export function Composer({ disabled, busy, onRun, onExtractOnly, preset, mode, onMode, agents, onAgents, selectedTabs }: {
  disabled: boolean; busy: boolean; preset: string; mode: Mode; onMode: (m: Mode) => void;
  agents: Agents; onAgents: (a: Agents) => void; selectedTabs: number[];
  onRun: (v: ComposerValue) => Promise<void>; onExtractOnly: (instruction: string) => Promise<void>;
}) {
  const [goal, setGoal] = useState("");
  const [extract, setExtract] = useState("");
  const [url, setUrl] = useState("");
  const [showExtract, setShowExtract] = useState(false);
  const [showUrl, setShowUrl] = useState(false);
  const [newTab, setNewTab] = useState(false);
  const [show, setShow] = useState(true);
  const [useSelected, setUseSelected] = useState(true);
  const ta = useRef<HTMLTextAreaElement>(null);

  useEffect(() => { if (preset) { setGoal(preset); ta.current?.focus(); } }, [preset]);
  useEffect(() => { // autosize
    const t = ta.current; if (!t) return;
    t.style.height = "0px"; t.style.height = Math.min(t.scrollHeight, 160) + "px";
  }, [goal]);

  const submit = async () => {
    if (disabled) return;
    if (!goal.trim()) {
      if (extract.trim()) return onExtractOnly(extract.trim());
      ta.current?.focus(); return;
    }
    const tabIds = useSelected && selectedTabs.length > 1 ? selectedTabs : null;
    await onRun({ goal: goal.trim(), extract: extract.trim(), url: url.trim(), newTab, show, agents, tabIds });
    setGoal("");
  };

  return (
    <div className="relative rounded-2xl border border-line bg-sheet p-2.5 shadow-[0_8px_24px_-12px_rgba(25,23,51,.18)] focus-within:border-agent/50">
      {busy ? <BorderBeam size={90} duration={4} /> : null}
      <div className="mb-1.5 flex items-center gap-1.5">
        <ModeSwitch value={mode} onChange={onMode} />
        <div role="radiogroup" aria-label="Agents" className="ml-auto inline-flex items-center rounded-lg bg-paper p-0.5">
          <Users className="mx-1 size-3.5 text-ink-3" aria-hidden />
          {([["one", "One"], ["auto", "Smart"], ["many", "Many"]] as const).map(([v, l]) => (
            <button key={v} role="radio" aria-checked={agents === v} onClick={() => onAgents(v)}
              title={v === "one" ? "A single agent" : v === "auto" ? "Decide per task: one agent, or several working in parallel" : "Always split into parallel agents"}
              className={cn("rounded-md px-1.5 py-0.5 text-[12px] font-medium transition-colors",
                agents === v ? (v === "many" ? "bg-agent text-white" : "bg-sheet text-ink shadow-[0_1px_2px_rgba(25,23,51,.1)]") : "text-ink-2 hover:text-ink")}>
              {l}
            </button>
          ))}
        </div>
      </div>
      {selectedTabs.length > 1 ? (
        <button type="button" onClick={() => setUseSelected((v) => !v)} aria-pressed={useSelected}
          className={cn("mb-1 inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[12px] font-medium",
            useSelected ? "bg-agent-soft text-agent" : "text-ink-3 line-through")}>
          Run in the {selectedTabs.length} selected tabs at once
        </button>
      ) : null}
      {mode !== "ask" ? <p className={cn("mb-1 px-1 text-[11.5px]", mode === "auto" ? "text-[#9a6a00]" : "text-agent")}>{MODES.find((m) => m.value === mode)?.hint}</p> : null}
      {agents === "many" ? <p className="mb-1 px-1 text-[11.5px] text-ink-3">Several agents work at the same time, each with its own cursor. One task per line, or one sentence I'll split.</p> : null}
      <Textarea
        ref={ta}
        rows={2}
        value={goal}
        onChange={(e) => setGoal(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } }}
        placeholder={disabled ? "Waiting for the dbrowser server…" : agents === "many" ? "e.g. Compare the price of AirPods Pro on Amazon, Flipkart and Croma" : "Tell dbrowser what to do in this tab"}
        aria-label="Task"
        className="px-1 pt-0.5"
      />
      {showExtract ? (
        <Input className="mt-1.5" value={extract} onChange={(e) => setExtract(e.target.value)} placeholder="Then collect: e.g. product names and prices" aria-label="Data to collect" />
      ) : null}
      {showUrl ? (
        <Input className="mt-1.5" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="Start at https://…" aria-label="Start URL" />
      ) : null}
      <div className="mt-1.5 flex items-center gap-0.5">
        <Toggle on={showExtract} onClick={() => setShowExtract((v) => !v)} label="Collect data" short="Data"><Table2 /></Toggle>
        <Toggle on={showUrl} onClick={() => setShowUrl((v) => !v)} label="Start URL" short="URL"><Link2 /></Toggle>
        <span className="mx-0.5 h-4 w-px shrink-0 bg-line" />
        <Switch checked={newTab} onChange={setNewTab} label="New tab" />
        <Switch checked={show} onChange={setShow} label="Cursor" />
        <Button variant="agent" size="icon" className="ml-auto size-8 rounded-xl" disabled={disabled} onClick={submit} aria-label="Run task" title="Run (Enter)">
          <ArrowUp className="!size-4" />
        </Button>
      </div>
      {showExtract && !goal.trim() && extract.trim() ? (
        <div className="mt-1 px-1 text-[11.5px] text-ink-3">No task typed: Run collects this data from the current tab.</div>
      ) : null}
    </div>
  );
}

function Toggle({ on, onClick, label, short, children }: { on: boolean; onClick: () => void; label: string; short: string; children: React.ReactNode }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={on} title={label} aria-label={label}
      className={cn("inline-flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-md px-1.5 text-[12.5px] transition-colors [&_svg]:size-3.5",
        on ? "bg-agent-soft text-agent" : "text-ink-2 hover:bg-paper hover:text-ink")}>
      {children}<span>{short}</span>
    </button>
  );
}
