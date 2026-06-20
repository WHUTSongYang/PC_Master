# 智能电脑助手 — Agentic System

基于 FastAPI、Vue 3 + TypeScript、LangGraph、OpenAI、MySQL、Milvus 构建的全栈智能电脑助手。
支持多轮对话、5 类意图识别（闲聊/装机/升级/配置查询/修改配置）、ReAct 工具调用、
MCP 动态工具发现、Skill 自动感知激活、兼容性 Reflection 自修复、SSE 流式推送。

## 系统架构

### 对话流程

```
用户消息 → 意图识别（LLM / 正则降级）
            ↓
  ┌─ general_chat   ─→ LLM 直接回答
  │
  ├─ pc_spec_query  ─→ MCP 查询本机配置 → 格式化返回
  │
  ├─ upgrade_request ─→ gathering + MCP 自动注入本机配置
  │                       ↓
  │                   _run_build_graph（LangGraph）
  │                       ↓
  │                   refining 阶段
  │
  ├─ build_request  ─→ gathering（收集预算/用途）
  │                     ↓
  │                   _run_build_graph（LangGraph）
  │                     ↓
  │                   refining 阶段
  │
  └─ build_refine   ─→ refining（分析修改意图 → 重新生成）
```

### LangGraph 装机流程

```
user_input
    ↓
IntentAgent → PlannerAgent → WebSearchAgent
                                   ↓
                            BuildAgent ←──────────┐
     (ReAct: rag_search + db_query + MCP 动态工具)  │
                                   ↓              │
                            CheckAgent             │
            (规则引擎 + LLM Reflection)             │
                    ↓           ↓                  │
              兼容通过     不通过 & retry<2         │
                    ↓           ↑                  │
              OutputAgent ── build_feedback ───────┘
                    ↓
              装机方案报告
```

### 各 Agent 职责

| Agent | 模式 | 职责 |
|---|---|---|
| IntentAgent | LLM + 正则降级 | 解析预算、用途、品牌偏好 |
| PlannerAgent | LLM | 制定装机策略、分配预算比例、生成搜索关键词 |
| WebSearchAgent | Tavily API | 搜索市场行情和新品信息 |
| BuildAgent | **ReAct** | 内置工具 + Skill 工具 + MCP 动态工具，多轮循环选配 |
| CheckAgent | **Reflection** | 规则引擎先行 + LLM 综合评估，生成 build_feedback |
| OutputAgent | LLM | 生成 Markdown 装机推荐报告 |

## 关键特性

### Agent 自主感知 — Skill 系统

BuildAgent 在 ReAct 循环前自动匹配激活的 Skill，按需注入 prompt 和工具：

```
用户输入 → skill_registry.detect()
             ├─ PCSpecBuildSkill: 匹配"升级/换/我的电脑/兼容"关键词
             │   └─ on_activate() 预查本机配置 → state.local_spec
             │   └─ get_prompt_snippet() 注入 5 步执行流程
             ├─ (未来) GamingOptimizeSkill: 匹配"游戏/电竞/3A"
             └─ (未来) BudgetMinMaxSkill: 匹配"最便宜/性价比极致"
```

**新增 Skill 只需 2 步：** ① 在 `skills/` 目录创建模块继承 `AgentSkill`；② 在 `__init__.py` 加一行 import。不改 Agent 代码。

### MCP 动态工具发现

后端启动时自动连接所有已配置 MCP Server，调用 `list_tools()` 获得工具列表，
转换为 OpenAI Function Calling 格式注入 BuildAgent。新增 MCP Server 只改 `.env` 配置，零代码扩展。

```
mcp_manager._load_config()
    → discover_all_tools()
        → stdio_client → session.initialize() → session.list_tools()
        → Tool → MCPToolInfo (prefixed_name = "server__tool")
        → 缓存到 _discovered_tools

BuildAgent.run()
    → to_openai_tools() → OpenAI Function Calling 格式
    → _execute_tool("pc-spec__get_cpu_info") → call_prefixed_tool() 自动路由
```

### 全部关键特性

- **5 类意图识别**：general_chat / pc_spec_query / upgrade_request / build_request / build_refine，LLM 优先 + 正则降级
- **Skill 自动感知**：BuildAgent 启动时检测用户输入，自动匹配并激活对应 Skill，注入 prompt + 工具 + 预查数据
- **MCP 动态工具发现**：启动时自动发现所有 MCP Server 工具，Agent 工具路由按 `server__tool` 前缀自动分发
- **ReAct 工具调用**：BuildAgent 通过 OpenAI Function Calling 主动调用 `rag_search`（Milvus）和 `db_query`（MySQL），含预算硬约束
- **Reflection 自修复**：CheckAgent 发现兼容性问题后生成 build_feedback，路由回 BuildAgent 重选，最多 2 次
- **确定性兼容校验**：CPU socket、芯片组、DDR 版本、TDP、卡长、预算 6 类规则采用最长匹配关键词引擎
- **本机配置装机**：升级场景自动通过 MCP 查询真实配置，按兼容性约束选配，未更换部件保留原型号
- **全链路降级**：LLM/Milvus/Tavily/MCP 任一不可用时静默降级，系统始终可运行
- **SSE 流式推送**：POST-based SSE（thinking/message/build/done 四类事件）
- **参数可配置**：所有运行参数通过 `.env` 调整，无需改代码

