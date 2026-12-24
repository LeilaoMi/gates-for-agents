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
