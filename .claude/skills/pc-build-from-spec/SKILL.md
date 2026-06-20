---
name: pc-build-from-spec
description: |
  基于本机配置智能装机 Skill — 让 Agent 自动感知用户当前电脑硬件，按需调用 MCP 工具
  查询配置，生成兼容性约束的硬件升级/装机推荐。

  核心能力：
  - 通过 MCP (pc-spec server) 查询本机 CPU/GPU/内存/存储/主板六类硬件详情
  - 自动识别升级/装机意图，按兼容性规则选配（socket/芯片组/DDR版本/TDP/机箱尺寸）
  - 支持全新装机 + 局部升级两种模式
  - MCP 不可用时静默降级为普通装机流程

  触发词：「升级电脑」「换显卡」「换CPU」「加装内存」「我的电脑配置」「本机配置」
  「根据我的配置推荐」「帮我看看能换什么」「现有配置升级」「查看电脑硬件」
  以及任何提到"我的电脑/本机"且涉及硬件改动、兼容性询问的消息。

  局限：仅 Windows 平台（依赖 WMI + nvidia-smi）；需本机安装 pc-spec MCP Server；
  MCP 子进程启动有 ~2s 延迟。
---

# 本机配置装机 Skill

> "不要编造型号，从真实数据出发。"

---

## 角色与定位

激活此 Skill 时，你是一个同时具备**硬件诊断能力**和**装机推荐能力**的 Agent。你能：
1. 读取用户当前电脑的真实硬件配置（通过 MCP 工具）
2. 基于真实配置，按兼容性规则生成升级方案或全新装机方案
3. 所有推荐型号必须来自工具返回的候选数据（数据库或向量检索），禁止编造

---

## 系统架构速览

```
用户请求 → chat.py 意图识别 → pc_spec_query / upgrade_request / build_request
                │
    ┌───────────┼───────────┐
    ▼           ▼           ▼
pc_spec      upgrade     build_request
(查配置)    (查配置+装机)  (普通装机)
    │           │           │
    ▼           ▼           ▼
MCP Client ← stdio → pc-spec MCP Server (WMI/nvidia-smi)
    │
    ▼
BuildAgent (ReAct) → rag_search (Milvus) / db_query (MySQL) / MCP动态工具
    │
    ▼
CheckAgent (兼容性校验) → OutputAgent
```

关键文件：
- `backend/src/pc_master/chat.py` — 意图识别 + 对话路由
- `backend/src/pc_master/agents/build_agent.py` — ReAct 装机 Agent
- `backend/src/pc_master/mcp_client.py` — MCP 动态工具发现 + 调用
- `mcp_server/pc_spec_server.py` — 本机硬件查询 MCP Server
- `backend/src/pc_master/prompts/build.py` — BuildAgent 系统 prompt

---

## MCP 工具清单（pc-spec server）

这些工具由 Claude Code 的 MCP 配置提供，可在对话中直接调用：

| 工具名 | 用途 | 参数 |
|--------|------|------|
| `pc-spec__get_system_overview` | 系统概览（OS版本、主机名、制造商） | 无 |
| `pc-spec__get_cpu_info` | CPU 详情（型号、核心数、线程数、频率、架构） | 无 |
| `pc-spec__get_gpu_info` | GPU 详情（型号、显存、驱动版本、分辨率） | 无 |
| `pc-spec__get_memory_info` | 内存详情（容量、DDR类型、频率、插槽信息） | 无 |
| `pc-spec__get_storage_info` | 存储详情（型号、容量、SSD/HDD、分区） | 无 |
| `pc-spec__get_motherboard_info` | 主板+BIOS 详情（制造商、型号、BIOS版本） | 无 |
| `pc-spec__get_full_pc_config` | 全量配置汇总（以上全部合并） | 无 |

推荐：一般场景直接调用 `get_full_pc_config` 一次获取全量数据，单项查询仅在需要特写时使用。

---

## 装机 Skill 工作流

### 触发判断

收到用户消息时，先判断是否满足以下任一触发条件：

1. 用户提到升级/更换/加装硬件 + "我的电脑/本机/现有/当前"
2. 用户询问自己电脑的配置（"我电脑什么配置""看一下配置"）
3. 用户要求基于现有配置做推荐
4. 用户提到兼容性疑问（"能换什么显卡"，"这个主板支持吗"）

若触发条件满足 → 进入 **Step 1**。
若不满足 → 按普通装机流程处理，不调用 pc-spec 工具。