## MCP 工具架构

```
BuildAgent / chat.py
        ↓
  mcp_client.py (MCPClientManager)
        ↓  工具发现: discover_all_tools() → list_tools()
        ↓  工具调用: call_prefixed_tool("pc-spec__get_cpu_info")
        ↓
  MCP 协议 (stdio) → MCP Server 子进程
        ↓
  pc-spec Server → WMI / nvidia-smi → 本机配置数据
```

| MCP Server | 工具 | 说明 |
|---|---|---|
| **pc-spec** | `get_system_overview` | OS、主机名、制造商、型号 |
| | `get_cpu_info` | CPU 名称、核心/线程数、主频 |
| | `get_gpu_info` | GPU 名称、显存（三级回退：WMI→nvidia-smi→PowerShell） |
| | `get_memory_info` | 内存容量、DDR 类型推断、插槽详情 |
| | `get_storage_info` | 磁盘型号、容量、SSD/HDD、分区 |
| | `get_motherboard_info` | 主板制造商/型号、BIOS 版本 |
| | `get_full_pc_config` | 全量配置汇总 |

GPU 显存获取：WMI 优先 → 32位溢出（负数/截断值 <4096MB）→ nvidia-smi 回退 → PowerShell 兜底。
虚拟显示驱动（OrayIddDriver/GameViewer/Todesk 等）自动过滤。

## 项目结构

```text
mcp_server/                        # MCP 工具 Server（独立进程）
  pc_spec_server.py                 # 本机配置查询 MCP Server（7 个工具）
  requirements.txt
backend/
  crawler/                          # 独立爬虫（手动运行，写入 MySQL）
  scripts/
    import_to_milvus.py             # MySQL → Milvus 向量导入
  src/pc_master/
    api.py                          # FastAPI HTTP/SSE 接口
    chat.py                         # 对话管理（5 类意图识别 + 多轮引导 + SSE）
    config.py                       # 全局运行参数（从 .env 读取）
    mcp_client.py                   # MCP Client Manager（动态发现 + 前缀路由 + 多行 JSON 解析）
    db.py                           # MySQL 只读接口
    graph.py                        # LangGraph 主图（含 Check→Build 条件路由）
    llm.py                          # LLM 客户端（chat_json / chat_text / chat_with_tools）
    state.py                        # BuildState TypedDict
    session_store.py                # 内存会话存储
    agents/
      base.py                       # Agent 基类（含 react_loop）
      build_agent.py                # ReAct 选配（Skill 感知 + MCP 动态工具路由）
      check_agent.py                # 兼容性校验 + Reflection
      intent_agent.py               # 需求解析
      output_agent.py               # 报告生成
      planner_agent.py              # 装机策略规划
      web_search_agent.py           # Tavily 市场搜索
    skills/                          # ** Skill 系统 **
      base.py                       # AgentSkill 基类（match / prompt_snippet / on_activate）
      registry.py                   # SkillRegistry（register / detect / 全局单例）
      pc_spec_build.py              # 本机配置装机 Skill（16 触发词，5 步流程）
      __init__.py                   # 自动发现 + 注册
    prompts/                        # System Prompt 集中管理
      build.py                      # BuildAgent prompt（Skill/MCP 动态注入）
    memory/
      session_memory.py             # 短期会话记忆
    rag/
      milvus_store.py               # Milvus 向量检索
      embeddings.py                 # OpenAI Embeddings
    tools/
      local_spec.py                 # 本机配置代理（调用 MCP Client）
      compatibility_rules.py        # 结构化兼容性规则表
      default_tools.py              # MySQL 查询 + 模糊价格匹配
  tests/
  db_init.sql
frontend/
  src/
    api/client.ts                   # SSE 流式客户端
    App.vue                         # 主布局 + 对话逻辑
    components/
      ChatMessage.vue               # 消息气泡
      BuildCard.vue                  # 配置单卡片
.claude/
  skills/
    pc-build-from-spec/SKILL.md     # Anthropic 格式 Skill 文件（Claude Code 用）
```

## 快速开始

### 1. 环境准备

