# 自主实验执行约定

## 当前优先任务：c78ab2a 全任务方差复测

后续每次回调遵循 docs/analysis/2026-12-01-测试分类因果证据与成本计分.md。五个第二轮正式样本及逐命令轨迹已分析，见 docs/analysis/2026-12-01-第二轮复测分类与成本对照.md；机器分类与正式/诊断边界已落盘。12306 仅在诊断副本改一处侧栏文案大小写：历史92→102、10改善0退步，38个入口阻断全部继续、27个再停于下一标题；不是正式成绩，不把38个症状当独立根因。携程四轮152项中94项切换、31项始终过、27项始终未过。Bookstack、PrestaShop首轮、Stack Overflow历史重放不复现正式计数，不可逐项代指官方失败。

阶段进度：24次新尝试已有17个终态，含14个正式样本、2个容量启动失败、1个生成超时。Keep第三次992a76225ba4正式31/33，PrestaShop第三次d229a637e8d1正式5/86，完整轨迹见docs/analysis/2026-12-01-Keep与商店第三次复测.md。Keep两个有效样本均31/33，平台成本调整S从121.8769到120.3716；PrestaShop三次61/26/5，通过数样本标准差28.2902、S均值45.2458。新尝试实扣已匹配10.594378 CNY，另7次失败请求费用未知。

Keep诊断查明自测刷新后额外点击Trash，掩盖应用view初始化固定notes。历史4worker与1worker均31/33，排除仅由并行清空Trash造成；只在诊断副本恢复当前view后33/33，两项刷新失败通过、0退步。原始归档和冻结代码未改，此干预不是正式成绩。证据variance-keep-refresh-intervention.json。PrestaShop第三次历史36而正式5，官方tests为空，禁止用历史包替正式失败逐项命名；历史45项共同首错涉及全局导航作用域，未做因果干预。所有逐项分类继续与正式成绩分开。

上游择优快照仍为上一份383/715、11.63367408 CNY、S=69.3181429623；没有重新读取运行中任务或把新样本复算值冒充官方返回。携程仍只有四个有效样本94/107/63/49，第五次容量失败；Keep第二次容量失败、Sheet首次生成超时，禁止静默替换。冻结源码及ZIP保持不变，旧变体探索继续挂起。

当前本批运行：github-r2 e9b478368fcf、sheet-r2 5574c93fa557、12306-r3 7834de15f65b、bookstack-r3 015d17d65125、stackoverflow-r3 0b732fd45504、github-r3 86a74a996ebf。剩余pending：sheet-r3。完成回调先用variance_batch.py fill补槽，复用submission；单个共享watcher保留完成事件与独立1200秒兜底，不额外轮询运行中日志/轨迹。

用户要求持续完成整批队列，并将实验提交与报告推送到 GitHub。原始 agent 源码 SHA 保持冻结，后续分析和队列记录在 experiment/completion-hooks 上提交；阶段报告及最终完整统计继续推送 origin。演进图与有效性总结见 docs/analysis/2026-12-01-mini6以来的实验演进与有效性.md，分支导航见 docs/2026-12-01-实验分支与提交索引.md。每次完成回调必须继续补槽，直到全部授权样本有终态并完成汇总；不得因为本轮回复结束就将任务标记完成。

2026-12-01 最新用户要求：冻结 c78ab2a，携程新增三次（与既有两次合为五次），其他七个正式任务各三次，共 24 次新付费运行。全局最多六个同时运行，两个既有探索运行也占槽位。实时队列及唯一 submission ID 在 variance-policy.json；旧探索保留历史授权，但 submissions_suspended_for_variance=true，期间禁止补充新代码变体。

每次完成回调先读 variance-policy.json。归档并分析已经完成的对应 run；旧探索完成则更新 exploration-policy.json，但不再新建探索版本。随后用 `/Users/fanghaotian/Downloads/arcbench-mcp/.venv/bin/python experiments/control/variance_batch.py fill` 补充复测空位（环境 `PYTHONPATH=/Users/fanghaotian/Downloads/arcbench-mcp`）。补槽只读托管 watcher 的本地终态，禁止额外轮询远端日志或轨迹。上传一次冻结 ZIP，后续复用 submission；持久写意图出现异常必须核对已有 ID，禁止重新上传或重复创建。新 run 继续注册同一个托管进程，完成事件立即回调，独立二十分钟检查兜底。

