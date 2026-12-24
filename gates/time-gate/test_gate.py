"""time-gate 对抗测试：写死过期到期日拦截，未来日期/注释行/
显式 allow 放行，缺文件记取数失败。today 注入保证确定性。"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
TODAY = date(2030, 1, 15)


def load():
    spec = importlib.util.spec_from_file_location(
        "time_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class T(unittest.TestCase):
    def test_scan(self):
        m = load()
        with tempfile.TemporaryDirectory() as d:
            def write(name, text):
                p = os.path.join(d, name)
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
                return p

            expired = write("expired.py", "END_DATE = '2020-01-01'\n")
            problems = m.scan([expired], today=TODAY)
            self.assertEqual(len(problems), 1)
            self.assertIn("写死过期日期", problems[0])
            future = write("future.py", "END_DATE = '2099-01-01'\n")
            self.assertEqual(m.scan([future], today=TODAY), [])
            comment = write("comment.py", "# 历史：END_DATE = '2020-01-01'\n")
            self.assertEqual(m.scan([comment], today=TODAY), [])
            allowed = write(
                "allowed.py",
                "END_DATE = '2020-01-01'  # time-gate:allow 标本\n")
            self.assertEqual(m.scan([allowed], today=TODAY), [])
            problems = m.scan([os.path.join(d, "missing.py")], today=TODAY)
            self.assertEqual(len(problems), 1)
            self.assertIn("取数失败", problems[0])

    def test_equality_and_date_on_left_comparison(self):
        m = load()
        with tempfile.TemporaryDirectory() as d:
            def write(name, text):
                p = os.path.join(d, name)
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
                return p

            # 第四轮残留：== 比较与日期在左侧的比较照查
            for expr in ('if END_DATE == "2020-01-01": pass\n',
                         'if "2020-01-01" < deadline: pass\n',
                         'if "2020-01-01" == END_DATE: pass\n',
                         "if '20200101' >= deadline: pass\n",
                         'if "2020-01-01" > deadline: pass\n'):
                p = write("cmp2.py", expr)
                self.assertEqual(len(m.scan([p], today=TODAY)), 1, expr)
            # 未来日期与普通历史日期赋值不误报
            for expr in ('if END_DATE == "2099-01-01": pass\n',
                         'if "2099-01-01" < deadline: pass\n',
                         'created = "2020-01-01"\n'):
                p = write("cmp3.py", expr)
                self.assertEqual(m.scan([p], today=TODAY), [], expr)

    def test_docstring_comment_and_boundaries(self):
        m = load()
        with tempfile.TemporaryDirectory() as d:
            def write(name, text):
                p = os.path.join(d, name)
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
                return p

            # 多行 docstring 续行是文档语境，不误报；docstring 后
            # 的真代码仍照查
            doc = write("doc.py",
                        '"""\nEND_DATE = "2020-01-01"\n"""\n'
                        "END_DATE = '2099-01-01'\n")
            self.assertEqual(m.scan([doc], today=TODAY), [])
            doc2 = write("doc2.py",
                         '"""\n说明\n"""\nEND_DATE = "2020-01-01"\n')
            self.assertEqual(len(m.scan([doc2], today=TODAY)), 1)
            # 无历史标记的注释行照查，带标记才豁免
            plain = write("plain.py", "# END_DATE = '2020-01-01'\n")
            self.assertEqual(len(m.scan([plain], today=TODAY)), 1)
            marked = write("marked.py",
                           "# 旧错标本 END_DATE = '2020-01-01'\n")
            self.assertEqual(m.scan([marked], today=TODAY), [])
            # 行尾注释带历史标记不豁免代码部分
            tail = write("tail.py",
                         "END_DATE = '2020-01-01'  # 历史标本\n")
            self.assertEqual(len(m.scan([tail], today=TODAY)), 1)
            # time-gate:allow 写在字符串字面量里不算豁免
            in_str = write(
                "in_str.py",
                "X = 'time-gate:allow'; END_DATE = '2020-01-01'\n")
            self.assertEqual(len(m.scan([in_str], today=TODAY)), 1)
            # 长数字串内嵌日期不误报；正常 8 位日期照查
            long_digit = write("long.py", "END_DATE = '1202001019999'\n")
            self.assertEqual(m.scan([long_digit], today=TODAY), [])
            compact = write("compact.py", "END_DATE = '20200101'\n")
            self.assertEqual(len(m.scan([compact], today=TODAY)), 1)
            # 比较语义两支都命中
            for expr in ("if today >= '2020-01-01': pass\n",
                         "if today <= '2020-01-01': pass\n",
                         "if today > '2020-01-01': pass\n",
                         "if today < '2020-01-01': pass\n"):
                p = write("cmp.py", expr)
                self.assertEqual(len(m.scan([p], today=TODAY)), 1, expr)

    def test_comment_triple_quote_and_compatibility_date(self):
        m = load()
        with tempfile.TemporaryDirectory() as d:
            def write(name, text):
                p = os.path.join(d, name)
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
                return p

            # 注释里的三引号不开启文档态，后续代码照查（曾吞整段放行）
            for name, text in (
                    ("c1.py", '# note: """\nEND_DATE = "2020-01-01"\n'),
                    ("c2.py", "# note: '''\nEND_DATE = '2020-01-01'\n"),
                    # 代码行尾注释里的三引号同样不吞下一行
                    ("c3.py", 'X = 1  # """\nEND_DATE = "2020-01-01"\n'),
                    # 单引号字符串里的三引号不开启文档态
                    ("c4.py", "X = '\"\"\"'\nEND_DATE = '2020-01-01'\n")):
                p = write(name, text)
                self.assertEqual(len(m.scan([p], today=TODAY)), 1, name)
            # 真 docstring 仍豁免续行、闭合后代码照查（防收紧误伤）
            doc = write("doc3.py",
                        '"""\nEND_DATE = "2020-01-01"\n"""\n'
                        'END_DATE = "2020-01-01"\n')
            self.assertEqual(len(m.scan([doc], today=TODAY)), 1)
            # compatibility_date 万能豁免收紧：注释/字符串里仅出现
            # 该词不豁免，同行其他到期日期照查
            for name, text in (
                    ("k1.py", 'END_DATE = "2020-01-01"  '
                              '# compatibility_date\n'),
                    ("k2.py", 'X = "compatibility_date"; '
                              'END_DATE = "2020-01-01"\n'),
                    ("k3.py", 'compatibility_date = "2020-01-01"; '
                              'END_DATE = "2020-01-01"\n')):
                p = write(name, text)
                self.assertEqual(len(m.scan([p], today=TODAY)), 1, name)
            # 合法语境：compatibility_date 赋值位置的日期本身豁免
            # （用带到期语义的变量名证明豁免真生效，非语义未命中）
            for name, text in (
                    ("k4.py", 'VALID_compatibility_date = "2020-01-01"\n'),
                    ("k5.py", '"compatibility_date": "2020-01-01", '
                              'END_DATE = "2099-01-01"\n')):
                p = write(name, text)
                self.assertEqual(m.scan([p], today=TODAY), [], name)

    def test_compat_real_assignment_annotation_multiline_escaped(self):
        m = load()
        with tempfile.TemporaryDirectory() as d:
            def write(name, text):
                p = os.path.join(d, name)
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
                return p

            # compatibility_date 豁免只认真实赋值：注释/普通字符串
            # 内部出现不豁免
            for name, text in (
                    ("r1.py", "# END_DATE compatibility_date"
                              " = 2020-01-01\n"),
                    ("r2.py", 'DEADLINE = "compatibility_date'
                              ' = 2020-01-01"\n'),
                    ("r3.py", "END_DATE compatibility_date"
                              " = 2020-01-01\n")):
                p = write(name, text)
                self.assertEqual(len(m.scan([p], today=TODAY)), 1, name)
            # 真实赋值仍豁免：普通/字典键/带到期语义变量名/标注
            for name, text in (
                    ("r4.py", 'compatibility_date = "2020-01-01"\n'),
                    ("r5.py", 'cfg = {"compatibility_date":'
                              ' "2020-01-01"}\n'),
                    ("r6.py", 'VALID_compatibility_date: str'
                              ' = "2020-01-01"\n'),
                    ("r7.py", 'VALID_compatibility_date = (\n'
                              '    "2020-01-01"\n)\n')):
                p = write(name, text)
                self.assertEqual(m.scan([p], today=TODAY), [], name)
            # 类型标注与多行赋值到期日识别
            for name, text in (
                    ("a1.py", 'END_DATE: str = "2020-01-01"\n'),
                    ("a2.py", 'DEADLINE: str = (\n'
                              '    "2020-01-01"\n)\n'),
                    ("a3.py", 'END_DATE = (\n    "2020-01-01"\n)\n'),
                    ("a4.py", 'END_DATES = [\n    "2020-01-01",\n'
                              '    "2021-01-01",\n]\n'),
                    ("a5.py", 'END_DATE = \\\n    "2020-01-01"\n'),
                    ("a6.py", 'END_DATE =\n    "2020-01-01"\n'),
                    ("a7.py", '{"END_DATE": "2020-01-01"}\n')):
                p = write(name, text)
                problems = m.scan([p], today=TODAY)
                self.assertTrue(problems, name)
                if name == "a4.py":
                    self.assertEqual(len(problems), 2, problems)
            # 未来日期的标注/多行赋值不误报；多行结束后普通
            # 日期字面量不因续行状态残留被误查
            for name, text in (
                    ("f1.py", 'END_DATE: str = "2099-01-01"\n'),
                    ("f2.py", 'END_DATE = (\n    "2099-01-01"\n)\n'
                              'NOTE = "2020-01-01"\n')):
                p = write(name, text)
                self.assertEqual(m.scan([p], today=TODAY), [], name)
            # docstring 内转义三引号不算闭合，文档续行不误报；
            # 真闭合后的代码照查
            esc = write("esc.py",
                        'DOC = """\nfoo \\"""\n'
                        'END_DATE = "2020-01-01"\n"""\n')
            self.assertEqual(m.scan([esc], today=TODAY), [])
            esc2 = write("esc2.py",
                         'DOC = """\nfoo \\"""\n说明\n"""\n'
                         'END_DATE = "2020-01-01"\n')
            self.assertEqual(len(m.scan([esc2], today=TODAY)), 1)

    def test_fifo_dir_non_utf8(self):
        m = load()
        with tempfile.TemporaryDirectory() as d:
            fifo = os.path.join(d, "fifo")
            os.mkfifo(fifo)
            bad = os.path.join(d, "bad.py")
            with open(bad, "wb") as f:
                f.write(b"\xff\xfe")
            for target in (fifo, d, bad):
                problems = m.scan([target], today=TODAY)
                self.assertEqual(len(problems), 1, target)
                self.assertIn("取数失败", problems[0])
            # CLI 对目录干净退出 1，无回溯不挂死
            r = subprocess.run(
                [sys.executable, os.path.join(HERE, "gate.py"), d],
                capture_output=True, text=True, timeout=10)
            self.assertEqual(r.returncode, 1)
            self.assertNotIn("Traceback", r.stderr)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            gate = os.path.join(HERE, "gate.py")
            bad = os.path.join(d, "bad.py")
            good = os.path.join(d, "good.py")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("DEADLINE = '2020-01-01'\n")
            with open(good, "w", encoding="utf-8") as f:
                f.write("DEADLINE = '2099-01-01'\n")
            r = subprocess.run([sys.executable, gate, bad],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("problems=1", r.stdout)
            r = subprocess.run([sys.executable, gate, good],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0)
            self.assertIn("problems=0", r.stdout)


if __name__ == "__main__":
    unittest.main()
