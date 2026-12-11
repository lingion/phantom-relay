# tests/test_chat_request_validation.py
"""回归:/v1/chat/completions 对畸形请求必须返回 4xx 错误信封,而不是 500。

根因复现:chat_completions 手工解析 messages/tools,假定 body 是 dict、
message 是 dict、content part 是 dict。真实 OpenAI 客户端会发送字符串
content parts(简写形式)或异常载荷,旧实现直接 AttributeError -> 500。
仓库已有健壮的 normalize_messages 却未在该入口接线。
"""
import importlib.util
import pathlib
import threading

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load_api_module():
    spec = importlib.util.spec_from_file_location(
        "phantom_chat_validation", ROOT / "server" / "api_server.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _setup(monkeypatch, tmp_path):
    api = _load_api_module()
    monkeypatch.setattr(api, "DATA_FILE", str(tmp_path / "conversations.json"))
    monkeypatch.setattr(api, "route_has_executable_profile", lambda route: True)
    route = api._build_model_route(
        {"id": "rm", "name": "R", "owned_by": "u", "api": "browser",
         "capabilities": {"supports_tool_calling": True}},
        domain="custom.example", url="https://custom.example/chat", selectors={},
    )
    monkeypatch.setattr(api, "_routes", {"rm": route})
    monkeypatch.setattr(api, "_aliases", {})
    monkeypatch.setattr(api, "activate_browser_for_job", lambda job: None)
    api.IDEMPOTENCY.clear()
    api.BROWSER_JOBS.clear()
    api.BROWSER_QUEUE.clear()
    api.BROWSER_EVENTS.clear()
    api.BROWSER_DELTAS.clear()
    return api


def test_non_dict_body_returns_400(monkeypatch, tmp_path):
    api = _setup(monkeypatch, tmp_path)
    resp = api.app.test_client().post("/v1/chat/completions", json=["not", "a", "dict"])
    assert resp.status_code == 400
    assert resp.get_json()["error"]["type"] == "invalid_request_error"


def test_string_content_parts_are_accepted(monkeypatch, tmp_path):
    api = _setup(monkeypatch, tmp_path)
    captured = {}

    def fake_new_browser_job(message, **kwargs):
        captured["message"] = message
        job = {"id": "job-validation-1", "conversation_id": "c", "status": "completed",
               "model": kwargs["model"], "message": message,
               "request_meta": kwargs.get("request_meta") or {},
               "result": {"assistant": "ok"}}
        api.BROWSER_JOBS[job["id"]] = job
        ev = threading.Event()
        ev.set()
        api.BROWSER_EVENTS[job["id"]] = ev
        return job

    monkeypatch.setattr(api, "new_browser_job", fake_new_browser_job)
    resp = api.app.test_client().post(
        "/v1/chat/completions",
        json={"model": "rm", "messages": [{"role": "user", "content": ["hello", "world"]}]},
    )
    assert resp.status_code == 200
    assert "hello" in captured["message"] and "world" in captured["message"]


def test_non_dict_message_entry_returns_400_not_500(monkeypatch, tmp_path):
    api = _setup(monkeypatch, tmp_path)
    resp = api.app.test_client().post(
        "/v1/chat/completions",
        json={"model": "rm", "messages": ["hello"]},
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"]["type"] == "invalid_request_error"


def test_mixed_content_parts_with_non_dict_does_not_crash(monkeypatch, tmp_path):
    api = _setup(monkeypatch, tmp_path)
    captured = {}

    def fake_new_browser_job(message, **kwargs):
        captured["message"] = message
        job = {"id": "job-validation-2", "conversation_id": "c", "status": "completed",
               "model": kwargs["model"], "message": message,
               "request_meta": kwargs.get("request_meta") or {},
               "result": {"assistant": "ok"}}
        api.BROWSER_JOBS[job["id"]] = job
        ev = threading.Event()
        ev.set()
        api.BROWSER_EVENTS[job["id"]] = ev
        return job

    monkeypatch.setattr(api, "new_browser_job", fake_new_browser_job)
    resp = api.app.test_client().post(
        "/v1/chat/completions",
        json={"model": "rm", "messages": [
            {"role": "user", "content": [{"type": "text", "text": "ok"}, "raw", None]},
        ]},
    )
    assert resp.status_code == 200
    assert "ok" in captured["message"]


def test_non_dict_tool_entry_returns_400_not_500(monkeypatch, tmp_path):
    api = _setup(monkeypatch, tmp_path)
    resp = api.app.test_client().post(
        "/v1/chat/completions",
        json={"model": "rm", "messages": [{"role": "user", "content": "hi"}],
              "tools": ["bad"]},
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"]["type"] == "invalid_request_error"


def test_messages_not_a_list_returns_400(monkeypatch, tmp_path):
    api = _setup(monkeypatch, tmp_path)
    resp = api.app.test_client().post(
        "/v1/chat/completions",
        json={"model": "rm", "messages": "hello"},
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"]["type"] == "invalid_request_error"