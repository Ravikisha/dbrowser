import { useEffect, useState } from "react";
import { api, type Conn } from "@/lib/api";

// Connection status from the worker, cross-checked with the server so it can never stay wrong.
export function useConnection() {
  const [conn, setConn] = useState<Conn>({ status: "connecting", server: "" });
  useEffect(() => {
    let alive = true;
    const apply = (s: Conn | undefined) => alive && s && setConn(s);
    chrome.runtime.sendMessage({ type: "getState" }).then(apply).catch(() => {});
    const onMsg = (m: { type: string; state?: Conn }) => { if (m.type === "state") apply(m.state); };
    chrome.runtime.onMessage.addListener(onMsg);
    const t = setInterval(async () => {
      let st: Conn | undefined;
      try { st = await chrome.runtime.sendMessage({ type: "getState" }); } catch { /* worker waking */ }
      if (st && st.status !== "connected") {
        try {
          const h = await api<{ extension: boolean }>("/health");
          if (h.extension) st = { ...st, status: "connected", error: "" };
          else chrome.runtime.sendMessage({ type: "reconnect" }).catch(() => {});
        } catch {
          st = { ...st, status: "disconnected", error: "server not running" };
        }
      }
      apply(st);
    }, 3000);
    return () => { alive = false; clearInterval(t); chrome.runtime.onMessage.removeListener(onMsg); };
  }, []);
  return conn;
}
