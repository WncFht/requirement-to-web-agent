# mini-SWE-agent → ARC-Bench adapter

基于仓内 [mini-swe-agent v2.4.6](vendor/mini-swe-agent/README.md)，使用唯一的 bash 工具实现 ARC-Bench 应用。adapter 读取原始 YAML 与参考图片、准备 React JSX/esbuild + Express + SQLite 项目，并保存版本、请求和轨迹；模型调用与工具协议沿用该版本，引擎源码随仓库和 ZIP 分发。

- ARC-Bench: https://github.com/code-philia/arc-bench；Runner 入口：`python main.py <requirements目录> --output-dir <应用目录>`。
- 当前实验控制与报告分支：`experiment/completion-hooks`；冻结候选：`experiment/winner-ctrip` → `c78ab2a`。历史 Bash 主线保留为 `experiment/mini6-bash`，原生 read/write/edit 实验另存。
- [实验总报告与改进方案](docs/analysis/2026-12-01-Agent实验总报告与改进方案.md)：统一的演进、方差／费用、轨迹根因、修复与验证设计；[历史归档](docs/analysis/archive/README.md)、[分支与提交索引](docs/2026-12-01-实验分支与提交索引.md)。
- 上游来源、许可证与修改范围：[UPSTREAM.json](vendor/mini-swe-agent/UPSTREAM.json)、[LICENSE.md](vendor/mini-swe-agent/LICENSE.md)。

## Markdown 预览

本机使用 Markdown Preview Enhanced，与其他仓库共享主题、外观切换和伪代码渲染。运行 `bash scripts/crossnote-links.sh` 接入 `~/src/agent-maintenance/assets/.crossnote`（可用 `CROSSNOTE_SRC` 覆盖），再将 `.vscode/settings.example.json` 复制为 `.vscode/settings.json`。已有本地设置时只合并示例中的预览选项。`.crossnote/` 和实际 settings.json 是机器本地配置，不进入 Git 或 agent 上传包；主题由 agent-maintenance 维护。

在 VS Code 中用命令 `Markdown Preview Enhanced: Open Preview to the Side` 打开。首次接入后关闭旧预览再打开；右下角可切换跟随系统、暖纸、深色等外观。`bash scripts/crossnote-links.sh --check` 校验共享链接，主题更新造成运行脚本硬链过期时重跑不带参数的命令修复。

## 执行与验证

`main.py → arc_adapter.py → 仓内 DefaultAgent/LitellmModel → LocalEnvironment → Bash`。入口显式选择 `vendor/mini-swe-agent/src`，避免环境里另一个已安装版本覆盖本仓修改；requirements 安装同一份本地源码。模型参数和总 step/time 配置沿用 bash 基线，默认 reasoning effort 为 `low`。

adapter 通过 `scripts/loop_budget.py` 在上游循环外增加预算控制。每次 query 前追加实时预算；预留总时间的 15%（最多 300 秒）用于收尾，剩余三次模型调用时也进入 FINALIZE。模型的每次 HTTP 尝试与 Bash 命令按当前阶段剩余时间限制超时，同一批工具调用超过工作阶段后，未执行的命令返回明确结果，下一轮重新规划。模型错误若没有足够时间等待上游最长 60 秒退避，会停止该轮重试。进入 FINALIZE 后要求短检查、保留缺口并发出提交命令；运行时不会代替模型提交或生成通过记录。HTTP 超时依赖 SDK 的超时行为，不提供独立进程级硬终止保证。

命令通过 `bash --noprofile --norc -o pipefail -c` 直接执行，每次从应用根目录开始，stdin 断开。stdout/stderr 写入应用目录 `.agent/commands/`，等待直接 shell 退出后返回有限输出，完整日志路径进入 observation。后台进程继承输出句柄不会使正常命令一直等待 EOF。超时或异常中断会终止该命令的进程组，并有界等待直接子进程；正常返回保留显式启动的后台服务，不提供服务归属登记或最终自动清理。后台服务必须独立 session、重定向日志、记录启动组并检查 HTTP readiness；主动脱离命令组的进程不在命令超时清理范围内。

`pipefail` 保留管道失败；`false; echo done` 仍返回最后命令的状态。构建、后端和浏览器检查各自用独立调用执行 `scripts/run_check.py`，检查脚本本身必须将断言失败转换为非零退出。

