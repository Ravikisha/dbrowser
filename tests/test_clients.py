import json

import httpx

from dbrowser.config import Config
from dbrowser.decision import GeminiDecisionClient, Question, text_block
from dbrowser.generative import GeminiLLM


def _cfg():
    c = Config()
    c.api_key = "k"
    return c


async def test_decision_client_wire_format():
    seen = {}

    def handler(req: httpx.Request):
        seen["url"] = str(req.url)
        seen["key"] = req.headers["x-goog-api-key"]
        seen["body"] = json.loads(req.content)
        return httpx.Response(
            200,
            json={
                "answers": {
                    "target": {
                        "type": "choice",
                        "choice": "e2",
                        "probabilities": {"e1": 0.05, "e2": 0.9, "none": 0.05},
                        "confidence": 0.9,
                    },
                    "done": {"type": "noul", "noul": 0.02, "confidence": 0.98},
                },
                "usage": {
                    "total_tokens": 120,
                    "total_input_tokens": 120,
                    "total_output_tokens": 0,
                    "input_tokens_by_modality": [{"modality": "text", "tokens": 120}],
                },
            },
        )

    c = GeminiDecisionClient(_cfg(), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    r = await c.decide(
        [text_block("hi")],
        {
            "target": Question("choice", "pick", {"e1": "a", "e2": "b", "none": "c"}),
            "done": Question("noul", "done?"),
        },
    )
    assert seen["url"].endswith("/v1beta/decisions") and seen["key"] == "k"
    assert seen["body"]["model"] == "gemini-decision-1"
    assert seen["body"]["questions"]["target"]["criteria"] == {"e1": "a", "e2": "b", "none": "c"}
    assert "criteria" not in seen["body"]["questions"]["done"]
    assert r.answers["target"].choice == "e2" and r.answers["target"].confidence == 0.9
    assert r.answers["done"].yes == 0.02
    assert r.input_tokens == 120


async def test_llm_client_parses_function_call():
    def handler(req: httpx.Request):
        body = json.loads(req.content)
        assert body["toolConfig"]["functionCallingConfig"]["mode"] == "ANY"
        assert ":generateContent" in str(req.url)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"functionCall": {"name": "type_text", "args": {"ref": 7, "text": "hi", "submit": True}}}]
                        }
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 900,
                    "candidatesTokenCount": 12,
                    "thoughtsTokenCount": 30,
                    "cachedContentTokenCount": 600,
                },
            },
        )

    llm = GeminiLLM(_cfg(), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    r = await llm.next_action("prompt")
    assert (r.action.kind, r.action.ref, r.action.text, r.action.submit) == ("type", 7, "hi", True)
    assert r.input_tokens == 900 and r.cached_tokens == 600 and r.output_tokens == 42


async def test_transient_503_is_retried(monkeypatch):
    import dbrowser.config as cfgmod

    async def no_sleep(_):
        return None

    monkeypatch.setattr("asyncio.sleep", no_sleep)
    calls = {"n": 0}

    def handler(req: httpx.Request):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503, json={"error": {"status": "UNAVAILABLE"}})
        return httpx.Response(
            200, json={"answers": {"done": {"type": "noul", "noul": 0.1, "confidence": 0.9}}, "usage": {"total_input_tokens": 5}}
        )

    c = GeminiDecisionClient(_cfg(), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    r = await c.decide([text_block("x")], {"done": Question("noul", "done?")})
    assert calls["n"] == 3 and r.answers["done"].yes == 0.1
    assert cfgmod.post_with_retry  # exported helper