所有 24 项完成后统计正式成绩、生成与全流程耗时、实际匹配扣费的均值、样本方差、标准差及范围。技术失败单列，不能静默替换。携程旧两次已验证源码和公开需求一致；Stack Overflow清单67但正式执行66，需求指纹一致；按归档实际分母及指纹分组，不混入不同源码历史样本。GitHub、Sheet公开预检404，但运行归档有需求，已固定首轮SHA；保留预检来源。计划见 docs/analysis/2026-12-01-c78ab2a全任务方差复测.md。下文旧的两并发及“先分析再补新变体”约定以本节为准。

最新授权（2026-12-01，覆盖下文旧串行限制）：已完成历史 12 条，新增最多 20 个付费实验，总条目上限 32；最多同时 2 个未分析条目。每个结束后先完整分析再补空位，另一运行不额外查询。当前候选仍 c78ab2a（正式 94、107），历史最终选择保留作参照。所有提交使用 submit_experiment.py 的共享锁、持久意图和容量检查。共享单进程 watch_service 承担两个运行的即时完成事件及各自独立二十分钟兜底；回调只处理完成的 run，不能将仍在运行的另一 run 标记 analyzed。授权和进行中条目以 exploration-policy.json 为准。新阶段 phase=parallel-20-20261201。

最终状态（2026-12-01）：新增十轮及此前两轮全部完成并分析，12/12 付费条目已用完，禁止额外上传。最终选择 experiment/winner-ctrip → c78ab2a，固定标签 arcbench-ctrip-selected-20261201；同源码正式两次 94/152 与 107/152，耗时 1164.04 与 3332.08 秒，不能宣称稳定 107。最佳单次应用归档 results/ee2b5d0/runs/1acf1de0c2de/artifact。机器记录 selected-version.json，最终报告 docs/analysis/2026-12-01-十轮串行实验最终选择.md。下文为按时间追加的历史记录，旧的“当前/下一轮”状态已被本段和策略 status=completed 覆盖。


最新用户授权（2026-12-01）：在已完成两轮之外再做 10 个版本，串行、逐步消融，目标选择证据最好的版本。总上限为 12 个付费运行条目，实时进度以 exploration-policy.json 为准。每轮必须完成、归档、分析后才提交下一轮；保留事件完成 hook 和独立二十分钟检查。当前两轮为 c91283c 的 82/152 与 b87d3df 的 78/152。当前候选暂选 c91283c；历史携程最高仍为 4dcaa54 的 89/152。都不是本轮十版本探索的最终结论。

用户授权独立分支探索、修改后付费验证并最终选择最佳版本，最新要求完成事件立即触发 hook，并以 20 分钟状态检查兜底，确保结束后最长 20 分钟内进入分析与改进。exploration-policy.json 记录硬性实验次数上限和已创建运行，任何付费写入之前先读取、之后立即写入返回的 submission/run ID。写请求不自动重试。

## 新并行阶段当前运行

2026-12-01 新授权已提交4/20，四项均已分析，继续暂停新增代码变体。旧探索槽位全部转用于冻结c78ab2a的复测。实时复测队列以variance-policy.json为准：

| 序号 | 源提交与分支 | run / submission | 状态 |
| --- | --- | --- | --- |
| 1 | e0e367d / experiment/parallel-01-pass-source | 4440d5a0f00b / 16a362a944b2 | 已分析 62/152，1775.21s，实际 0.780042 CNY；未替换最佳 |
| 2 | cfde7a0 / experiment/parallel-02-isolated-review | 46d62f09bff5 / 1315a0665d5d | 已分析 61/152，2137.87s，实际 1.066477 CNY；审查正文为空 |
| 3 | 9c96c7e / experiment/parallel-03-unrun-frontier | 54895b9c1cfe / 60f15e8dbf28 | 已分析 78/152，2291.97s，实际 1.082627 CNY；首次提交前已自测 152 过，新增 frontier 提示未触发 |
| 4 | 75b4d46 / experiment/parallel-04-review-output | 3d762b23628a / 8016d177bd8c | 已分析64/152，3132.63s，实际1.155845 CNY；正文完整返回，四项重跑通过，无审查后代码修改 |

