# delete-gate

层级：通用核心。实现：`gates/delete-gate/gate.py`；对抗测试：`gates/delete-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

删文件前没有备份，删错了找不回来。删除前必须有哈希绑定的备份证明二选一：备份目录下同名备份非空且 sha256 与源一致（目录比整树哈希），或备份清单 `manifest.txt` 有一行「绝对路径 + sha256」且哈希与源（源已删时与备份）一致、备份非空。只有空文件、只有路径一行、哈希对不上，都不算证明。

## 触发

任何删除动作前先 `check`；无证明先 `backup` 再删。接入方式见 `adopt/` 各页的 hook 示例。

## 输入示例

```bash
python3 gates/delete-gate/gate.py backup <路径>   # 先备份到 ~/.gates-for-agents/delete-backups/
python3 gates/delete-gate/gate.py check <路径>    # 有证明放行
```

## 退出码

0 放行（备份成功或有证明）；1 无证明拦截；2 用法错误。

## 边界

证明的是「备份内容与源哈希一致」，不证明备份介质长期可读；重要文件备份后应抽查可恢复。绕过本门直接 `rm` 的通道要靠 hook 或入口收敛堵住，本门本身只是判定器。

## 配置键

`GATES_HOME`（默认 `~/.gates-for-agents`），备份落在 `$GATES_HOME/delete-backups/`；`config.json` 可选键 `delete_backup_max_age_days`（默认 30，备份证明最大年龄；缺配置文件用默认值，文件损坏 fail-closed）。
