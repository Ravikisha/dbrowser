"""A tiny fake OpenAI-compatible server (Chat Completions + /models) for offline tests.

`FakeOpenAI.script` is a list of canned replies served first (status, headers, json-or-text body);
once empty, the default handler answers: a tool call when the request has `tools`, JSON text otherwise.
"""

from __future__ import annotations

import http.server
import json
import threading


class FakeOpenAI:
    def __init__(self):
        self.requests: list[dict] = []  # {"path", "headers", "body"}
        self.script: list[tuple[int, dict, object]] = []
        self.tool_call: tuple[str, dict] | None = ("click", {"ref": 3})
        self.json_content: str = '{"query": "laptop"}'
        self.usage = {"prompt_tokens": 120, "completion_tokens": 15, "prompt_tokens_details": {"cached_tokens": 20}}
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status: int, headers: dict, body: object):
                raw = body if isinstance(body, (bytes, str)) else json.dumps(body)
                raw = raw.encode() if isinstance(raw, str) else raw
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                outer.requests.append({"path": self.path, "headers": dict(self.headers), "body": None})
                self._send(200, {}, {"object": "list", "data": [{"id": "fake-model"}]})

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n) or b"{}")
                outer.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                if outer.script:
                    self._send(*outer.script.pop(0))
                    return
                self._send(200, {}, outer.default_reply(body))

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.srv.server_address[1]}/v1"

    def default_reply(self, body: dict) -> dict:
        if "tools" in body and self.tool_call:
            name, args = self.tool_call
            msg = {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}],
            }
        else:
            msg = {"role": "assistant", "content": self.json_content}
        return {"choices": [{"index": 0, "message": msg}], "usage": self.usage}

    def start(self) -> FakeOpenAI:
        self.thread.start()
        return self

    def stop(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()


def completion(content: str | None = None, tool: tuple[str, str] | None = None, usage: dict | None = None) -> dict:
    msg: dict = {"role": "assistant", "content": content}
    if tool:
        msg["tool_calls"] = [{"id": "c", "type": "function", "function": {"name": tool[0], "arguments": tool[1]}}]
    return {"choices": [{"message": msg}], "usage": usage or {"prompt_tokens": 10, "completion_tokens": 5}}