两项都基于 c78ab2a，均已注册同一个 local.arcbench.watch-service，启动时 PID 85583，无新增每 run Python 进程。A 全回归 75 项；B 全回归 76 项，后增真实本地 HTTP 测试后 focused 五项通过；控制与 hook 22 项通过。完成回调只分析对应归档，保留另一运行 started；详细计划 docs/analysis/2026-12-01-二十轮并行探索计划.md。不能重复上传这两个版本，也不能在两槽未释放时提交第三个。补槽前更新已完成条目的真实成绩、机制采用、耗时和费用，再提交新的独立干净版本。

## 历史状态（被顶部新授权覆盖）

原始主分支为 experiment/mini6-bash，最新可比上传版本 ec96224，运行 24aa4a4791ba，提交 5c374af7f102。当前基础设施分支为 experiment/completion-hooks，不改变 agent 生成行为。上传版本的源指纹为 e2d1e34612c893773ca3e0fba85ed93aa6925e331f12a60b4b5f994efeef0abb，远端已验证匹配。需求与上一运行逐字相同。

已准备 experiment/stop-repeated-timeouts，worktree 为 /Users/fanghaotian/Downloads/mini_swe_arcbench_experiments/stop-repeated-timeouts，提交 c91283c。71 项回归通过。它通过运行器启用首个 TimeoutError 记录后重新抛出，让测试组返回 agent 修复；后续未执行场景保留 not_run，普通断言失败仍允许后续场景继续。假设是减少共享坏入口重复等待，为业务修复留下时间；风险是超时不一定共享，并可能减少独立场景的探索，应对照轨迹验证。

当前运行已观察到首个登录改成 link 后，测试 helper 仍找 button，整组耗时 257.4 秒；后续批量更新 UI 后，旧 menuitem 断言又耗时 126.2 秒。这些是正式生成轨迹中的现象，不代表最终分数。必须读取完成归档再判断。

另一个候选方向是独立语义审查：从公开需求先确定前置身份、动作、否定后的状态、刷新持久性和继承时钟，再检查生成应用与自测是否忠实。不要直接堆 prompt 或强制 ID 100%；不要用扫描到断言字符串数量当语义证据。如实现模型审查，限定次数、时间和费用，将调用纳入审计并先做可检出故意损坏的本地实验。根据第一轮结果决定是否需要该分支，未验证前不承诺收益。

当前新增实验已完成第一轮 c91283c / dd1367dc85a0，正式 82/152，2089.40 秒，计量站 61/61 唯一匹配扣费 0.833057 CNY。分析见 docs/analysis/2026-12-01-超时中断付费对照与回调修复.md。第二轮为 experiment/stop-assertion-waits 的 b87d3df，已提交 run 2ff5028ff592、submission ba591b4ab0d3，补齐断言等待错误类型及外层吞异常的中断漏洞；74 项回归和真实浏览器机制实验通过。前两轮已完成，新增十轮按最新授权继续。详情见 docs/analysis/2026-12-01-断言超时付费对照与串行消融计划.md。watch_run 已过滤 steps_updated 进度事件，避免每个 agent step 都读取状态。

## 完成后继续

