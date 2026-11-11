# 项目维护约定

@/Users/fanghaotian/.codex/RTK.md

本仓维护 ARC-Bench adapter、生成应用模板与仓内 mini-swe-agent。先读 [README](README.md)，再沿实际入口检查代码；bench 的 REQ 与 evaluator 不属于可修改范围。

- 每个变更维护当下单一、完整的架构。新协议替换旧协议，同时更新消费者、测试与说明，不保留旧入口、双实现或兼容分支。历史实验按原版本解读，不要求新运行时读取旧格式。
- 区分分析、方案和实施。proposed note 不表示功能已实现；不因方案文档存在就自动改引擎、提交或发起付费 run。
- 模型可见 prompt 是行为代码；修改时核对工具实现、示例、提交条件、轨迹和检查结果。目标是实现全部需求并完成有断言的自测。
- 修改仓内引擎时保留上游许可，更新来源中的修改状态。只有本项目实际使用或明确承诺的路径需要支持。
- 原始 run、凭据和本地 MCP 配置不入库。`results/` 是本地证据，不以 agent 自称 verified 代替断言或 evaluator 结果。
- 文档归属遵循 [docs/AGENTS.md](docs/AGENTS.md)。维护文字使用 [maintain-prose](.agents/skills/maintain-prose/SKILL.md)，当前说明使用 [maintain-docs](.agents/skills/maintain-docs/SKILL.md)，长期理由使用 [maintain-decision-notes](.agents/skills/maintain-decision-notes/SKILL.md)。
- 检查按实际变更选择；引擎、adapter 和打包行为必须运行相关测试。维护规则与 Notes 的检查入口见 [维护说明](docs/maintenance.md)。
