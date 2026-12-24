# brief-desensitize-gate

层级：通用核心。实现：`gates/brief-desensitize-gate/gate.py`；对抗测试：`gates/brief-desensitize-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

派活简报或对外材料里夹带凭据、自有接口域名、个人信息，被发给外部 agent 或公开渠道。扫描类别：token 形态（GitHub/OpenAI/AWS 等常见密钥前缀、JWT、Bearer 凭据、支付/云 token、私钥头含小写/混合大小写写法，连切断的 token 前缀、以及前缀后被空格或零宽字符切断再接本体的形态也拦）、自有接口域名、手机号、邮箱、身份证号、IP。命中只报类别、不回显命中的值；零宽字符先剥掉再扫，防插入零宽绕过。

## 触发

简报发出前、材料对外前，在发送入口跑一次；命中即不发，先脱敏再重跑。

## 输入示例

```bash
GATES_CONFIG=config.example.json python3 gates/brief-desensitize-gate/gate.py <简报文件>
# 干净：brief-desensitize-gate: hits=[]
# 命中：brief-desensitize-gate: hits=['手机号', '自家接口域名']
```

## 退出码

0 无命中放行；1 有命中拦截。缺配置、缺必填键、文件不存在一律非 0 退出报错，调用方按拦截处理（fail-closed，不按空域名表放行）。

## 边界

形态扫描不是语义审查：变形、编码、拆分书写的敏感内容可能漏检；邮箱/IP 等形态在正常技术材料里也可能误报，误报时改写材料而不是绕过。只扫给定文件，不扫附件与链接内容。

## 配置键

`config.json` 必填键 `own_interface_domains`（自有接口域名清单）；配置文件路径可用 `GATES_CONFIG` 改。token 等形态正则在 `gate.py` 里，扩展形态先补对抗测试。
