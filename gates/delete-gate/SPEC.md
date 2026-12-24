# delete-gate

删除门（the owner 2026-12-24 定）：删文件前必须有备份或回收站证明，无证明拦截。

证明二选一：① ~/workspace/gates/delete-backups/ 下有同名备份文件；
② 备份清单 ~/workspace/gates/delete-backups/manifest.txt 含该路径一行。
用法：delete-gate.py check <路径>   # 无证明退出 1
      delete-gate.py backup <路径>  # 先备份到 delete-backups 再放行

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
