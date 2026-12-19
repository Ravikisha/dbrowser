import { useEffect, useState } from "react";
import { Play, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, post, activeTab, loadMode, type Workflow } from "@/lib/api";

export function Workflows({ onStarted, version }: { onStarted: (id: string) => void; version: number }) {
  const [list, setList] = useState<Workflow[] | null>(null);
  const [err, setErr] = useState("");
  const [values, setValues] = useState<Record<string, Record<string, string>>>({});
  const load = () => api<Workflow[]>("/workflows").then(setList).catch((e) => setErr(String(e.message)));
  useEffect(() => { load(); }, [version]);

  const run = async (w: Workflow) => {
    setErr("");
    try {
      const tab = await activeTab();
      const { id } = await post<{ id: string }>(`/workflows/${w.id}/run`, { browser: "extension", tab_id: tab?.id, values: values[w.id] ?? {}, mode: await loadMode() });
      onStarted(id);
    } catch (e) { setErr(String((e as Error).message)); }
  };
  const remove = async (w: Workflow) => { await api(`/workflows/${w.id}`, { method: "DELETE" }); load(); };

  if (err) return <p className="p-2 text-[12.5px] text-model">{err}</p>;
  if (!list) return <div className="m-1 h-16 animate-pulse rounded-xl bg-sheet" />;
  if (!list.length)
    return (
      <div className="px-1 pt-6">
        <h2 className="text-[16px] font-semibold text-ink">No saved workflows yet</h2>
        <p className="mt-1 max-w-[36ch] text-[13px] text-ink-2">
          Finish a task, then choose “Save as workflow”. Replays repeat the same clicks without calling a model, so they're nearly free.
        </p>
      </div>
    );
  return (
    <ul className="space-y-2">
      {list.map((w) => (
        <li key={w.id} className="rounded-xl border border-line bg-sheet p-3">
          <div className="flex items-start gap-2">
            <div className="min-w-0 flex-1">
              <div className="truncate text-[13.5px] font-medium text-ink">{w.name}</div>
              <div className="truncate text-[12px] text-ink-3">{w.steps} steps · run {w.runs} {w.runs === 1 ? "time" : "times"}</div>
            </div>
            <Button size="sm" variant="ghost" aria-label={`Delete ${w.name}`} onClick={() => remove(w)}><Trash2 /></Button>
            <Button size="sm" variant="agent" onClick={() => run(w)}><Play />Run</Button>
          </div>
          {Object.keys(w.slots).length ? (
            <div className="mt-2 grid grid-cols-[auto_1fr] items-center gap-x-2 gap-y-1">
              {Object.entries(w.slots).map(([k, v]) => (
                <label key={k} className="contents">
                  <span className="text-[12px] text-ink-2">{k.replace(/_/g, " ")}</span>
                  <Input className="h-7" defaultValue={v}
                    onChange={(e) => setValues((s) => ({ ...s, [w.id]: { ...(s[w.id] ?? {}), [k]: e.target.value } }))} />
                </label>
              ))}
            </div>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
