# mini-SWE-agent → ARC-Bench adapter

本仓把 ARC-Bench 的原始 `requirements.yaml` 和参考图交给单 agent，在 React/Vite + Express + SQLite 模板上实现应用。执行引擎在仓内维护，提供串行 `read/write/edit/bash`、统一时间预算和临时测试服务管理；默认 reasoning effort 为 `low`。

仓库维护导航见[文档入口](docs/README.md)，历史实验见[history](docs/history.md)，版本识别见[versioning](docs/versioning.md)。当前改造尚无新 benchmark 成绩，离线检查不代表需求完成率或官方通过率。

## 安装与运行

需要 Python 3.11+、Node.js 22.12+、npm 和 POSIX Bash；本机验证为 macOS + Python 3.13，Windows 使用 WSL2。模型端点须支持 OpenAI-compatible tool calling 和图片输入。

```bash
unzip mini_swe_arcbench_adapter.zip -d mini_swe_arcbench_adapter
cd mini_swe_arcbench_adapter
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
# 在 .env 填 OPENAI_BASE_URL / OPENAI_API_KEY；已有 shell 环境变量优先。
python main.py <requirements目录> --output-dir <应用目录> --dry-run
python main.py <requirements目录> --output-dir <应用目录>
PORT=3000 bash <应用目录>/deploy.sh
```

`--dry-run` 只校验输入、准备模板和版本记录，不调用模型。正式入口只有 `main.py`；原上游其他 CLI、provider、环境和测试保留作参考，未适配当前协议，不作为本 adapter 的支持入口。

ARC Runner 接口是 `python main.py <requirements目录> --output-dir <应用目录>`，提交 ZIP 根含 `main.py`、`requirements.txt` 和仓内引擎。生成目录内的 `deploy.sh` 前台启动最终应用。agent 的自测服务使用其他端口和临时数据库，并在 run 结束时清理；不把自测进程留给 evaluator。历史 Runner 事件已观察到生成结束后另行执行 deploy.sh，具体平台新版本仍需实际运行核验。

## 执行链与工具

`main.py → arc_adapter.run_agent → DefaultAgent → LitellmModel / LocalEnvironment`。

adapter 负责 ARC 输入、模板、参数、版本和审计序列化。引擎负责请求、重试、预算、工具和结束判定。没有额外 Docker、MCP 模型工具、并发工具执行或通用异步会话；Playwright 等通过 Bash 调用。引擎只有一个可选 observer 接口，审计失败会记录警告，不触发操作重放。

引擎来源为 mini-swe-agent v2.4.6，固定提交 `a83fcae82d2a08f0ee0c688f9d137b3566c097f8`，MIT 许可保留于 `vendor/mini-swe-agent/LICENSE.md`。当前源码已修改，范围记录于 `UPSTREAM.json`。`engine_source.py` 强制选择仓内源码，缺失或已经加载另一份引擎时直接失败。引擎版本字符串仍表示上游版本；实际本地修改以 adapter commit 和源码指纹区分，事件另有 `engine_source_modified`。

| 工具 | 参数和行为 |
| --- | --- |
| read | `path`、一基 `offset=1`、`limit=200`（最多 2000 行）；UTF-8 返回带行号内容、总行数和整文件 `sha256`；PNG/JPEG/WebP/GIF 以图片内容返回，最大 5 MiB |
| write | `path`、`content`、`expected_sha256`；新文件自动建父目录，覆盖已有文件须原样复制 read 返回的当前哈希；返回路径、写入字节数和新哈希，不回显整份源码 |
| edit | `path`、`expected_sha256`、`replacements=[{old,new}]`；每段 old 唯一匹配且不重叠，整批验证后原子替换并返回 diff |
| bash | `command`、正数 `timeout=300`；每次在项目根目录新起非登录 Bash，启用 pipefail，无交互 stdin |

工具注册表同时绑定参数模型和 handler，模型 schema 与执行分发使用这一份定义。执行前校验参数；参数错误返回 failed observation，不执行操作。文件操作由 FileTools 负责，环境管理分发与命令边界。读后变化、无匹配、多匹配或重叠都拒绝修改；文件准备好后再次比较原文再 replace。这是串行工具下的乐观检查，不是对任意外部进程的文件锁或原子 compare-and-swap。成功编辑也不代表语法、构建或业务正确。

工具结果编码一次为 JSON 文本，图片独立作为 image_url 内容发送；不再经过 XML、Jinja 和标记正则转换。文本限量不截断图片，超过图片大小限制时先缩图再 read。Bash 输出中的图片标记不作为图片协议。OpenAI-compatible 传输由固定版本 LiteLLM 将工具图片移到紧随工具结果的 user 消息，并标明来自工具；审计消息与 HTTP wire 的这一差异由回环测试核对。

Bash 用明确 argv 启动，不再通过 adapter 包裹命令字符串。stdout/stderr 写普通文件；完成由直接子进程退出决定，后台后代持有输出不会造成 EOF 等待。返回有限输出快照和完整 `log_path`，超过默认 20KB 时保留头尾。正常结束也清理该命令建立的进程组；需要持续服务时必须使用下节 helper。

