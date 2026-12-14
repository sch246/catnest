# 03 · 共享猫窝与代码可塑分层

### [R1] 猫是共享窝里的上下文组装配方，不是割据实体
- **性质**：`[事实]`
- **断言**：所有猫共享同一个窝（`canon/` + `open/` + `logs/`），取消领地割据与私有 `notes/`；`boot.md` 只保存猫名到文件集合的路由配方与外部证据源白名单，跨域碰撞在 `open/` 解决后双向回写 `canon/`。
- **锚点**：`probes/probe_boot_purity.py`, `probes/probe_cli_contract.py`
- **死亡条件**：单项目活跃 `canon` 文件超过 15 份且单页路由表 `boot.md` 无法在 100 行内完成分诊。
- **别名**：猫窝, 猫猫小队, 组装配方, 跨域碰撞, 剥除notes, boot角色

### [R2] 代码二分：必扔的探针代码 vs 按置信度浇筑的河床代码
- **性质**：`[河岸]`
- **断言**：探针代码在隔离 worktree 或真机跑实测，产出负经验河岸与实拍图后必扔、严禁顺手合入主线；河床代码只在解法显然时小步串行浇筑——被负经验围死的不变量入深层，摇摆意图锁死在薄层（配置/BT/薄适配器/脚本）。
- **证据**：`logs/2026-11-20-genesis.md#L24-28`
- **死亡条件**：探针代码因重写成本过高而被持续直接合入主线。
- **别名**：探针代码, 河床代码, 置信度分层, 可塑层次, 隔离worktree

### [R3] 会话装配与角色契约：单一真源、自动注卡与软水位安全底线
- **性质**：`[裁决]`
- **断言**：项目已配置猫窝配方时，主会话先按入口执行 `assemble`，把项目共享状态和角色卡带入当前上下文。角色配额与行动契约只在单一真源 `roles.json` 定案（文档与技能文件不重复抄具体数字），同源驱动 `templates/roles.md` 与 `hooks/catnest_gate.py`。Antigravity 派单时由猫闸随角色戳记自动把对应角色卡注入子代理上下文（无 hook 宿主走 `assemble --role` 或派单正文带入）；默认 `soft` 模式下，水位与分工仅做 `PreInvocation` 软提醒不锁死工具，仅对受管派单和文件工具的角色边界（`tentacle` 零派生与只写 `_state/dig/`、子代理禁直改 `canon/`/`open/`）执行硬拦警告，并支持显式 `force` 参数绕过且写审计日志（需要旧硬门禁的项目可在项目级 `roles.json` 显式设 `defaults.enforcement_mode` 为 `strict`）。
- **来由**：`logs/2026-11-20-genesis.md#L13-16`, `logs/friction-2026-11.md#L10`, `logs/friction-2026-11.md#L12`, `logs/friction-2026-11.md#L15`, 2026-12-10 复盘：常规回传与收尾被频繁打断，决定把水位改为提醒，保留写域与派生检查（见 `tests/test_catnest_gate.py`）, Anthropic 的 [Agent Memory 分层实验](https://www.anthropic.com/research/components-of-agent-memory), `open/01-process-fold-bridge.md`
- **死亡条件**：入口装配、自动注卡或安全底线在实测中造成正常任务损耗持续高于其阻止的越界或契约失传事故时。
- **别名**：上下文噪音, 过程折叠, 副手, 窄触手, 三档分流, 水位提醒, 安全底线, 强行绕过, 角色卡注入, 单一真源
