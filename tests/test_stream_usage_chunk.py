# tests/test_stream_usage_chunk.py
"""回归:stream_options.include_usage=true 时流末尾必须带 usage 块。

OpenAI 流式协议契约:客户端显式请求 include_usage 时, finish_reason 块之后、
[DONE] 之前要发一个 choices 为空数组、携带 usage 的 chunk。旧实现完全没有
该能力(/v1/capabilities 自认 not_implemented), 依赖 usage 的流式客户端
(如 LiteLLM 计费)拿不到 token 统计。
"""
import importlib.util
import json
import pathlib
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load_api_module():
    spec = importlib.util.spec_from_file_location(
        "phantom_stream_usage", ROOT / "server" / "api_server.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


api = _load_api_module()


def _route():
    return api._build_model_route(
        {"id": "rm", "name": "R", "owned_by": "u", "api": "browser",
         "capabilities": {"supports_streaming": True}},
        domain="custom.example", url="https://custom.example/chat", selectors={},
    )


def _completed_job(prompt, answer, conversation_id):
    api.BROWSER_JOBS.clear()
    api.BROWSER_QUEUE.clear()
    api.BROWSER_EVENTS.clear()
    api.BROWSER_DELTAS.clear()
    route = _route()
    job = api.new_browser_job(
        prompt, domain=route.domain, model=route.id, conversation_id=conversation_id,
    )
    job.update(status="claimed", tab_id=7, client_id="c-usage",
               lease_expires_at=time.time() + 60)
    api.finish_browser_job(job["id"], "completed",
                           result={"assistant": answer, "key": "k", "tool_call": None})
    return route, job


def _collect(route, job, include_usage):
    stream = api.iter_live_browser_sse(
        job, route, request_key="", full_prompt=job["message"],
        tool_choice="auto", timeout_sec=2, include_usage=include_usage,
    )
    raws = list(stream)
    chunks = [json.loads(r[len("data: "):]) for r in raws
              if r.startswith("data: ") and "[DONE]" not in r]
    return raws, chunks


def test_include_usage_emits_terminal_usage_chunk_before_done():
    prompt = "输入提示词内容较长。" * 20
    route, job = _completed_job(prompt, "短答案", "usage-stream-on")
    raws, chunks = _collect(route, job, include_usage=True)
    usage_chunks = [c for c in chunks if c.get("usage")]
    assert len(usage_chunks) == 1
    usage_chunk = usage_chunks[0]
    assert usage_chunk["choices"] == []
    assert usage_chunk["usage"]["total_tokens"] == (
        usage_chunk["usage"]["prompt_tokens"] + usage_chunk["usage"]["completion_tokens"]
    )
    assert usage_chunk["usage"]["prompt_tokens"] > usage_chunk["usage"]["completion_tokens"]
    # usage 块必须在 finish_reason 块之后、[DONE] 之前
    finish_index = next(i for i, r in enumerate(raws) if '"finish_reason":"stop"' in r)
    usage_index = next(i for i, r in enumerate(raws) if '"usage"' in r)
    done_index = next(i for i, r in enumerate(raws) if "[DONE]" in r)
    assert finish_index < usage_index < done_index


def test_without_include_usage_no_usage_chunk():
    route, job = _completed_job("prompt", "answer", "usage-stream-off")
    _, chunks = _collect(route, job, include_usage=False)
    assert all(not c.get("usage") for c in chunks)


def test_chat_endpoint_passes_stream_options_include_usage(monkeypatch, tmp_path):
    monkeypatch.setattr(api, "DATA_FILE", str(tmp_path / "conversations.json"))
    monkeypatch.setattr(api, "route_has_executable_profile", lambda route: True)
    route = _route()
    monkeypatch.setattr(api, "_routes", {"rm": route})
    monkeypatch.setattr(api, "_aliases", {})
    monkeypatch.setattr(api, "activate_browser_for_job", lambda job: None)
    api.IDEMPOTENCY.clear()

    def fake_new_browser_job(message, **kwargs):
        job = {"id": "job-usage-http", "conversation_id": "c", "status": "completed",
               "model": kwargs["model"], "message": message,
               "request_meta": kwargs.get("request_meta") or {},
               "result": {"assistant": "ok", "key": "k", "tool_call": None}}
        api.BROWSER_JOBS[job["id"]] = job
        api.BROWSER_DELTAS[job["id"]] = []
        ev = threading.Event()
        ev.set()
        api.BROWSER_EVENTS[job["id"]] = ev
        return job

    monkeypatch.setattr(api, "new_browser_job", fake_new_browser_job)
    resp = api.app.test_client().post(
        "/v1/chat/completions",
        json={"model": "rm", "messages": [{"role": "user", "content": "hi"}],
              "stream": True, "stream_options": {"include_usage": True}},
    )
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert '"usage"' in body
    assert "data: [DONE]" in body