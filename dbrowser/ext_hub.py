"""Link between the backend and Chrome extensions (the clients' real, logged-in browsers).

The extension's service worker opens a WebSocket to /ext and says hello with its client token.
The backend sends commands  {"id", "op", "args"}  and the extension answers  {"id", "ok", "result" | "error"}.
The backend can also push events  {"type": "event", ...}  (approval requests, notifications).
One active connection per client (the newest wins).
"""

from __future__ import annotations

import asyncio
import itertools
import json
from typing import Any, Callable

from fastapi import WebSocket, WebSocketDisconnect


class ExtensionError(RuntimeError):
    pass


class ExtensionHub:
    def __init__(self, token: str | None = None, client_id: str = "local"):
        self.token = token or None  # only used by the standalone serve()
        self.client_id = client_id
        self._ws: WebSocket | None = None
        self._pending: dict[int, asyncio.Future] = {}
        self._ids = itertools.count(1)
        self.info: dict = {}
        self._connected = asyncio.Event()

    @property
    def connected(self) -> bool:
        return self._ws is not None

    async def wait_connected(self, timeout: float) -> bool:
        try:
            await asyncio.wait_for(self._connected.wait(), timeout)
            return True
        except asyncio.TimeoutError:
            return False

    async def serve(self, ws: WebSocket) -> None:
        """Standalone single-client handler (accept + hello + token check + attach)."""
        await ws.accept()
        hello = await read_hello(ws)
        if hello is None:
            return
        if self.token and hello.get("token") != self.token:
            await reject(ws, "bad token")
            return
        await self.attach(ws, hello)

    async def attach(self, ws: WebSocket, hello: dict) -> None:
        old, self._ws = self._ws, ws
        if old is not None:
            # Answers to calls sent on the old socket can never arrive (the extension replies on the socket it
            # received them on): fail them now instead of letting each wait out its full timeout.
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(ExtensionError("extension reconnected; the request was lost"))
            self._pending.clear()
            try:
                await old.close(code=4002)
            except Exception:
                pass
        self.info = {k: v for k, v in hello.items() if k != "token"}
        self._connected.set()
        await ws.send_text(json.dumps({"type": "welcome", "client": self.client_id}))
        try:
            while True:
                msg = json.loads(await ws.receive_text())
                if msg.get("type") == "ping":
                    await ws.send_text(json.dumps({"type": "pong"}))
                    continue
                fut = self._pending.pop(msg.get("id"), None)
                if fut and not fut.done():
                    if msg.get("ok"):
                        fut.set_result(msg.get("result"))
                    else:
                        fut.set_exception(ExtensionError(msg.get("error", "extension error")))
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            if self._ws is ws:
                self._ws = None
                self._connected.clear()
                for fut in self._pending.values():
                    if not fut.done():
                        fut.set_exception(ExtensionError("extension disconnected"))
                self._pending.clear()

    async def call(self, op: str, timeout: float = 30, **args: Any) -> Any:
        ws = self._ws
        if ws is None:
            raise ExtensionError("no browser extension connected")
        mid = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._pending[mid] = fut
        try:
            try:
                await ws.send_text(json.dumps({"id": mid, "op": op, "args": args}))
            except Exception as e:  # noqa: BLE001 - socket died between the check above and the send
                raise ExtensionError(f"could not send '{op}' to the extension: {type(e).__name__}") from e
            try:
                return await asyncio.wait_for(fut, timeout)
            except asyncio.TimeoutError:
                raise ExtensionError(f"extension did not answer '{op}' within {timeout:g}s "
                                     "(tab frozen, page busy, or the extension's service worker is asleep)") from None
        finally:
            self._pending.pop(mid, None)

    async def push(self, event: dict) -> bool:
        """Fire-and-forget event to the extension (notification, approval request)."""
        ws = self._ws
        if ws is None:
            return False
        try:
            await ws.send_text(json.dumps({"type": "event", **event}))
            return True
        except Exception:
            return False


async def read_hello(ws: WebSocket) -> dict | None:
    try:
        hello = json.loads(await asyncio.wait_for(ws.receive_text(), 10))
    except Exception:
        await ws.close(code=4000)
        return None
    if hello.get("type") != "hello":
        await ws.close(code=4000)
        return None
    return hello


async def reject(ws: WebSocket, reason: str) -> None:
    await ws.send_text(json.dumps({"type": "rejected", "reason": reason}))
    await ws.close(code=4001)


class HubRegistry:
    """One ExtensionHub per client; the hello token decides which."""

    def __init__(self, resolve: Callable[[str | None], Any]):
        self.resolve = resolve  # token -> Client | None
        self._hubs: dict[str, ExtensionHub] = {}

    def get(self, client_id: str) -> ExtensionHub:
        if client_id not in self._hubs:
            self._hubs[client_id] = ExtensionHub(client_id=client_id)
        return self._hubs[client_id]

    async def serve(self, ws: WebSocket) -> None:
        await ws.accept()
        hello = await read_hello(ws)
        if hello is None:
            return
        client = self.resolve(hello.get("token") or None)
        if client is None:
            await reject(ws, "bad token")
            return
        await self.get(client.id).attach(ws, hello)

    def connected_clients(self) -> list[str]:
        return [cid for cid, h in self._hubs.items() if h.connected]
