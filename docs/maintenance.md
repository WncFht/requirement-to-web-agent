# 维护规则与决策记录

本仓采用 WncFht/agent-maintenance 的三个维护技能、完整共享参考和模板、Agent Notes 规则及 `scripts/notes_guard.py`。来源提交为 `527af880f6feb0e352cae42b2c7601dc443b2b70`，采用清单见[来源记录](../.agents/maintenance-source.json)，MIT 许可见[许可副本](../scripts/maintenance-LICENSE)。[^maintenance]

采用范围是文档和决策维护。未安装全局技能、Git hooks、CI、formatter/lint 工具链或可选 MPE 资源，也没有引入第二套产品测试调度器。引用按本项目目录适配；维护规则不进入 agent 的模型 prompt。技能使用仓内副本，没有运行时网络依赖。

## 写作与状态

当前行为由根 README 和代码拥有；长期理由放在 `.agents/notes/{状态}/{分类}/YYYY-MM-DD-主题.md`。方案使用 `Status: proposed`，实施验收后改写并移到 implemented。新建前搜索同一机制，更新已有记录。详见 [Notes 规范](../.agents/references/decision-notes.md)。

本项目不保留旧运行接口的兼容分支。需要外部消费者改动时说明一次性切换步骤，不建设兼容运行时。原始 run 保留历史格式，已有分析结果不随新架构改写。

## 检查

从仓库根运行：

```sh
python3 scripts/notes_guard.py --root .
python3 -m pytest -q tests/test_maintenance.py
```

检查器来自上游，只使用 Python 标准库；它检查路径、日期、状态和封存哈希，不能判断设计或业务正确。`tests/test_maintenance.py` 验证合法记录通过、非法记录和空扫描失败。

封存时阅读[归档规则](../.agents/notes/archived/AGENTS.md)，审阅内容后执行 `--seal`，并使用可信目标提交作 `--base`。当前哈希不能替代可信历史比较；本仓未配置自动远端门控。

产品回归仍使用根 README 的测试入口。第三方源码、冻结历史和本地 results 不参与文字整理。打包白名单会包含根 README、scripts 和 tests，因此新的 Notes 检查脚本、许可与测试会随现有规则进入 ZIP；`.agents/` 和 docs 不在白名单，不扩大打包范围。

### 参考文献

[^maintenance]: WncFht. agent-maintenance README 与采用指南. 2026. [固定来源提交](https://github.com/WncFht/agent-maintenance/tree/527af880f6feb0e352cae42b2c7601dc443b2b70)。
