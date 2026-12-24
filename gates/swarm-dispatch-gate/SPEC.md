# swarm-dispatch-gate

派活入口门：简报检查 + 原话贴回方式与注册表自贴能力对账。
用法：swarm-dispatch-gate.py <简报文件> --members Wabi,Pally,GetPod
能自贴的成员必须走自贴原话；不能自贴的（GetPod/备用算力）必须走代贴原话；
混合名单两种都要写明。派活前跑，不过不派。

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