构建和后端命令使用 `python3 scripts/run_check.py --check build -- npm run build`、`--check backend -- npm run test:backend`。浏览器验收使用 `--case SCN-ID -- node tests/check.cjs`，分组时重复 `--case`；测试通过 `scripts/scenario.cjs` 的 `await scenario(id, assertions, setup)` 逐条记录开始和结果，可选的准备回调失败记为 `blocked`，断言失败记为 `failed`。缺失或非法事件会使检查失败，命令成功不能代替场景执行证据。`.agent/checks.jsonl` 保留命令和场景结果，`.agent/coverage.json` 按最新执行生成覆盖状态，重新运行会先撤销该场景旧的通过状态；尚未声明的需求场景仍须在需求映射里保留为 `not_run`。迁移旧测试时，将构建等命令的 `--case` 改为 `--check`，浏览器断言放入辅助函数，保留原始入口、操作和结果约束。

prompt 保留完整需求、真实入口、精确语义、拒绝分支、状态转换、账户隔离与持久化验证；增加固定项目目录、优先复用 Playwright、批量读写和带唯一匹配检查的局部修改指导。局部检查随实现推进，最终源码执行完整回归。测试错误须依据 REQ 修正，保留等价断言；完成标记仍为独立 bash 命令。源码引入和离线回归不代表已在真实 bench 验证提分或降本。

提交时，adapter 按原始需求场景 ID 核对 `.agent/checks.jsonl`：有未通过或未执行场景且剩余至少 10 秒时，最多返回一次补测反馈，列出通过数及最多五个待处理场景。下一次提交允许保留缺口，最终报告仍记录实际状态。FINALIZE 阶段仍记录验收结果，但不因补测反馈阻止提交。`.arc_adapter/acceptance.json` 与 `run_summary.json` 分别记录 `self_check_counts` 和 `independent_coverage`；后者统计可执行独立规则覆盖的场景及未支持场景，零规则不代表独立验收通过。自测记录不能证明断言正确或验证了最终源码。

历史诊断见 [docs/history.md](docs/history.md)。版本溯源见 [docs/versioning.md](docs/versioning.md)。

默认 Web 模板为单个 npm 项目，主要源码只有 `server.mjs`（数据库、初始化、API 和 HTTP 服务）、`app.jsx`（React 页面）及 `style.css`。前端用 esbuild 构建，后端直接运行 JavaScript，无 TypeScript、Vite 或 workspace。`deploy.sh` 安装依赖并构建一次后启动；`npm start` 直接启动已有构建。按任务需要添加模块、幂等种子和 `tests/*.test.mjs` 后端测试；`npm run test:backend` 使用 Node 自带测试运行器。原模板的 `frontend/src`、`backend/src`、SQL 复制及独立 `db:init` 入口已移除，新实验使用全新输出目录。重入时保留已有应用；新模板的独立验收直接启动根目录 `server.mjs`，与最终部署共用入口。模板选择的依据见 [简化分析](docs/analysis/archive/2026-11-30-Web模板简化分析.md)。

## 安装

```bash
unzip mini_swe_arcbench_adapter.zip -d mini_swe_arcbench_adapter
cd mini_swe_arcbench_adapter
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt
mini --help   # 安装的 CLI 使用仓内源码
```

Python 3.11+（3.13 实测），Node.js 22.12+，Windows 用 WSL2。端点须支持 tool calling + 图片输入（LiteLLM `openai/<model>` provider）。

## 运行

```bash
test -f .env || (umask 077 && cp .env.example .env)   # 首次配置后填 OPENAI_API_KEY
python main.py <requirements目录> --output-dir <应用目录> --dry-run   # 不花 API：校验输入、模板、多模态准备
python main.py <requirements目录> --output-dir <应用目录>             # 真实生成
PORT=3000 bash <应用目录>/deploy.sh                                    # 前台启动，期间保持运行
bash scripts/run_keep_baseline.sh <arc-bench克隆> <全新空输出目录>      # 生成→部署→官方 Playwright 测试 一键
```