1. 读取回调目录的 run.json、artifact/.arc_adapter/trajectory.json、calls.jsonl、run_summary.json、acceptance.json、artifact/.agent/checks.jsonl 和测试代码。遍历全部工具动作和实际结果，复核缺口、错误诊断、修改断言/实现、最终提交及剩余预算。不要只依赖模型对自己工作的文字总结。
2. 与 results/0dd1d59/runs/28111e205188 比较正式分数、生成时间、请求次数、API 错误、总/缓存 token、真实业务断言、重复等待、提交反馈、是否进入 FINALIZE。预算收尾保护与质量分开判断。单样本随机性限制因果结论。
3. 原始 baseline 正式 60/152；此前正常基线 0bc1c7855707 为 77/152；历史更早 4dcaa54 的 a7d6b0695873 为 89/152。113/152 是诊断副本本地成绩，永远不列为候选正式成绩。若需要本地重放，固定历史测试 e59696b，只在分析目录运行。
4. 计量站使用项目 .env 中 OPENAI_API_KEY，禁止打印或入库。参考 results/0dd1d59/match_meter.py，按 input/output/cached token 三元组和时间窗口逐条唯一匹配；无法匹配则明确未知，不把平台费用除二估算。
5. 按策略剩余次数选择一个干净分支，运行相关检查并提交、打包验证，使用 arcbench_mcp 的 ArcBenchClient 提交，凭证在内存读取。先记录意图，返回后立即持久化 ID，避免重复付费。
6. 用 install_watcher.py 注册 launchd 管理的 watch_run.py，监听完成事件并以独立的 20 分钟计时兜底，--on-complete 指向 resume_exploration.py，传同一 root_thread。启动时先检查一次，完成事件立即检查，每 20 分钟独立兜底检查；事件不得重置保底计时，完成后 collect_run.py 下载一次，再通过当前 Codex app server 的 turn/start 唤醒同一任务；禁止另起 codex exec resume，后者会与应用的 active writer 冲突。不额外查看运行中的日志或轨迹。暂停期间保留 PID、事件游标、终态、launchd 服务与回调回执；失败回调必须在保底检查中恢复，不得把 failed 当已处理。
7. 完成用户授权的新增十轮串行实验后选择最佳正式分数版本；分数相近再比较耗时、实际费用、独立验证和运行稳定性。保存每个分支，建立清楚的 winner 引用，说明是否跨任务验证、单样本局限和未解决的上游需求/测试契约。没有改善就选旧版本并明确实验未成功，不制造赢家。

## 运行环境

2026-12-01 已实测修复完成回调：旧路径在 dd1367dc85a0 完成后因 active writer 冲突失败，现经当前 app server 收到同一会话的真实 userMessage，wakeup.json 为 accepted，completion.json 为 completed。去重只认 userMessage 的前缀，不能把工具输出中的 marker 当回执。15 项回归通过；launchd 故障重启实测两次启动后成功退出。launchd 的工作目录和标准日志放在用户主目录，避免 Downloads 导致 EX_CONFIG；每次运行的 watcher-service.json 记录服务标签及实际日志位置。成功完成后服务正常退出，不持续访问上游。

MCP 本地包位于 /Users/fanghaotian/Downloads/arcbench-mcp，通过其 .venv/bin/python 和 PYTHONPATH 使用 api.ArcBenchClient、meter.query_meter，不打印 Cookie/key。站点账号已确认 xxjellyfish。源项目 .env 供模型推理凭证。node@22 位于 /opt/homebrew/opt/node@22/bin。Python 3.15 不适合当前测试依赖；完整测试使用 uv run --python /opt/homebrew/bin/python3.14 加测试所需依赖，旧记录可查工作区历史。docs/analysis 内已有具体轨迹分析。结果目录 results 已忽略，文档和程序需要正常提交。

## 新增十轮的续跑指引

新增第 1/10 轮已上传：experiment/ablation-01-timeout-latch，干净提交 6041bf6，run d2acc75a7406，submission d59cfb5d1d57。仅在 c91283c 的 helper 加进程内 TimeoutError 记忆，prompt、runner 和 matcher 检测均不变；72 项回归通过，托管完成 hook 已启动。策略总条目已用 3/12，新增十轮已用 1/10。完成后先核验机制、成绩和费用。下一候选是从 c91283c 出发仅增加 matcherResult.timeout 识别而不加记忆，保持 prompt 不变；根据已完成证据判断是否继续该消融。此后按计划逐轮决定质量审查方案，不自动累积退步修改。不要重复上传当前 run。十轮结束之前 winner 分支仅为暂定参照，最终须比较历史 89 分版本，不能以新版本身份宣称更优。

第 1/10 轮 6041bf6 / d2acc75a7406 已完成分析：46/152，1371.19 秒，实际 0.782965 CNY，65/65 唯一计量匹配。曾执行 25 个登记场景，最新报告只剩 10 passed；不是只曾执行十项。生成包装器已向外传播异常，不能将退步归因于 latch。详情 docs/analysis/2026-12-01-消融01超时记忆付费对照.md。第 2/10 轮准备从 c91283c 仅增加 matcher 超时识别，fc1c3c8，72 项回归通过，保持 prompt 不变。下一步根据这轮完成证据结束等待机制因素拆分，优先验证原始需求与公共导航语义的独立检查；禁止将官方测试具体选择器写进提交。

