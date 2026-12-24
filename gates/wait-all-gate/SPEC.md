# wait-all-gate

等齐门（the owner 2026-12-24 定）：多 agent 审查名册全集登记，结论没齐不许汇总裁决。

状态文件 ~/workspace/gates/wait-all/<task>.json：{roster, received, waivers}
用法：
  wait-all-gate.py init <task> 名1,名2,...     # 登记全集
  wait-all-gate.py add <task> <名>             # 记一份结论到齐
  wait-all-gate.py waive <task> <名> <理由>    # 超时豁免留痕
  wait-all-gate.py report <task>               # 没齐退出 1 并列缺谁

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