本地运行读取 `.env` 中的 `OPENAI_BASE_URL` 和 `OPENAI_API_KEY`。Shell 中同名环境变量优先。默认使用 ARC-Bench 官方地址 `https://api.arc-bench.com/v1`，模型优先级为 `--model` > `ARC_MODEL` > `MODEL` > `deepseek-flash`。
环境变量：`ARC_REQUEST_TIMEOUT`（秒，默认 600）、`MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT`（默认 100——网关错误通常不计费且失败即损失全部进度，最坏情形 ~6.6 小时重试直到平台/网关恢复）、`ARC_MAX_STEPS`（默认 250，沿用上游 swebench 配置）、`ARC_MAX_SECONDS`（3600）、`ARC_REASONING_EFFORT`（默认 `low`，传给端点的思考力度，设空省略该参数）、`ARC_TRANSPORT_REASONING`（`passthrough` 默认，按上游原样回传思考内容——DeepSeek 契约与重编码网关需要；`strip` 为显式剥离，仅在确认端点不需要且窗口/计费敏感时使用）、`ARC_LOG_IMAGES`（默认剥离审计产物中的图片 base64，`=1` 保留原图用于图片相关调试）。

Prompt 架构：system、format error、`drop_params`/`parallel_tool_calls` 和默认 step_limit 250 沿用上游 `config/benchmarks/swebench.yaml`，命令输出在引擎中限量，benchmark observation 同时保留日志路径；shell 环境（`PAGER=cat` 等）沿用 `config/default.yaml`。instance prompt 保留工具交互与完成标记契约，任务工作流由本仓库维护；YAML 和参考图通过任务文本注入。参考图附加前自动缩至 ≤1280px 并按更小的 JPEG/PNG 重编码（实测 19 张 13.2MB → 1.0MB，规避网关 413 请求体上限；原图在 `.arc_requirements/` 不变）。

## 日志（记在哪、有什么）

| 产物 | 内容 |
|---|---|
| stdout 单行 JSON（实时 flush） | 阶段事件：导入、初始化、任务准备、每次请求 `model_request_start/end`（耗时、finish_reason、**usage**）、bash 元数据、脱敏异常链 |
| `<output>/.arc_adapter/calls.jsonl` | 每次 HTTP 尝试一行：耗时、finish_reason、完整 usage，或失败异常链 |
| `<output>/.arc_adapter/payloads.jsonl` | append-only 增量日志（`prefix_len` + `append`），按序折叠可重建每次尝试发出的**字节级** payload（`scripts/reconstruct_payload.py`）；图片以 sha256 占位符剥离，可由 `.arc_requirements/` 原图确定性还原 |
| `<output>/.arc_adapter/trajectory.json` | 上游完整消息历史：每个 prompt（含 base64 图片）、每个响应 dump（含 reasoning 思考原文）、每条 bash 命令与有限输出；每步落盘，run 结束后图片同样剥离 |
| `<output>/.arc_adapter/run_summary.json` | status、llm_calls（逻辑调用）、model_http_attempts、token 聚合（成功尝试）、错误链 |

失败请求没有 usage（服务端未返回），token 聚合只覆盖成功尝试；`actual_api_cost_usd` 恒为 `null`（端点定价未知）。

## 上传

1. 运行 `python scripts/package_agent.py` 生成 `dist/mini_swe_arcbench_adapter.zip`。
2. 登录队友的 ARC-Bench 账号，进入 [Practice Bench](https://arc-bench.com/competitions/arc-bench-web)，点击「新建提交」，选择 Python agent 并上传 ZIP。
3. Base URL 使用 `https://api.arc-bench.com/v1`，API Key 使用本项目 `.env` 中的 `OPENAI_API_KEY`。默认模型 `deepseek-flash` 已通过推理实测。提交表单提供的地址和密钥会通过 `OPENAI_BASE_URL` 和 `OPENAI_API_KEY` 注入运行容器。

浏览器与 ARC-Bench MCP 使用各自的站点会话。通过 MCP 提交前，先调用 `arc_api(resource="me")` 核对登录身份，并用 `competition_id="arc-bench-web"` 指定 Practice Bench。站点会话决定提交归属，模型 API Key 决定推理权限。

从仓库根目录通过 ARC-Bench CLI 提交时，可先在子 shell 中加载本项目的 `.env`，让 CLI 读取同一套模型配置。CLI 的站点会话由其自己的 `ARCBENCH_COOKIE` 配置提供。

## 测试（不花 API）

```bash
python -m pip install pytest
python -m pytest -q   # 本地回环 HTTP mock：CLI 成功/断连、calls.jsonl、payload 快照、脱敏
```

## 安全

仓内 bash 工具会在输出目录执行模型生成的任意 shell 命令；请在隔离的可信工作区运行。
