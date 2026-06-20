# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

PC Master is a multi-Agent PC build recommendation system built on LangGraph. Users interact via a multi-turn conversational chat interface — the Agent asks follow-up questions to gather requirements (budget, usage, preferences), then generates a complete hardware configuration with compatibility guarantees. The chat uses SSE streaming for real-time Agent status updates.

## Commands

### Backend
```bash
cd backend
pip install -e ".[dev]"          # install with dev deps (pytest, httpx)
uvicorn pc_master.api:app --reload  # start API server (localhost:8000)
pytest                            # run all tests (mock bypasses DB/Milvus/LLM)
pytest tests/test_graph.py        # run single test file
python -m crawler                 # scrape ZOL data into MySQL
python -m scripts.import_to_milvus  # MySQL → Milvus vector import
```

### Frontend
```bash
cd frontend
npm install
npm run dev                       # Vite dev server (localhost:5173)
npm run build                     # type-check + production build
```

### Database
```bash
mysql -u root -p < backend/db_init.sql  # initialize schema (run once)
```

## Architecture

### LangGraph Agent Flow

The core graph is defined in `backend/src/pc_master/graph.py`. Execution order:

```
START → IntentAgent → PlannerAgent → WebSearchAgent → BuildAgent → CheckAgent
                                                                          │
                                                          passed ────────→ OptimizeAgent → OutputAgent → END
                                                          !passed & retry<2 → BuildAgent (with feedback)
                                                          !passed & retry>=2 → OptimizeAgent (with warnings)
```

- **Conditional routing** after CheckAgent: `route_after_check()` in `graph.py` decides based on `compatibility_report.passed` and `retry_count`
- **Reflection feedback loop**: CheckAgent generates `build_feedback` (specific fix instructions) that flows back to BuildAgent via State, capped at `MAX_RETRIES=2`
- **retry_count** is incremented in `_build_node()` wrapper, only when CheckAgent has already reported failures

### Agent Patterns

All Agents inherit from `BaseAgent` (`agents/base.py`) which provides:
- `LLMClient` instance with `chat_json()`, `chat_text()`, `chat_with_tools()` methods
- `_record_llm_fallback()` for graceful degradation logging
- `react_loop()` — generic ReAct Think→Act→Observe cycle with OpenAI function calling

| Agent | Pattern | Key Behavior |
|---|---|---|
| BuildAgent | **ReAct** | Calls `rag_search`/`db_query` tools up to 8 steps, parses final JSON into HardwarePart list, fuzzy-matches candidate names |
| CheckAgent | **Reflection** | Two-phase: (1) deterministic rule engine, (2) LLM assessment. Merges reports, generates `build_feedback` for retry |
| Others | LLM | IntentAgent (regex fallback), PlannerAgent, WebSearchAgent, OptimizeAgent, OutputAgent |

### State

`BuildState` (`state.py`) is a TypedDict flowing through all nodes. Key fields:
- `user_input` → `parsed_intent` → `plan` → `web_search_results` → `candidate_build` → `compatibility_report` → `optimized_build` → `final_answer`
- `build_feedback`: string carrying CheckAgent's fix instructions back to BuildAgent
- `messages`: session memory trail (short-term, per-request, no persistence)
- `retry_count`: loop counter to prevent infinite check→build cycles

### Compatibility Rules

`tools/compatibility_rules.py` implements deterministic checks (no LLM dependency):
- CPU socket ↔ motherboard chipset (via keyword matching in `CPU_MODEL_TO_SOCKET` and `CPU_SOCKET_TO_CHIPSETS`)
- Platform ↔ memory type (DDR4/DDR5 per chipset)
- CPU TDP ↔ cooler rated TDP (tiered lookup tables)
- GPU length ↔ case max GPU length
- 8-category completeness check

Detection functions use longest-match-first keyword search to avoid false positives (e.g., "b650" not matching "b6500").

### Data Layer

- **MySQL** (`db.py`): read-only interface, `fetch_products_by_category()` returns name/price/source_url sorted by price
- **Milvus** (`rag/milvus_store.py`): vector search per category with HNSW index (COSINE metric), lazy client init, auto-fallback to empty list when unavailable
- **Embeddings** (`rag/embeddings.py`): OpenAI text-embedding-3-small, `build_hardware_text()` constructs searchable text from category+name+price
- **Price matching** (`tools/default_tools.py`): `price_lookup()` uses `SequenceMatcher` with 0.55 threshold for fuzzy product name matching

### Degradation Strategy

Every layer has fallback: LLM unavailable → local rule/regex/default config; Milvus unavailable → MySQL full query; Tavily unavailable → skip WebSearchAgent. The system always returns a result.

### Chat Interface (SSE)

The API uses Server-Sent Events for multi-turn conversation:

```
POST /api/chat/start    → create session, returns {session_id}
POST /api/chat/{id}     → SSE stream with events:
  data: {"type":"thinking", "agent":"...", "content":"..."}
  data: {"type":"message",  "content":"..."}
  data: {"type":"build",    "data":[...], "price_report":{}, "compatibility_report":{}}
  data: {"type":"done"}
GET  /api/health        → health check
GET  /api/options       → form option lists
```

Chat flow is managed by `chat.py` with three phases:
- **gathering**: LLM analyzes conversation history to determine if info is sufficient (budget + usage). If not, asks follow-up questions. If sufficient, transitions to generating.
- **generating**: Calls `run_pc_build_assistant()` with the summarized requirements, pushes thinking events during execution, then yields build + message + done events.
- **refining**: User asks modifications (e.g., "swap to NVIDIA"), LLM analyzes intent, re-runs the graph with updated requirements.

Sessions are stored in-memory via `session_store.py` (session_id → ChatSession). No persistence — lost on restart.

### Frontend

Vue 3 + TypeScript chat interface. Components:
- `App.vue`: chat layout — message list + input box + build result panel
- `components/ChatMessage.vue`: single message bubble (user/assistant/thinking)
- `components/BuildCard.vue`: hardware configuration table + price + compatibility status
- `api/client.ts`: SSE streaming via `fetch` + `ReadableStream` (POST-based SSE, `EventSource` only supports GET)

Types: `ChatMessage`, `SSEEvent`, `HardwarePart`, `PriceReport`, `CompatibilityReport`

## Key Conventions

- All prompts are centralized in `backend/src/pc_master/prompts/` as Python constants
- Agent execution logs go into `State["messages"]` via `append_message()` in `session_memory.py`
- Tool definitions for BuildAgent's ReAct loop are in `prompts/build.py` (`BUILD_TOOL_DEFINITIONS`)
- Tests mock external dependencies (no real DB/Milvus/LLM connection needed)
- `pythonpath` in pyproject.toml includes both `src` and `.` so `crawler` package is importable in tests