第 2/10 轮现已上传：experiment/ablation-02-matcher-only，fc1c3c8，run 120c78b037b7，submission 284087faf448；总条目已用 4/12，新增十轮已用 2/10。只增加 matcherResult.timeout 识别，不加 latch，不改 prompt 与 runner。72 项回归及真实浏览器有/无外层捕获对照均完成；托管 hook 已启动。不要重复上传。完成后分析费用、正式质量、实际超时类型及包装器，考虑结束这两项等待机制拆分，下一版优先从当前最佳父版本验证独立的公共需求/导航语义审查，先有能检出损坏的局部实验再付费；不得使用官方选择器作为通用 agent 输入。不要因局部机制生效而自动推广正式质量退步的分支。

第 2/10 轮 fc1c3c8 / 120c78b037b7 已分析：正式 84/152，1312.90 秒，实扣 0.950493 CNY，77/77 唯一匹配；固定历史测试本地重放也为 84，比 c91283c 有 8 项改善、6 项退步。暂定当前循环最佳改为 fc1c3c8，历史最高仍为 89。详见 docs/analysis/2026-12-01-消融02断言等待与入口契约实验.md。下一轮 c78ab2a 在该父版本上只增加公开需求入口契约 helper 与采用说明，72 项回归和真实 Chromium 十例对照通过。helper 不等于独立自然语言验收，必须核对实际采用和期待漂移。

第 3/10 轮已上传：experiment/ablation-03-entry-contracts，c78ab2a，run e077c276ce78，submission 1075b5e4cd7c。总条目已用 5/12，新增十轮已用 3/10。launchd 服务 local.arcbench.watch.e077c276ce78 正在运行；完成事件立即回调，独立二十分钟保底检查。运行期间不额外查询状态、日志或轨迹。完成后先分析真实契约文件、checkControls 是否调用、source 引用与实现/期待的修改顺序，比较共享入口失败、正式得分和费用；未采用或无改善也必须如实记录，再决定第 4/10 轮。不得重复上传。

第 3/10 轮 c78ab2a / e077c276ce78 已分析：正式与固定重放均 94/152，1164.04 秒，实扣 0.875339 CNY，65/65 唯一匹配。暂定当前循环最高改为 c78ab2a，已超过历史 89；仍不是最终/跨任务结论。契约在 UI 后才补且 helper 从未调用；所有业务数据在 localStorage，健康接口和 demo 表测试不能证明后端业务持久化，具体存储边界仍以公开需求为准。第 4/10 轮从该父版加一次有界首次提交审查，在 WORK 且至少 180 秒剩余时对照源需求检查实际实现和测试，再重提；不是自测数量门槛，FINALIZE 跳过。不输入官方选择器。详情 docs/analysis/2026-12-01-消融03入口契约与提交审查.md。

第 4/10 轮已上传：experiment/ablation-04-submit-review，e1a5773，run ac821943808d，submission 0d909b8308c8。总条目已用 6/12，新增十轮已用 4/10。托管服务 local.arcbench.watch.ac821943808d 已启动，完成事件立即回调并保留独立 20 分钟检查；运行期间不额外访问状态、日志或轨迹。完成后核对 .arc_adapter/source-review-request.json、首次提交是否收到反馈、后续命令是否实际查原文/调用 helper、source-review.md 是否有代码证据，以及重提次数、正式质量和费用。不要重复上传；分析后再决定第 5/10 轮。

第 4/10 轮 e1a5773 / ac821943808d 已分析：正式和固定重放均 48/152，1386.46 秒，实扣 1.131582 CNY，89/89 唯一匹配。审查真正触发一次，并促使 helper 执行；仅执行登记 34 场景，质量下降，不能累积此改动。80 个历史测试失败先停在 Log in，而公开需求明确组合文案；禁止把官方名称注入通用 agent。当前暂定最佳仍 c78ab2a / 94。第 5/10 轮从 c78ab2a 只补通用导航角色说明：目的地 anchor 在浮层内保持 link，不因视觉菜单而一律改 menuitem；具体控件的显式源角色优先。真实浏览器移除 role 覆盖后 link 恢复、href 导航保留，72 回归通过。详情 docs/analysis/2026-12-01-消融04提交审查与导航角色.md。

