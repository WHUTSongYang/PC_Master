# 智能电脑助手 — Agentic System

基于 FastAPI、Vue 3 + TypeScript、LangGraph、MySQL 和 Milvus 构建的全栈智能电脑助手。
支持多轮对话、意图识别（闲聊 / 装机 / 升级）、ReAct 工具调用、兼容性 Reflection 自修复循环、Tavily 网络搜索、MCP 工具协议和 SSE 流式推送。

## 系统架构

### 对话流程

```
用户消息 → 意图识别（LLM / 正则降级）
            ↓
  ┌─ general_chat  ─→ LLM 直接回答，不走装机流程
  │
  ├─ upgrade_request ─→ gathering + 自动注入本机配置（通过 MCP）
  │                       ↓ 信息充分？
  │                     否 → 追问缺失信息
  │                     是 → _run_build_graph（LangGraph）
  │                       ↓
  │                   refining 阶段（允许修改配置）
  │
  ├─ build_request  ─→ gathering（收集预算/用途）
  │                     ↓ 信息充分？
  │                   否 → 追问缺失信息
  │                   是 → _run_build_graph（LangGraph）
  │                     ↓
  │                 refining 阶段（允许修改配置）
  │
  └─ build_refine  ─→ refining（分析修改意图 → 重新生成配置）
```

### LangGraph 装机流程

```
user_input
    ↓
IntentAgent → PlannerAgent → WebSearchAgent
                                   ↓
                            BuildAgent ←──────┐
                (ReAct: rag_search + db_query + local_pc_spec) │
                                   ↓          │
                            CheckAgent         │
              (规则引擎+预算校验+LLM Reflection) │
                    ↓           ↓              │
              兼容通过     不通过 & retry<2    │
                    ↓           ↑              │
              OutputAgent ──── build_feedback ─┘
                    ↓
              装机方案报告
```

### 各 Agent 职责

| Agent | 模式 | 职责 |
|---|---|---|
| IntentAgent | LLM + 正则降级 | 解析预算、用途、品牌偏好 |
| PlannerAgent | LLM | 制定装机策略、生成搜索关键词、分配预算比例 |
| WebSearchAgent | Tavily API | 搜索市场行情和新品信息 |
| BuildAgent | **ReAct** | 调用 `rag_search` / `db_query` / `local_pc_spec` 工具循环查询，选出最优配置（含预算硬约束） |
| CheckAgent | **Reflection** | 结构化规则+预算校验先行检查，LLM 生成 `build_feedback` 修复指令 |
| OutputAgent | LLM | 生成 Markdown 装机推荐报告（含兼容性注意事项） |

### 关键特性

- **意图识别 + 闲聊支持**：用户可以问任何问题，只有明确装机请求才触发 LangGraph 流程，闲聊由 LLM 直接回答
- **升级场景支持**：用户要求升级电脑时，自动通过 MCP 查询本机配置，注入到需求描述确保兼容性
- **MCP 工具协议**：BuildAgent 通过 MCP Client 调用外部工具 Server，便于接入更多 MCP Server
- **多轮需求收集**：gathering 阶段逐步追问预算和用途，信息充分后才生成配置，避免盲目推荐
- **ReAct 工具调用**：BuildAgent 通过 OpenAI Function Calling 主动调用 `rag_search`（Milvus）和 `db_query`（MySQL），含"总价不得超过预算"硬约束
- **Reflection 自修复**：CheckAgent 发现兼容性问题或超预算后生成具体修复指令，通过条件路由将 `build_feedback` 传回 BuildAgent 重选，最多重试 MAX_RETRIES 次
- **确定性兼容校验**：CPU socket ↔ 主板芯片组、DDR4/DDR5 平台匹配、散热 TDP、显卡卡长、预算总价校验，不依赖 LLM 判断
- **全链路降级**：LLM/Milvus/Tavily/MCP 任意不可用时自动降级，系统始终可运行
- **SSE 流式推送**：对话全程通过 Server-Sent Events 实时推送思考状态、消息和配置单数据
- **参数可配置**：所有运行参数（重试次数、ReAct 步数、温度、超时等）均可通过 `.env` 调整，无需改代码

