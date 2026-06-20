from fastapi.testclient import TestClient

from pc_master import api


def test_health_returns_model_status(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    client = TestClient(api.app)

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["api_key_configured"] is False




def test_chat_start_creates_session() -> None:
    client = TestClient(api.app)

    response = client.post("/api/chat/start")

    assert response.status_code == 200
    assert "session_id" in response.json()
    assert len(response.json()["session_id"]) == 12


def test_chat_message_returns_sse_stream(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    from pc_master.chat import make_sse_event
    from pc_master.session_store import create_session

    # 创建真实 session
    session = create_session()

    # monkeypatch process_message 返回简单 SSE 流
    def fake_process_message(session_obj, user_msg, llm):
        yield make_sse_event("thinking", agent="gathering", content="正在分析需求...")
        yield make_sse_event("message", content="请告诉我预算大概多少？")
        yield make_sse_event("done")

    monkeypatch.setattr(api, "process_message", fake_process_message)

    client = TestClient(api.app)

    response = client.post(
        f"/api/chat/{session.session_id}",
        json={"message": "我想配电脑"},
    )

    assert response.status_code == 200
    # SSE 响应内容包含 data: 行
    text = response.text
    assert "data:" in text
    assert "thinking" in text
