"""brief-desensitize-gate 对抗测试：凭据/自家域名命中拦截，干净简报放行，
缺配置 fail-closed。配置用临时合成值，不依赖个人路径。"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DOMAINS = ["example-own.workers.dev"]


def load():
    spec = importlib.util.spec_from_file_location(
        "brief_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def run_cli(path, config):
    env = dict(os.environ, GATES_CONFIG=config)
    return subprocess.run([sys.executable, os.path.join(HERE, "gate.py"), path],
                          capture_output=True, text=True, env=env)


class T(unittest.TestCase):
    def test_scan_blocks_and_passes(self):
        m = load()
        self.assertIn("token 形态", m.scan("key ghp_" + "A" * 30, DOMAINS))
        self.assertIn("自家接口域名",
                      m.scan("接口 a.example-own.workers.dev/x", DOMAINS))
        # 扩形态：Bearer / 支付 token / JWT 都应命中
        self.assertIn("Bearer 凭据",
                      m.scan("Authorization: Bearer abcdefgh1234", DOMAINS))
        self.assertTrue(m.scan("stripe sk_live_" + "a" * 16, DOMAINS))
        jwt = "eyJ" + "a" * 10 + "." + "b" * 10 + "." + "c" * 10
        self.assertIn("JWT", m.scan(jwt, DOMAINS))
        # 切断形态：前缀后长度不足完整 token 也拦
        self.assertTrue(m.scan("残片 ghp_ab12", DOMAINS))
        # 小写/混合大小写私钥头同样拦
        self.assertIn("私钥头", m.scan(
            "-----begin rsa private key-----", DOMAINS))
        self.assertIn("私钥头", m.scan(
            "-----Begin Private Key-----", DOMAINS))
        self.assertIn("私钥头", m.scan(
            "-----BEGIN OPENSSH PRIVATE KEY-----", DOMAINS))
        # ghp_ 后空格切断再接本体、零宽切断，都拦
        self.assertTrue(m.scan("残片 ghp_ " + "A" * 20, DOMAINS))
        self.assertTrue(m.scan("残片 ghp_\u200b" + "A" * 20, DOMAINS))
        self.assertTrue(m.scan("残片 ghp\u200b_" + "A" * 20, DOMAINS))
        # 长串无 @ 词字符不误报邮箱（有界正则也不回溯爆炸）
        self.assertEqual(m.scan("a" * 5000, DOMAINS), [])
        self.assertEqual(m.scan("普通简报，目标与完成标准齐全", DOMAINS), [])

    def test_cut_prefixes_and_invisible(self):
        m = load()
        # 全部前缀的切断残片都拦（前缀后 1-3 字符）
        for frag in ("ghp_ab", "sk-abc", "sk-proj-ab", "AKIA123456",
                     "ASIA123456", "hf_abc", "pypi-abc", "rk_live_abc",
                     "sk_live_ab", "xoxb-ab", "glpat-ab", "npm_ab",
                     "AIzaab", "github_pat_ab"):
            self.assertTrue(m.scan(f"见 {frag} 残片", DOMAINS), frag)
        # 换行/空格切断再接本体
        self.assertTrue(m.scan("ghp_\n" + "A" * 20, DOMAINS))
        self.assertTrue(m.scan("sk-\n" + "A" * 20, DOMAINS))
        self.assertTrue(m.scan("AKIA\n" + "A" * 16, DOMAINS))
        # 不可见字符切断：WORD JOINER / 软连字符 / 双向控制 / 变体选择符
        for ch in ("\u2060", "\u00ad", "\u202e", "\ufe0f", "\u061c"):
            self.assertTrue(
                m.scan("ghp_" + ch + "A" * 28, DOMAINS), repr(ch))
        # 裸前缀行文提及不误报
        self.assertEqual(m.scan("前缀 sk- 与 ghp_ 表示 token 类型", DOMAINS), [])

    def test_unicode_whitespace_cut_and_prose_fp(self):
        m = load()
        # Unicode 空白切断前缀后接长本体：NBSP/行分隔/段分隔/全角
        # 空格/换页/垂直制表/窄空格等全部拦，不只 ASCII 空格
        for ch in ("\u00a0", "\u2028", "\u2029", "\u3000", "\x0c",
                   "\x0b", "\u0085", "\u1680", "\u2000", "\u2007",
                   "\u202f", "\u205f"):
            self.assertTrue(
                m.scan("ghp_" + ch + "A" * 28, DOMAINS), repr(ch))
            # 空白切进前缀内部同样拦
            self.assertTrue(
                m.scan("ghp" + ch + "_" + "A" * 28, DOMAINS), repr(ch))
        # 蒙古文变体选择符 U+180B-U+180D、tag 区 U+E0000-E007F 剥离
        for ch in ("\u180b", "\u180c", "\u180d", "\U000e0000",
                   "\U000e0001", "\U000e007f"):
            self.assertTrue(
                m.scan("ghp_" + ch + "A" * 28, DOMAINS), repr(ch))
            self.assertTrue(
                m.scan("ghp" + ch + "_" + "A" * 28, DOMAINS), repr(ch))
        # 切断后本体够长（>=8）才拦，短词行文不误报
        self.assertTrue(m.scan("ghp_ " + "A" * 8, DOMAINS))
        for prose in ("见 hf_ note", "use sk-learn", "pypi-hosted",
                      "pypi- hosted", "npm_install", "the AKIA prefix",
                      "sk-learn-based 入门", "ghp_ is a prefix"):
            self.assertEqual(m.scan(prose, DOMAINS), [], prose)
        # 直连残片与带数字的长本体仍拦（收误报不放残片）
        for frag in ("ghp_ab", "sk-abc", "AKIA123456", "npm_install123",
                     "sk-learn123"):
            self.assertTrue(m.scan(f"见 {frag} 残片", DOMAINS), frag)

    def test_bidi_isolates_and_spaced_prose_fp(self):
        m = load()
        # 双向隔离符 U+2066-U+2069 切进前缀/前缀与本体之间：剥掉后拦
        for ch in ("\u2066", "\u2067", "\u2068", "\u2069"):
            self.assertTrue(
                m.scan("ghp" + ch + "_" + "A" * 28, DOMAINS), repr(ch))
            self.assertTrue(
                m.scan("gh" + ch + "p_" + "A" * 28, DOMAINS), repr(ch))
            self.assertTrue(
                m.scan("ghp_" + ch + "A" * 28, DOMAINS), repr(ch))
        # 空格切断分支与直连分支同口径：纯小写英文词行文不误报
        for prose in ("AKIA documentation", "hf_ tokenizer",
                      "pypi- hosted-packages", "sk- learn-more",
                      "npm_ dependency", "ghp_ prefix"):
            self.assertEqual(m.scan(prose, DOMAINS), [], prose)
        # 空格切断后接带数字/大写/下划线的长本体仍拦，不因豁免放行
        for frag in ("ghp_ " + "A" * 8, "hf_ abcdefg1",
                     "sk- learn12345", "AKIA ABCDEFGH",
                     "npm_ abc_defgh"):
            self.assertTrue(m.scan(frag, DOMAINS), frag)

    def test_config_type_confusion_and_bad_input(self):
        m = load()
        # 配置类型混淆一律 fail-closed，不静默放行/拆单字符/抛 traceback
        for bad in ({"q": "example-own.workers.dev"},
                    "example-own.workers.dev", 123, [], [""],
                    ["example-own.workers.dev", 123], [None]):
            with self.assertRaises(SystemExit, msg=repr(bad)):
                m.scan("ordinary english brief", bad)
        with tempfile.TemporaryDirectory() as d:
            cfg = os.path.join(d, "config.json")
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump({"own_interface_domains":
                           {"q": "example-own.workers.dev"}}, f)
            txt = os.path.join(d, "t.txt")
            with open(txt, "w", encoding="utf-8") as f:
                f.write("contact example-own.workers.dev/api\n")
            r = run_cli(txt, cfg)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)
            # 非 UTF-8 / FIFO 干净退出 2，不崩溃不挂死
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump({"own_interface_domains": DOMAINS}, f)
            bad = os.path.join(d, "bad.bin")
            with open(bad, "wb") as f:
                f.write(b"\xff\xfe")
            r = run_cli(bad, cfg)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)
            if hasattr(os, "mkfifo"):
                fifo = os.path.join(d, "fifo")
                os.mkfifo(fifo)
                env = dict(os.environ, GATES_CONFIG=cfg)
                r = subprocess.run(
                    [sys.executable, os.path.join(HERE, "gate.py"), fifo],
                    capture_output=True, text=True, env=env, timeout=10)
                self.assertEqual(r.returncode, 2)

    def test_cli_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = os.path.join(d, "config.json")
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump({"own_interface_domains": DOMAINS}, f)
            bad = os.path.join(d, "bad.md")
            clean = os.path.join(d, "clean.md")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("接口 example-own.workers.dev\n")
            with open(clean, "w", encoding="utf-8") as f:
                f.write("普通简报，无敏感内容\n")
            r = run_cli(bad, cfg)
            self.assertEqual(r.returncode, 1)
            self.assertIn("自家接口域名", r.stdout)
            self.assertEqual(run_cli(clean, cfg).returncode, 0)
            # 缺配置不按空域名表放行
            r = run_cli(clean, os.path.join(d, "no-such-config.json"))
            self.assertEqual(r.returncode, 2)
            self.assertIn("拦截", r.stderr)


if __name__ == "__main__":
    unittest.main()