## MCP 工具架构

后端 Agent 通过 MCP 协议（stdio）调用外部工具 Server，统一管理、便于扩展：

```
BuildAgent / chat.py
        ↓
  mcp_client.py (MCP Client Manager)
        ↓
  MCP 协议 (stdio) → MCP Server 子进程
        ↓
  pc-spec Server → WMI 查询 → 本机配置数据
```

| MCP Server | 工具 | 说明 |
|---|---|---|
| **pc-spec** | `get_system_overview` | OS、主机名、制造商、型号 |
| | `get_cpu_info` | CPU 名称、核心/线程数、主频 |
| | `get_gpu_info` | GPU 名称、显存（三级回退）、驱动版本 |
| | `get_memory_info` | 内存容量、DDR 类型推断、插槽详情 |
| | `get_storage_info` | 磁盘型号、容量、SSD/HDD、分区 |
| | `get_motherboard_info` | 主板制造商/型号、BIOS 版本 |
| | `get_full_pc_config` | 全量配置汇总 |

新增 MCP Server 只需在 `.env` 配置 `MCP_SERVERS` JSON，不改业务代码。

## 项目结构

```text
mcp_server/                        # MCP 工具 Server（独立进程）
  __init__.py
  pc_spec_server.py                 # 本机配置查询 MCP Server（7 个工具）
  requirements.txt                  # MCP 专用依赖
backend/
  crawler/                          # 独立爬虫（手动运行，写入 MySQL）
    zol.py                          # 中关村在线抓取
    db.py                           # MySQL 写入
    __main__.py                     # python -m crawler
  scripts/
    import_to_milvus.py             # MySQL → Milvus 向量导入
  src/pc_master/
    main.py                         # 命令行入口（含 UTF-8 修复 + 日志配置）
    api.py                          # FastAPI HTTP/SSE 接口
    chat.py                         # 对话管理（意图识别 + 多轮引导 + SSE 事件）
    config.py                       # 全局运行参数（从 .env 读取）
    mcp_client.py                   # MCP Client Manager（统一调用外部 MCP Server）
    db.py                           # MySQL 只读接口
    graph.py                        # LangGraph 主图（含条件路由）
    llm.py                          # LLM 客户端（chat_json / chat_text / chat_with_tools）
    state.py                        # BuildState TypedDict
    session_store.py                # 内存会话存储
    agents/
      intent_agent.py               # 需求解析
      planner_agent.py              # 装机策略规划
      web_search_agent.py           # Tavily 市场搜索
      build_agent.py                # ReAct 选配（含 MCP 工具调用）
      check_agent.py                # 兼容性校验+预算校验 + Reflection
      output_agent.py               # 报告生成
      base.py                       # Agent 基类（含 react_loop）
    prompts/                        # 集中管理所有 System Prompt
    memory/
      session_memory.py             # 短期会话记忆
    rag/
      milvus_store.py               # Milvus 向量检索
      embeddings.py                 # OpenAI Embeddings
    tools/
      local_spec.py                 # 本机配置代理（调用 MCP Client）
      compatibility_rules.py        # 结构化兼容性规则表
      default_tools.py              # MySQL 查询工具 + 模糊价格匹配
      web_search.py                 # Tavily 搜索封装
      registry.py                   # 工具注册表
  tests/
  db_init.sql
frontend/
  src/
    api/client.ts                   # SSE 流式客户端
    App.vue                         # 主布局 + 对话逻辑
    components/
      ChatMessage.vue               # 消息气泡（含复制/重生成按钮）
      BuildCard.vue                  # 配置单卡片
    styles.css                      # Tailwind CSS + 自定义主题
  index.html
.vscode/
  mcp.json                          # VS Code MCP 配置（Claude Code 扩展）
```

## 快速开始

### 1. 环境准备

```bash
# 安装后端依赖
cd backend
pip install -e ".[dev]"

# 安装 MCP 依赖
pip install -r ../mcp_server/requirements.txt

# 初始化数据库（执行一次）
mysql -u root -p < db_init.sql

# 安装前端依赖
cd frontend
npm install
```

