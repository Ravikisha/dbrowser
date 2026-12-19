import { useEffect, useState } from "react";
import { Switch } from "@/components/ui/switch";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, httpBase, type Layout, loadCloseWhenDone, type Rules, saveSettings, savePrefs, settings, type Conn } from "@/lib/api";
import { cn } from "@/lib/utils";

export function Settings({ conn, layout, onLayout }: { conn: Conn; layout: Layout; onLayout: (l: Layout) => void }) {
  const s = settings();
  const [server, setServer] = useState(s.server);
  const [token, setToken] = useState(s.token);
  const [saved, setSaved] = useState(false);
  const [rules, setRules] = useState<Rules | null>(null);
  const [budget, setBudget] = useState("");
  const [closeDone, setCloseDone] = useState(false);
  const [ruleMsg, setRuleMsg] = useState("");
  useEffect(() => {
    api<Rules>("/rules").then((r) => { setRules(r); setBudget(r.daily_budget_usd != null ? String(r.daily_budget_usd) : ""); }).catch(() => {});
    loadCloseWhenDone().then(setCloseDone);
  }, []);
  const putRules = async (patch: Rules) => {
    const next = { ...(rules ?? {}), ...patch };
    try { setRules(await api<Rules>("/rules", { method: "PUT", body: JSON.stringify(next) })); setRuleMsg("Saved"); }
    catch (e) { setRuleMsg(String((e as Error).message)); }
    setTimeout(() => setRuleMsg(""), 1800);
  };
  const save = async () => {
    await saveSettings(server, token);
    chrome.runtime.sendMessage({ type: "reconnect" }).catch(() => {});
    setSaved(true); setTimeout(() => setSaved(false), 1800);
  };
  const dash = `${httpBase()}/dashboard${s.token ? `?token=${encodeURIComponent(s.token)}` : ""}`;
  return (
    <div className="space-y-4 px-1 pt-2">
      <section className="space-y-1.5">
        <label className="block text-[12.5px] font-medium text-ink" htmlFor="srv">Server</label>
        <Input id="srv" value={server} onChange={(e) => setServer(e.target.value)} placeholder="ws://127.0.0.1:8000/ext" />
        <label className="block pt-1 text-[12.5px] font-medium text-ink" htmlFor="tok">Access token</label>
        <Input id="tok" value={token} onChange={(e) => setToken(e.target.value)} placeholder="Leave empty on your own computer" type="password" />
        <div className="flex items-center gap-2 pt-1">
          <Button variant="default" onClick={save}>Save and reconnect</Button>
          {saved ? <span className="text-[12px] text-decided">Saved</span> : null}
        </div>
        <p className="text-[12px] text-ink-3">Now: {conn.status}{conn.error ? ` (${conn.error})` : ""}</p>
      </section>
      <section className="space-y-1.5 border-t border-line pt-3">
        <div className="text-[12.5px] font-medium text-ink">When several agents work at once, open them in</div>
        <div role="radiogroup" className="inline-flex rounded-lg bg-paper p-0.5">
          {([["tabs", "Tabs"], ["windows", "Side-by-side windows"]] as const).map(([v, l]) => (
            <button key={v} role="radio" aria-checked={layout === v} onClick={() => onLayout(v)}
              className={cn("rounded-md px-2 py-0.5 text-[12px] font-medium", layout === v ? "bg-sheet text-ink shadow-[0_1px_2px_rgba(25,23,51,.1)]" : "text-ink-2 hover:text-ink")}>{l}</button>
          ))}
        </div>
        <p className="text-[12px] text-ink-3">Tabs: all agents run at the same time, you see one tab. Windows: every cursor is visible at once.</p>
      </section>
      <section className="space-y-2 border-t border-line pt-3">
        <div className="text-[12.5px] font-medium text-ink">Safety and spending</div>
        <Switch checked={!!rules?.auto_payments} onChange={(v) => putRules({ auto_payments: v })} label="Allow Auto mode to make payments" />
        <p className="text-[12px] text-ink-3">Off: in Auto mode a payment step stops the run instead of paying.</p>
        <div className="flex items-center gap-2">
          <label htmlFor="bud" className="text-[12.5px] text-ink-2">Daily budget $</label>
          <Input id="bud" className="h-7 w-24" inputMode="decimal" placeholder="none" value={budget} onChange={(e) => setBudget(e.target.value)}
            onBlur={() => putRules({ daily_budget_usd: budget.trim() ? Number(budget) : null })} />
          {ruleMsg ? <span className="text-[12px] text-decided">{ruleMsg}</span> : null}
        </div>
        <Switch checked={closeDone} onChange={(v) => { setCloseDone(v); savePrefs({ closeWhenDone: v }); }} label="Close agent tabs when a team finishes" />
      </section>
      <section className="space-y-1 border-t border-line pt-3 text-[12.5px] text-ink-2">
        <a className="font-medium text-agent hover:underline" href={dash} target="_blank" rel="noreferrer">Open cost dashboard</a>
        <p>Approval requests also appear as desktop notifications, so you can leave this panel closed.</p>
        <p className="text-ink-3">Step colours: <span className="text-decided">decided</span> without generating text, <span className="text-model">model</span> needed, <span className="text-replayed">replayed</span> from memory, <span className="text-you">you</span>.</p>
      </section>
    </div>
  );
}
