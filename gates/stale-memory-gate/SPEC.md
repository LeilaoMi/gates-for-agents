# stale-memory-gate

记忆过旧扫描门（the owner 2026-12-24 定）：注册表已关闭事项不得在记忆里仍写成待定。

扫 MEMORY.md、live-state、memory/topics/*.md：行内同时命中已关闭事项关键词
与待定词（待定/未定/未确认/未拍板/搁置/等.*定），且不带关闭词，列为过旧候选。
关键词从待拍板注册表「已关闭」节每行冒号前提取，外加手工别名表。
用法：stale-memory-gate.py

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