结果分别记录 `returncode`、`status`、耗时、`remaining_seconds`、输出边界和 `cleanup_confirmed`。未知退出码为 null；超时状态与负数信号退出码不能当作成功。清理结合信号与有界 ps 状态查询；cleanup_confirmed=true 表示未发现非僵尸组成员，不保证僵尸已由父进程回收。查询失败、空白或无法解析时不报告确认。TERM、有限宽限、KILL 与直接子进程回收均有界；进程组不是 OS 强隔离，主动 setsid 的逃逸后代不受此保证。pipefail 不能防止 `false; echo done` 被最后的成功命令掩盖。

## 临时测试服务

模板准备时从引擎唯一源码生成 `scripts/service.py` 和其依赖 `scripts/budget.py`，不另维护一份 helper。它通过 Bash 调用，不增加模型工具或通用 jobs。

在生成应用根目录构建后启动，例如：

```bash
PORT=3100 DATABASE_URL=/absolute/path/test-results/check.sqlite python3 scripts/service.py start app --url http://127.0.0.1:3100/api/health --timeout 30 -- npm run start
python3 scripts/service.py status app
python3 scripts/service.py stop app
```

命令必须前台运行；`--` 后是精确 argv，不按 shell 再解释。变量名取决于应用，例中 DATABASE_URL 是模板的 SQLite 路径；相对路径从 backend workspace 解析，宜使用绝对测试路径。

helper 拒绝已占用的 readiness 端口，断开 stdin、重定向日志，由独立 session 的常驻监督进程持有进程组。记录中的 PID 与启动身份属于监督进程，应用作为同组子进程启动；应用入口退出时，监督进程清理同组后代，避免入口消失后丢失组归属。启动进程不等于可用；仅本地 HTTP readiness 返回成功才报告 ready。启动退出、健康检查超时或登记失败会清理新服务；错误返回非零并指出日志。

stop 核对 run、PID 身份和进程组后才发信号。陈旧记录不发信号；`stop_requested` 表示已发停止请求但仍有非僵尸组成员或查询未确认。已确认 stopped 的记录在重复停止及最终清理时保留确认，不降为 stale。Linux 使用 `/proc` 启动标识，本机使用 ps 启动时间，均不能提供 PID 句柄级的无竞态保证。一个 run 不接管其他 run 的记录。DefaultAgent 在正常结束、异常或中断的 finally 中清理当前 run 登记的服务，保留日志和清理结果。

Bash 收尾还清理未完成启动、仍为 starting 的当前 run 服务，处理 helper 被超时终止而来不及清理的情况；已 ready 的服务保留到显式停止或 run 结束。该收尾的结果记录在命令 service_cleanup 字段。

## 时间预算与完成判定

模型名优先级：`--model` > `ARC_MODEL` > `MODEL` > `deepseek-flash`。

| 配置 | 默认与含义 |
| --- | --- |
| ARC_MAX_STEPS | 250；逻辑模型回合上限，亦可传 `--max-steps` |
| ARC_MAX_SECONDS | 3600；总运行秒数，亦可传 `--max-seconds` |
| ARC_REQUEST_TIMEOUT | 600；单次模型请求上限，按剩余预算裁剪 |
| ARC_CLEANUP_RESERVE_SECONDS | 2；保留清理余量，短 run 最多预留总预算的 10% |
| MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT | 100；尝试次数上限，重试和退避仍受同一个 deadline 限制 |
| ARC_REASONING_EFFORT | low；设空则不发送 effort 参数 |
| ARC_TRANSPORT_REASONING | passthrough；默认回放思考字段，确认端点不需要时可显式设 strip |
| ARC_LOG_IMAGES | 0；审计文本用哈希占位符剥离图片，设 1 保留 |

adapter 创建一个 monotonic Deadline，显式传入 agent、模型和环境；三者必须共享同一实例。helper 从 MINISWE_WORK_END 接收可用时间截止点，复用同一预算实现，不重复扣除清理余量。每次请求、重试退避、命令及服务 readiness 都重新读取剩余时间；LiteLLM 内层 num_retries 固定为 0。预算耗尽由 agent 记为 TimeExceeded。工具结果反馈预算，prompt 要求尽早执行高风险路径，避免收尾才首次回归。运行结束另有有限清理窗口；网络 SDK、文件系统和系统调度不提供硬实时取消保证。

普通、非空、正常 stop 的最终 assistant 回复结束 run，状态记为 Submitted；没有 shell 提交标记或 finish 工具。截断、空回复、非法参数和请求异常不能成为完成。Submitted 表示正常结束，不自动认证需求或测试。prompt 要求最终源码的 build、后端和全部需求场景检查均通过后再结束，仍须通过实际 run 验证模型遵守程度。

## Prompt 与自测

