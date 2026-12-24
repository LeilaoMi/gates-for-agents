# time-gate

时间门（the owner 2026-12-24 定）：扫代码/测试里写死的过期日期，防时间炸弹。

扫门禁脚本与测试里的日期字面量：20xx-xx-xx 早于今天且不在注释/文档
「历史/旧错/标本」语境，列为候选。带 # time-gate:allow 的行豁免。
用法：time-gate.py [文件...]   # 无参数扫 ~/workspace/bin/*gate*.py

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
