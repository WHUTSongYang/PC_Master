from ..src.pc_master.graph import run_pc_build_assistant

if __name__ == "__main__":
    state = run_pc_build_assistant("预算 8000 元，主要玩 3A 游戏，想要 RTX 显卡")
    print(state["final_answer"])
