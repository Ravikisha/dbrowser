import { useEffect, useState } from "react";
import { api, LIVE, type Job } from "@/lib/api";

export function useJob(id: string, onGone: () => void) {
  const [job, setJob] = useState<Job | null>(null);
  const [lost, setLost] = useState(false);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    let timer: number | undefined;
    const load = async () => {
      try {
        const j = await api<Job>(`/tasks/${id}`);
        if (!alive) return;
        setJob(j); setLost(false);
        if (LIVE.has(j.status)) timer = window.setTimeout(load, 700);
      } catch (e) {
        if (!alive) return;
        if (String(e).includes("404")) return onGone();
        setLost(true); timer = window.setTimeout(load, 3000);
      }
    };
    load();
    return () => { alive = false; clearTimeout(timer); };
  }, [id, tick]); // eslint-disable-line react-hooks/exhaustive-deps
  return { job, lost, refresh: () => setTick((t) => t + 1) };
}