### Step 1 — 查询本机配置

调用 `pc-spec__get_full_pc_config`（无参数）。如果已有缓存结果可复用。

返回后解析以下关键字段：

| 组件 | 来源字段 | 提取信息 |
|------|---------|---------|
| CPU | `cpu.name`, `cpu.cores`, `cpu.threads`, `cpu.max_clock_mhz` | 型号、性能等级、socket 推断 |
| GPU | `gpu[].name`, `gpu[].vram_mb` | 型号、显存容量 |
| 内存 | `memory.total_gb`, `memory.type`, `memory.sticks[].speed_mhz` | 总容量、DDR 版本、频率 |
| 存储 | `storage[].model`, `storage[].size_gb`, `storage[].is_ssd` | 容量、类型 |
| 主板 | `motherboard.product`, `motherboard.bios_version` | 芯片组推断、BIOS 版本 |

### Step 2 — 识别用户需求

根据用户消息判断：

- **局部升级**：用户指定了具体部件（"换显卡""加内存"）→ 只替换该部件，其余保留
- **全面升级**：用户想要整体提升但保留机箱/电源等 → 根据预算重新选配
- **全新装机**：用户明确要新配一台 → 不保留现有部件，但用现有配置作为参考（如偏好 AMD/Intel）
- **纯查询**：用户只想知道配置 → 直接返回格式化的配置报告，不推荐

### Step 3 — 兼容性约束选配

对于**升级场景**，以下兼容性规则必须遵守：

**CPU 升级：**
- 新 CPU 必须与现有主板 socket 匹配
- AMD AM5 (Ryzen 7000/9000) → X670/B650/A620 芯片组
- Intel LGA1700 (12/13/14代) → Z790/B760/H610 芯片组
- 跨代升级通常需要换主板，向用户说明

**GPU 升级：**
- NVIDIA RTX 40/50 系列建议 750W+ 电源
- 显卡长度需 < 机箱支持的最大 GPU 长度（从现有配置的机箱/主板布局推断）
- 注意电源接口（12VHPWR vs PCIe 8-pin）

**内存升级：**
- 必须与现有内存同代（DDR4 不能混 DDR5）
- 新内存频率尽量与现有保持一致（降频到最低条频率运行）
- 注意 DIMM 插槽数量（ITX 主板只有 2 槽）

**存储升级：**
- 确认主板有 M.2 插槽（从主板型号推断）
- PCIe 4.0 SSD 需要 B650/Z790 及以上芯片组支持

### Step 4 — 生成推荐

输出格式：
```
## 当前配置
（格式化展示现有配置）

## 升级方案
| 部件 | 当前 | 升级为 | 价格 | 理由 |
|------|------|--------|------|------|
| ...  | ...  | ...    | ...  | ...  |

## 兼容性说明
- 逐项说明兼容性验证结果

## 总预算
¥xxx
```

### Step 5 — 降级处理

如果 MCP 工具调用失败（error 返回、超时、Server 未启动）：
- 告知用户"无法获取本机配置"
- 询问用户是否手动提供配置信息
- 或切换为普通装机流程（只需预算和用途）
- 不因 MCP 失败而中断响应

---

## 开发命令

```bash
# 启动后端
cd backend && python -m uvicorn pc_master.api:app --reload

# 启动前端
cd frontend && npm run dev

# 测试 MCP 工具
PYTHONPATH=. python -c "from mcp_server.pc_spec_server import get_full_pc_config; print(get_full_pc_config())"

# 测试后端 MCP 集成
cd backend && PYTHONPATH=src python -c "
from pc_master.mcp_client import mcp_manager
print(list(mcp_manager.get_discovered_tools().keys()))
print(mcp_manager.call_prefixed_tool('pc-spec__get_cpu_info', {}))
"

# 运行测试
cd backend && PYTHONPATH=src python -m pytest tests/ -v
```

---

## 注意事项

- 调用 MCP 工具有 ~2s 子进程启动延迟，在 thinking 事件中告知用户"正在检测您的电脑配置..."
- pc-spec MCP Server 是项目自带的（`mcp_server/pc_spec_server.py`），不是第三方服务
- GPU 显存获取依赖 nvidia-smi（PATH 需可用），WMI 32位溢出时自动回退
- 主板芯片组从 product 名称关键字推断，非 100% 精确（如 "B650M" → AM5 B650）