### 2. 配置环境变量

复制 `.env` 并填写：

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
MILVUS_TOKEN=

# ── Embedding（可选，代理不支持 Embedding 时单独指定）──
EMBEDDING_BASE_URL=https://api.openai.com/v1
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_API_KEY=                    # 不填则复用 OPENAI_API_KEY

# ── Agent 运行参数（可选，已有默认值）───────
MAX_RETRIES=2                         # Check→Build 最大重试次数
REACT_MAX_STEPS=8                     # BuildAgent ReAct 循环最大步数
RAG_TOP_K=5                           # Milvus RAG 每类别返回候选数
DB_QUERY_LIMIT=20                     # MySQL 查询返回上限
LLM_TEMPERATURE_JSON=0.2              # JSON 输出温度
LLM_TEMPERATURE_TEXT=0.3              # 文本输出温度
MILVUS_CONNECT_TIMEOUT=5              # Milvus 连接超时（秒）
MYSQL_CONNECT_TIMEOUT=5               # MySQL 连接超时（秒）

# ── MCP Server 配置（可选，已有默认值）──────
# 默认已内置 pc-spec（本机配置查询）
# 新增 MCP Server 时用 JSON 数组格式：
# MCP_SERVERS=[{"name":"pc-spec","command":"python","args":["-m","mcp_server.pc_spec_server"]}]
MCP_PYTHON_COMMAND=python

# ── 爬虫配置（仅 python -m crawler 使用）───
ZOL_URL_CPU=https://detail.zol.com.cn/cpu/
ZOL_URL_VGA=https://detail.zol.com.cn/vga/
ZOL_URL_MOTHERBOARD=https://detail.zol.com.cn/motherboard/
ZOL_URL_MEMORY=https://detail.zol.com.cn/memory/
ZOL_URL_HARD_DRIVES=https://detail.zol.com.cn/hard_drives/
ZOL_URL_POWER=https://detail.zol.com.cn/power/
ZOL_URL_CASE=https://detail.zol.com.cn/case/
ZOL_URL_COOLER=https://detail.zol.com.cn/cooling_product/
ZOL_CRAWL_PAGES=3
ZOL_CANDIDATES_PER_CATEGORY=30
```

### 3. 初始化数据

```bash
cd backend

# 运行爬虫，写入 MySQL（按需刷新）
python -m crawler

# （可选）导入 Milvus 向量库，提升 BuildAgent 搜索速度
python -m scripts.import_to_milvus
```

### 4. 启动服务

```bash
# 后端
cd backend
uvicorn pc_master.api:app --reload

# 前端（另开终端）
cd frontend
npm run dev
```

后端默认 `http://localhost:8000`，前端默认 `http://localhost:5173`。

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/health` | 健康检查，返回模型和 API Key 配置状态 |
| GET | `/api/options` | 表单选项（用途、品牌、偏好） |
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

### 请求示例

```bash
# 创建会话
curl -X POST http://localhost:8000/api/chat/start

# 发送消息（SSE 流式响应）
curl -X POST http://localhost:8000/api/chat/{session_id} \
  -H "Content-Type: application/json" \
  -d '{"message": "6000预算打游戏"}'
```

## 对话阶段详解

系统根据意图识别将对话分为五个阶段：

| 阶段 | 触发条件 | 行为 |
|---|---|---|
| **chatting** | `general_chat` 意图 | LLM 直接回答，不走装机流程 |
| **gathering** | `build_request` 意图 | 逐步追问预算和用途，信息充分后调用 LangGraph |
| **gathering (upgrade)** | `upgrade_request` 意图 | 自动通过 MCP 查询本机配置，注入到需求描述后调用 LangGraph |
| **generating** | gathering 中 `sufficient=true` | 调用 LangGraph 生成完整配置单 |
| **refining** | 配置单生成完成 / `build_refine` 意图 | 分析修改意见，重新生成配置；闲聊则直接回答 |

意图识别优先使用 LLM，LLM 不可用时降级为正则关键词匹配。

## Agent 执行流程详解

```
① IntentAgent
   用户输入 → 解析预算/用途/品牌偏好（LLM，正则降级）

