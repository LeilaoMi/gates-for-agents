# Cursor 接入

- rules 里写明门禁规矩（文档层），真正的拦截靠脚本：提交前 hook 跑公开面扫描与时间门。
- GitHub 写操作统一走包装脚本，内嵌 gh-gate 判定；不要让 agent 直接调 API。
- 夜跑审计同 Claude Code 页。