任务文本逐字保留原始 YAML 和全部参考资产。附加图片先缩到 ≤1280px，再选更小的 JPEG/PNG 编码；失败时回退原图，原始文件仍保留在 `.arc_requirements/`。

instance prompt 在 `arc_adapter.py`。工作流为需求覆盖表 → 分组实现和增量验证 → 按错误修复 → 最终源码完整回归。测试从指定身份、页面和数据出发，执行真实入口，并对每个 THEN、精确 role/name、拒绝分支、状态转换和持久化作断言。多账户、价格库存和异步状态规则只适用于 REQ 所要求的行为。不读取 evaluator，不把历史固定账号、fixture 或 locator 注入通用 prompt。

初始检查限定在项目与相关文件；工具不确定时使用 preflight 和实际导入验证，避免扫描宿主文件系统。已有源码先 read 再生成替换内容，独立读取可批量调用；哈希不猜测、不跨文件复用，不用 Bash 绕过文件工具修改源码或测试。异步 UI 先等待目标状态再检查计数；会话断言限定到被测会话，原生 HTML 的类型与标签契约不能因浏览器 role 映射差异直接丢弃。

脚本保存到项目 tests/，结果保存到 test-results/。构建和测试各用一次独立调用，例如：

```bash
python3 scripts/run_check.py --log test-results/build.log -- npm run build
python3 scripts/run_check.py --log test-results/backend.log -- npm run test:backend
python3 scripts/run_check.py --log test-results/browser.log -- node tests/check.cjs
```

runner 捕获日志并传递真实退出码；截图、打印 PASS、无断言的点击流程或构建成功都不能替代业务检查。不要在 runner 后附加 echo 或 `|| true`。应用修改后重跑受影响项并刷新最终回归。REQ、evaluator、deploy.sh 和 supplied tests 保持不变。

## 日志与格式切换

| 产物 | 内容 |
| --- | --- |
| stdout 单行 JSON | 导入与配置、每次 model_request_start/end/error、tool_start/end、脱敏错误链，实时 flush |
| .arc_adapter/build_info.json | commit、tag、源码指纹和运行参数；dry-run 也生成 |
| .arc_adapter/calls.jsonl | 每次 HTTP 尝试一行：耗时、finish_reason、usage 或异常链 |
| .arc_adapter/payloads.jsonl | 模型消息增量：保留 prefix_len 后追加 append；默认脱敏并剥离图片 |
| .arc_adapter/trajectory.json | 每次工具后原子落盘的消息、响应、工具结果、退出状态和服务清理结果 |
| .arc_adapter/run_summary.json | 逻辑调用、HTTP 尝试、token 汇总和状态；价格未知，actual_api_cost_usd 为 null |
| .agent/commands/、.agent/services/ | 完整原始命令日志、服务日志与身份记录；可能含应用数据，不能当作已脱敏的模型审计文本 |

`python scripts/reconstruct_payload.py <output>/.arc_adapter/payloads.jsonl <N>` 重建第 N 次记录的消息。记录是经脱敏/图片剥离的消息内容，不等于完整 HTTP wire body；模型配置和工具 schema 由相同版本代码补充。失败请求没有返回 usage 时，不能补造 token 或成本。思考内容按配置回放并保留审计，不当作用户测试证据。

HTTP 尝试编号和 model_http_attempts 由模型执行层计数；recorded_model_attempts 是 observer 在内存中收到的完成记录数。审计文件写入失败只产生警告，不复用上一条记录或重放请求；磁盘日志可能有缺口，已收到的 usage 仍参与汇总。

这是一次协议替换：新 trajectory_format 为 `mini-swe-agent-local-tools-2`；actions 是 `{name, arguments, tool_call_id}`，tool 消息 extra 直接保存结果字段（含 output/status）。分析新 run 时按该 schema 读取，不再读取 actions.command、raw_output、bash_* 事件或 shell 提交标记。历史归档按其所属 commit 解读，不改写旧轨迹，不提供旧协议兼容开关。

直接构造引擎组件时，必须显式传入共享 deadline，并把环境的 tools 注册表传给模型；不再接受 observation_template 或 agent 的 wall_time_limit_seconds/cleanup_reserve_seconds 配置。运行时限由 Deadline 管理，tool 消息 content 是 JSON 文本和可选图片组成的内容列表。

## 回归与打包

```bash
python -m pip install pytest
python -m pytest -q
python scripts/package_agent.py
```

根 tests/ 覆盖当前支持的 agent/model/environment 链路，包括回环 HTTP mock、文件操作、进程/服务生命周期和版本记录；不使用未适配协议的上游参考测试作为当前回归入口。

打包生成 `dist/mini_swe_arcbench_adapter.zip`，白名单包含引擎、源码、模板、README、scripts 和 tests，不含 .env、results、依赖目录或本地 MCP 配置。正式对照包应提交后打包，确认 `dirty=false` 和部署后的 `matches_build=true`。打包器不自动提交 ARC run。

模型能执行任意 Bash 与文件操作；这是本地执行环境，不是路径沙箱，请在隔离工作区运行。