第 5/10 轮已上传：experiment/ablation-05-native-links，608994a，run 26db8cd65528，submission 278578c83e0e。总条目已用 7/12，新增十轮已用 5/10。托管服务 local.arcbench.watch.26db8cd65528 已运行，完成事件即时回调且有独立二十分钟兜底。运行期间不另查状态、日志或轨迹。完成后检查目的地 anchor 实际角色、具体显式角色保留情况、契约采用和正式结果；按归档比较再决定第 6/10 轮，不重复上传。当前候选最佳仍 c78ab2a 正式 94/152。

第 5/10 轮 608994a / 26db8cd65528 已分析：正式及固定重放 86/152，1396.50 秒，实扣 0.958476 CNY，76/76 唯一匹配。账户目的地仍 button role=menuitem，说明未实际落实，helper 仍未调用；自测 152 过不能证明语义。保留 c78ab2a / 94 为最佳。第 6/10 轮从该父版只加适配器预生成公开源声明索引，含来源/祖先/原文/参数化标记，提示实现前查阅，不猜页面、不生成独立验收、不改原 YAML。当前源提取 416 项/95 来源，原文逐项核对通过，75 回归通过。详情 docs/analysis/2026-12-01-消融05导航说明与源声明索引.md。

第 6/10 轮已上传：experiment/ablation-06-source-inventory，cff0cfd，run 5b93b15410bf，submission ee070a02ceac。总条目已用 8/12，新增十轮已用 6/10。托管服务 local.arcbench.watch.5b93b15410bf 正在运行；完成事件回调与独立二十分钟检查已登记。运行期间不另查状态、日志或轨迹。完成后检查 public-controls.json 是否与源匹配、agent 是否及何时读取，契约期待是否保真、真实公共旅程和正式分数、费用；再决定第 7/10 轮，不重复上传。最佳仍为 c78ab2a 正式 94。

第 6/10 轮 cff0cfd / 5b93b15410bf 已分析：正式与固定重放 85/152，1460.42 秒，实扣 1.214406 CNY，82/82 唯一匹配。索引确实在实现前读取且收尾用过，账户目的地仍 menuitem，helper 没调用；不能将索引存在/读取当遵守证据。最佳仍 c78ab2a/94。第 7/10 轮从最佳父版只加失败时原文反馈：执行层给新登记 failed/blocked 场景附源场景与父需求原文，每命令至多一例、同 check_id 一次，不改状态/返回码、不额外模型调用。152 场景全部可提取，无 8k 截断；真实 shell 验证失败注入与正常提交，回归通过。详情 docs/analysis/2026-12-01-消融06源索引与失败原文反馈.md。

第 7/10 轮已上传：experiment/ablation-07-failure-source，edae9ec，run d8d9fe19e474，submission 1d5d17d9afef。总条目已用 9/12，新增十轮已用 7/10。托管服务 local.arcbench.watch.d8d9fe19e474 已启动；完成事件回调及独立二十分钟兜底已登记。运行期间不额外访问状态/日志/轨迹。完成后在 trajectory 工具结果搜索 Public source for self-check，核对触发次数、注入源是否原文、后续实现/期待变化和正式结果/费用，再决定第 8/10 轮，不重复上传。最佳仍 c78ab2a 正式 94。

第 7/10 轮 edae9ec / d8d9fe19e474 已分析：正式与固定重放 82/152，1530.02 秒，实扣 1.093893 CNY，80/80 唯一匹配。原文反馈实际为零：started 账本快照提前消费 check ID，最终失败被去重。旧/新逻辑按真实完整账本重放为 0/12 次注入，不重发；不能据此判断反馈策略有效性。下一轮从 edae9ec 仅跳过 started 记录，71e93eb，78 全回归及真实运行器→环境→观察模板集成测试通过。详情 docs/analysis/2026-12-01-消融07失败反馈投递漏洞.md。当前最佳仍 c78ab2a/94；第 8/10 轮完成后核对实际工具消息是否含原文、是否裁剪、实现/期待修复顺序，再比较正式质量和费用。