```bash
# 后端依赖
cd backend
pip install -e ".[dev]"

# MCP 依赖
pip install -r ../mcp_server/requirements.txt

# 初始化数据库
mysql -u root -p < db_init.sql

# 前端依赖
cd frontend
npm install
```

### 2. 配置环境变量

```env
# ── 大模型（必填）──────────────────────────
OPENAI_API_KEY=你的 API Key
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini

# ── MySQL（必填）───────────────────────────
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=your_password
MYSQL_DATABASE=pc_master

# ── Tavily 网络搜索（可选）─────────────────
TAVILY_API_KEY=tvly-xxxxxxxxxxxxxxxxxxxx

# ── Milvus 向量库（可选）───────────────────
MILVUS_URI=http://localhost:19530

# ── Agent 运行参数（可选，已有默认值）───────
MAX_RETRIES=2
REACT_MAX_STEPS=8
RAG_TOP_K=5
DB_QUERY_LIMIT=20

# ── MCP Server 配置（可选，已有默认 pc-spec）──
# 新增 MCP Server 用 JSON 数组：
# MCP_SERVERS=[{"name":"my-server","command":"python","args":["-m","my_mcp"]}]
MCP_PYTHON_COMMAND=python
```

### 3. 初始化数据

```bash
cd backend
python -m crawler                           # 爬虫写入 MySQL
python -m scripts.import_to_milvus          # (可选) 向量导入
```

### 4. 启动服务

```bash
# 后端
cd backend && uvicorn pc_master.api:app --reload

# 前端
cd frontend && npm run dev
```

后端 `http://localhost:8000`，前端 `http://localhost:5173`。

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/health` | 健康检查，返回模型和 API Key 配置状态 |
| POST | `/api/chat/start` | 创建新对话会话，返回 `session_id` |
| POST | `/api/chat/{session_id}` | 发送消息，返回 SSE 流式响应 |

### SSE 事件格式

```
POST /api/chat/{id}  → SSE 流：
  data: {"type":"thinking", "agent":"intent",  "content":"正在理解您的意图..."}
  data: {"type":"thinking", "agent":"build",   "content":"正在选配硬件组件..."}
  data: {"type":"message",  "content":"你好！..."}
  data: {"type":"build",    "data":[...], "price_report":{}, "compatibility_report":{}}
  data: {"type":"done"}
```

## 对话阶段

| 阶段 | 触发 | 行为 |
|---|---|---|
| **chatting** | `general_chat` | LLM 直接回答，不走装机流程 |
| **pc_spec_query** | `pc_spec_query` | MCP 查询本机配置，格式化返回 |
| **gathering** | `build_request` | 逐步追问预算和用途 |
| **gathering (upgrade)** | `upgrade_request` | MCP 自动注入本机配置后调用 LangGraph |
| **generating** | 信息充分 | 调用 LangGraph 生成配置单 |
| **refining** | 配置单生成后 | 分析修改意见，重新生成 |

## Agent 执行流程

```
① IntentAgent — 解析预算/用途/品牌偏好（LLM，正则降级）

② PlannerAgent — 制定装机策略 + 预算分配 + 搜索关键词

③ WebSearchAgent — Tavily 搜索市场行情（未配置时静默跳过）

④ BuildAgent（ReAct 循环）
   → skill_registry.detect() 匹配激活 Skill
   → Skill.on_activate() 预查数据
   → Skill prompt + MCP 工具 + 内置工具 → react_loop
   → LLM 自主选择调用 rag_search / db_query / pc-spec__*
   → 硬约束：总价 ≤ budget

⑤ CheckAgent（两阶段）
   阶段 1：规则引擎（CPU socket / DDR / TDP / 卡长 / 预算）
   阶段 2：LLM Reflection → build_feedback
   → 路由回 BuildAgent 重选（最多 MAX_RETRIES 次）

⑥ OutputAgent — 生成 Markdown 装机推荐报告
```

## 兼容性规则

`tools/compatibility_rules.py` 提供确定性规则校验（最长匹配关键词引擎，不依赖 LLM）：

| 规则 | 示例 |
|---|---|
| CPU Socket ↔ 主板芯片组 | AM5 → B650/X670；LGA1700 → B760/Z790 |
| 平台 ↔ 内存类型 | AM5 仅 DDR5；AM4 仅 DDR4 |
| CPU TDP ↔ 散热器 | 125W CPU 需要 ≥150W 散热 |
| GPU 长度 ↔ 机箱 | RTX 4090 (336mm) 不适合 ITX |
| 预算总价 | 超预算视为 issue，触发重选 |
| 8 类完整性 | 缺一报错 |

## 测试

```bash
cd backend
pytest    # 17 tests，mock 绕过真实 DB/Milvus/LLM
```
