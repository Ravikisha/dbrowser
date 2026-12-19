import { useEffect, useRef, useState } from "react";
import { animate } from "animejs";
import { Button } from "@/components/ui/button";
import { post, type Approval } from "@/lib/api";
import { reducedMotion } from "@/lib/utils";

const LABEL: Record<string, string> = { approve: "Approve", reject: "Reject", continue: "I've logged in" };

export function ApprovalBox({ jobId, approval, onDone }: { jobId: string; approval: Approval; onDone: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (box.current && !reducedMotion())
      animate(box.current, { opacity: [0, 1], y: [8, 0], scale: [0.98, 1], duration: 420, ease: "outBack(1.6)" });
  }, [approval.title, approval.detail]);
  const send = async (decision: string) => {
    setBusy(true); setErr("");
    try { await post(`/tasks/${jobId}/approval`, { decision }); onDone(); }
    catch (e) { setErr(String((e as Error).message)); }
    finally { setBusy(false); }
  };
  let host = "";
  try { host = new URL(approval.url).host; } catch { /* about:blank etc */ }
  return (
    <div ref={box} className="my-2 rounded-xl border border-you/50 bg-you-soft p-3">
      <div className="text-[13.5px] font-semibold text-ink">{approval.title}</div>
      <div className="mt-0.5 text-[12.5px] text-ink-2">{approval.detail}</div>
      {host ? <div className="mt-0.5 text-[11.5px] text-ink-3">on {host}</div> : null}
      <div className="mt-2.5 flex gap-2">
        {approval.options.map((o) => (
          <Button key={o} size="sm" disabled={busy} variant={o === "reject" ? "reject" : "approve"} onClick={() => send(o)}>
            {LABEL[o] ?? o}
          </Button>
        ))}
      </div>
      {err ? <div className="mt-1.5 text-[11.5px] text-model">{err}</div> : null}
    </div>
  );
}
