from pc_master.graph import run_pc_build_assistant


def test_graph_generates_final_answer(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    state = run_pc_build_assistant("预算 6000 元，主要玩游戏")

    assert "final_answer" in state
    assert "智能装机推荐" in state["final_answer"]
    assert any(part.get("category") == "Cooler" for part in state["candidate_build"])