② PlannerAgent
   parsed_intent → 装机策略 + 预算分配比例 + Tavily 搜索关键词

③ WebSearchAgent
   search_keywords → Tavily 搜索 → web_search_results
   （TAVILY_API_KEY 未配置时静默跳过）

④ BuildAgent（ReAct 循环，最多 REACT_MAX_STEPS 步）
   Think → 调用 rag_search / db_query / local_pc_spec → Observe → ...
   → 从候选中选出 8 类组件
   → 若有 build_feedback（上一轮修复指令），优先满足约束
   → 硬约束：总价不得超过预算
   → 升级场景：可调用 local_pc_spec（通过 MCP）获取本机配置参考兼容性

⑤ CheckAgent（两阶段）
   阶段 1：结构化规则引擎（CPU socket / 内存类型 / TDP / 卡长 / 预算校验）
   阶段 2：LLM 综合评估
   → 若有问题：LLM Reflection 生成 build_feedback
   → 图路由回 BuildAgent（最多重试 MAX_RETRIES 次）

⑥ OutputAgent
   最终配置 → Markdown 装机推荐报告（含配置清单、总价、适用场景、兼容性注意事项）
```

## 兼容性规则覆盖范围

`tools/compatibility_rules.py` 提供确定性规则校验，不依赖 LLM：

| 规则 | 示例 |
|---|---|
| CPU Socket ↔ 主板芯片组 | AM5 → B650/X670；LGA1700 → B760/Z790 |
| 平台 ↔ 内存类型 | AM5 仅支持 DDR5；AM4 仅支持 DDR4 |
| CPU TDP ↔ 散热器额定 TDP | 125W CPU 需要 ≥150W 散热 |
| 显卡卡长 ↔ 机箱支持 | RTX 4090 (336mm) 不适合 ITX 机箱 |
| 预算总价校验 | 总价超出用户预算视为 issue，触发 BuildAgent 重选 |
| 组件完整性 | 8 类必备组件缺一报错 |

## 向量数据库（Milvus RAG）

| | MySQL 全量查询 | Milvus RAG |
|---|---|---|
| 候选数量 | ~240 条（8类 × DB_QUERY_LIMIT） | ~40 条（8类 × RAG_TOP_K） |
| LLM 输入 | 大，响应慢 | 小，响应快 |
| 相关度 | 随机排序 | 语义相关度排序 |
| 可用性 | 必须 | 可选（自动降级） |

Milvus 不可用时，BuildAgent 自动回退 MySQL 全量查询，功能完整。

## 可配置参数

所有运行参数集中在 `config.py`，通过 `.env` 读取，修改 `.env` 即可调整，无需改代码：

| 参数 | 默认值 | 说明 |
|---|---|---|
| `MAX_RETRIES` | 2 | Check→Build 最大重试次数 |
| `REACT_MAX_STEPS` | 8 | BuildAgent ReAct 循环最大步数 |
| `RAG_TOP_K` | 5 | Milvus RAG 每类别返回候选数 |
| `DB_QUERY_LIMIT` | 20 | MySQL 查询返回上限 |
| `LLM_TEMPERATURE_JSON` | 0.2 | JSON 输出温度 |
| `LLM_TEMPERATURE_TEXT` | 0.3 | 文本输出温度 |
| `MILVUS_CONNECT_TIMEOUT` | 5 | Milvus 连接超时（秒） |
| `MYSQL_CONNECT_TIMEOUT` | 5 | MySQL 连接超时（秒） |

## 运行测试

```bash
cd backend
pytest
```

所有测试通过 mock 绕过真实数据库连接，无需启动 MySQL/Milvus 即可运行。

## 数据库表结构

```sql
CREATE TABLE hardware_products (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    category   VARCHAR(50)   NOT NULL,   -- CPU / GPU / Motherboard / ...
    name       VARCHAR(500)  NOT NULL,
    price      DECIMAL(10,2) NOT NULL,
    source_url VARCHAR(1000) DEFAULT '',
    fetched_at DATETIME      NOT NULL
);
```

数据由爬虫写入，Agent 运行时**只读**，不发起任何网络请求。