第 8/10 轮已上传：experiment/ablation-08-final-failure，71e93eb，run b30586bbbfb4，submission 3665cc534a9c。总条目已用 10/12，新增十轮已用 8/10。托管服务 local.arcbench.watch.b30586bbbfb4 已核验 running，scheduled-check.json 已登记独立二十分钟检查；完成事件回调启动同一 root_thread。运行期间不额外查询状态/日志/轨迹。完成后同时查 raw_output 与呈现文本中的 Public source for self-check，核对真实触发、裁剪、原文保真以及实现/期待修复，再比较正式分数和费用；不能只看最终自测数量。不要重复上传。剩余新增授权版本两轮，需串行分析后决定；最佳仍 c78ab2a 正式 94。

第 8/10 轮 71e93eb / b30586bbbfb4 已分析：正式及固定重放 90/152，1259 秒，实扣 1.020617 CNY，68/68 唯一匹配。7 次原文反馈全部真实呈现且原文完整；合理异步修复与删重复机场数据/修改自测并存，不能当独立验收。对照最佳 28 改善/32 退步，账户入口 46 项失败仍在。最佳继续 c78ab2a/94。第 9/10 轮从 c78ab2a 仅去除重复手工场景状态表，保留源需求验收与 runner 自动记录，1cddc0c，72 回归通过。详情 docs/analysis/2026-12-01-消融08原文反馈与重复记账.md。完成后检查行为是否实际变化，最后一轮据证据决定，不累积退步因素。

第 9/10 轮已上传：experiment/ablation-09-lean-tracking，1cddc0c，run 74eacf9f545d，submission 36ef37e7f55c。总条目已用 11/12，新增十轮已用 9/10。托管服务 local.arcbench.watch.74eacf9f545d 已启动，完成事件立即回调同一线程，并保留独立二十分钟检查；运行期间不额外查询状态/日志/轨迹。完成后分析精简后的实际工作流、共享入口和原文期待、自测与正式差距及唯一费用匹配，再决定最后一版，不重复上传。当前最高正式分数仍 c78ab2a/94；最后一版完成后给出最终 winner 引用和限制。

第 9/10 轮 1cddc0c / 74eacf9f545d 已分析：正式 37/152，1676.82 秒，自测 149 过，组合登录文案与历史测试冲突、menuitem 覆盖导航语义仍在；未生成单独状态表，不能将退步归因于精简。79 次请求含一次 502/131.19 秒/无 usage；78 次成功调用唯一匹配 1.020965 CNY，失败调用费用不能独立核实。第 10/10 轮改作最佳 c78ab2a 的同代码复现，ee2b5d0，只加实验计划文档、运行代码和 prompt/配置/模板均不变，72 回归通过。详情 docs/analysis/2026-12-01-消融09精简记账与最终复现.md。最终必须结合复现结果报告变动，不能只选高分声称稳定；十轮结束后不额外付费。

第 9/10 轮固定历史诊断已完成：37/152，17 改善/74 退步；90 个失败首先停在历史精确 Log in/Register，与公开组合登录入口冲突。不能将这些视作九十个独立业务缺陷，更不能将分数下降归因于精简记账。已补充分析文档。

第 10/10 轮同代码复现已上传：experiment/ablation-10-best-replication，ee2b5d0，run 1acf1de0c2de，submission 40198f6b2162。总条目已用 12/12、新增十轮 10/10，禁止额外付费提交。托管服务 local.arcbench.watch.1acf1de0c2de 已核验 running，完成事件即时回调同一线程，scheduled-check.json 有独立二十分钟检查。运行期间不额外查询状态/日志/轨迹。完成后按流程遍历轨迹、匹配费用、与 c78ab2a 原运行 e077c276ce78 比较，分别列两次同代码成绩，汇总所有正式成绩，完成最终 winner 分支与选择报告；不要把诊断副本当正式成绩、不要只挑最高单次成绩声称稳定。候选生成代码与 c78ab2a 相同，仅新增计划文档与提交出处，不是新机制。当前最高单次正式结果仍 94/152；最终状态需等待这轮证据后确定。


