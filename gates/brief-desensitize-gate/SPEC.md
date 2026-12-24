# brief-desensitize-gate

层级：通用核心。实现：`gates/brief-desensitize-gate/gate.py`；对抗测试：`gates/brief-desensitize-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

派活简报或对外材料里夹带凭据、自有接口域名、个人信息，被发给外部 agent 或公开渠道。扫描类别：token 形态（GitHub/OpenAI/AWS 等常见密钥前缀、JWT、Bearer 凭据、支付/云 token、私钥头含小写/混合大小写写法，连切断的 token 前缀、以及前缀后被空白或零宽字符切断再接本体的形态也拦）、自有接口域名、手机号、邮箱、身份证号、IP。命中只报类别、不回显命中的值；零宽/不可见格式字符（含 WORD JOINER、软连字符、双向控制（含隔离符 U+2066-U+2069）、变体选择符、蒙古文变体选择符 U+180B-U+180D、tag 区 U+E0000-U+E007F）先剥掉再扫，防插入不可见字符绕过。切断形态覆盖全部已知前缀：前缀后只剩 1 个以上 token 字符拦；被空白切断（全部 Unicode 空白，含 NBSP/U+2028/U+3000/换页，不只 ASCII 空格，空白切进前缀内部也算）再接足够长本体（≥8 字符）拦。收误报：切断后只接短词（`hf_ note`、`AKIA prefix`）、纯小写英文单词形态（直连 `sk-learn`、`npm_install` 与空格切断 `AKIA documentation`、`hf_ tokenizer` 同口径）、裸前缀后无 token 字符（如行文提「sk- 开头」）不拦。

## 触发

简报发出前、材料对外前，在发送入口跑一次；命中即不发，先脱敏再重跑。

## 输入示例

```bash
GATES_CONFIG=config.example.json python3 gates/brief-desensitize-gate/gate.py <简报文件>
# 干净：brief-desensitize-gate: hits=[]
# 命中：brief-desensitize-gate: hits=['手机号', '自家接口域名']
```

## 退出码

0 无命中放行；1 有命中拦截；2 用法/配置/读文件错误（缺配置、缺必填键、配置类型混淆、文件不存在/非普通文件/非 UTF-8）。非 0 一律按拦截处理（fail-closed，不按空域名表放行）。

## 边界

形态扫描不是语义审查：变形、编码、拆分书写的敏感内容可能漏检；邮箱/IP 等形态在正常技术材料里也可能误报，误报时改写材料而不是绕过。只扫给定文件，不扫附件与链接内容。

## 配置键

`config.json` 必填键 `own_interface_domains`（自有接口域名清单，须为非空字符串数组，对象/字符串/整数等类型混淆一律报错）；配置文件路径可用 `GATES_CONFIG` 改。token 等形态正则在 `gate.py` 里，扩展形态先补对抗测试。
