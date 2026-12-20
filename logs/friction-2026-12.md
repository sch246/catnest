# 2026-12 · 运行摩擦与负经验回流

- `2026-12-10` **[false-alarm]** 猫闸客观遥测分母（183 次 `deny`）显示 97% 的拦截消耗在正常作业（`sub_send_message_to_parent` 89 次、`sub_hard_tokens` 60 次、主控查文件/命令 30 次，外加 6 次 `denial_streak_breaker` 熔断），实际命中越界/测试负债仅 1 次；触发 `[R3]` 死亡条件。经用户拍板将默认猫闸降级为 `soft` 模式（保留自动注卡与软水位提醒，`worker` 上调至 `200k/250k`），仅保留零误伤安全底线（`tentacle` 零派生与只写 `_state/dig/`、子代理禁直改 `canon/`/`open/`）硬拦警告并支持显式 `force` 绕过记入审计日志。 | atom: `R3` | ctx: 2026-12-10 客观遥测复盘与用户授权物化