第 10/10 轮 ee2b5d0 / 1acf1de0c2de 已分析：正式与固定重放 107/152，3332.08 秒，FINALIZE 正常收尾。88/89 次请求匹配实扣 1.008003 CNY，一次失败无 usage。与 c78ab2a 的 172 个打包源文件逐字相同、源指纹相同；26 改善/13 退步，不能称代码修改收益。最终 winner 指向 c78ab2a，旧历史版本另存 winner-ctrip-historical-89；机器选择与完整总结已落盘。全部条目 analyzed、策略 completed，停止付费提交，无待运行实验。后续即使收到重复完成回调，也应按终态幂等处理，不创建新运行。

2026-12-01 后续维护：用户要求简化 hook，现 install_watcher 注册到单个 local.arcbench.watch-service，watch_service.py 管理本地持久 run 登记与活动线程，归档/唤醒在进程内执行。已迁移十二条完成记录并清理对应旧 per-run launchd 配置；保留完成事件和独立二十分钟兜底。20 回归通过，真实服务已 running，未创建新付费运行、未测试发送会话消息。新任务使用原 install 接口即可；不再为每个 run 部署新进程。说明见 docs/analysis/2026-12-01-Hook共享服务与演进回顾.md。既有 completed 策略和付费上限保持有效。

新阶段 1/20 已分析：4440d5a0f00b 正式 62/152，自测 47/152，六次原文反馈全部送达，但未形成完整复核；历史重放同分，80 项停于已知组合登录入口契约冲突，不归因为抽查造成退步。报告 docs/analysis/2026-12-01-并行01原文抽查结果与未测场景实验.md。下一项从 c78ab2a 单独测试一次性首次提交未执行场景原文反馈；另一项 46d62f09bff5 保留 started，不额外查询。

新阶段 3/20 已提交：experiment/parallel-03-unrun-frontier / 9c96c7e，run 54895b9c1cfe，submission 60f15e8dbf28；75 项回归通过，注册共享 local.arcbench.watch-service。当前两个 started 是 46d62f09bff5、54895b9c1cfe，新增授权共用 3/20。下次完成先分析对应 run，禁止重复上传及访问另一运行。额外待核查：三项原文反馈合计可能超过 observation_template 的 10000 字符，模型实际只见首尾各 5000；完整 message 保存在 .arc_adapter/unrun-frontier.json。先分析真实选样及 rendered 结果，不能把记录存在当全文送达；后续若复现实验应单独修复有界反馈/明确文件指引，不修改运行中快照。

新阶段 2/20 已分析：cfde7a0 / 46d62f09bff5 正式61/152，实际93次唯一计量1.066477 CNY，22自测通过、130未执行。审查第93请求HTTP成功但2200输出token全部推理，length且空正文；机制未送回意见，不能判断审查质量。完整历史重放61，80登录入口契约冲突、6结果heading等待、5谓词失败。三次本地有界付费诊断证实8192/low仍空，none/8192及none/原2200可返回正文。下一版仅审查请求reasoning_effort none（主agent仍low，cap仍2200），加完整响应留档，78全回归和最终6focused通过。报告 docs/analysis/2026-12-01-并行02空审查根因与请求消融.md；未执行场景版54895b9c1cfe继续started，不额外查询。

新阶段4/20已上传：75b4d46 / experiment/parallel-04-review-output，run3d762b23628a，submission8016d177bd8c。共享服务local.arcbench.watch-service PID85583仍运行，新增注册已确认；当前两项started为54895b9c1cfe和3d762b23628a。新增授权余16/20，历史+新合计16/32条。下一完成先分析对应归档，保留另一运行；第4项重点看审查是否有正文及模型实际reasoning_tokens=0、完整意见是否经observation_template送达、主agent是否复核和拒绝无原文依据的建议。不要重复上传或查询运行中的日志/轨迹。

并行04 / 75b4d46已分析：3d762b23628a正式64/152，生成3132.63秒，85/85唯一匹配实扣1.155845 CNY。审查请求81单独none、2059正文token、0推理，8285字符意见完整送达243；app与测试摘录被截断，四个已存在场景被误判缺失。主agent拒绝推测，在248重跑四项通过，没有审查后代码修改。21个有终态检查245.437秒，另一个未终结检查被外层300秒超时中断。报告docs/analysis/2026-12-01-并行04审查输出与截断证据.md。保留c78候选，冻结复测优先；Sheet 5e2112f84b2f已补槽并登记共享watcher，不重复创建。
