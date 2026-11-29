"""safe-mode 마스킹과 분량 제한 테스트. API 키 없이 돈다."""

import unittest

from aicommit import sanitize


class TestMask(unittest.TestCase):
    def test_masks_anthropic_key(self):
        text = 'ANTHROPIC_API_KEY="sk-ant-api03-ABCDEFGH12345678"'
        masked, counts = sanitize.mask_text(text)
        self.assertNotIn("sk-ant-api03", masked)
        self.assertIn(sanitize.MASK, masked)
        self.assertTrue(counts)

    def test_masks_email(self):
        masked, _ = sanitize.mask_text("연락처는 someone@example.com 입니다")
        self.assertNotIn("someone@example.com", masked)

    def test_masks_aws_key(self):
        masked, _ = sanitize.mask_text("AKIAIOSFODNN7EXAMPLE")
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", masked)

    def test_keeps_key_name_drops_value(self):
        masked, _ = sanitize.mask_text('password = "hunter2"')
        self.assertIn("password", masked)
        self.assertNotIn("hunter2", masked)

    def test_masks_jwt(self):
        token = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop"
        masked, _ = sanitize.mask_text(token)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", masked)

    def test_leaves_normal_code_alone(self):
        code = "def add(a, b):\n    return a + b\n"
        masked, counts = sanitize.mask_text(code)
        self.assertEqual(code, masked)
        self.assertEqual([], counts)


def _fake_diff(files: int, lines_each: int) -> str:
    blocks = []
    for index in range(files):
        body = "\n".join(f"+line {n}" for n in range(lines_each))
        blocks.append(f"diff --git a/f{index}.py b/f{index}.py\n{body}")
    return "\n".join(blocks)


class TestLimit(unittest.TestCase):
    def test_file_cap(self):
        diff = _fake_diff(20, 3)
        out, truncated, sent_files, _ = sanitize.limit_diff(diff, max_files=10, max_lines=10000)
        self.assertTrue(truncated)
        self.assertEqual(10, sent_files)
        self.assertIn("safe-mode 분량 제한", out)

    def test_line_cap(self):
        diff = _fake_diff(5, 100)
        _, truncated, _, sent_lines = sanitize.limit_diff(diff, max_files=100, max_lines=200)
        self.assertTrue(truncated)
        self.assertLessEqual(sent_lines, 200)

    def test_under_cap_untouched(self):
        diff = _fake_diff(2, 5)
        out, truncated, sent_files, _ = sanitize.limit_diff(diff, max_files=10, max_lines=200)
        self.assertFalse(truncated)
        self.assertEqual(2, sent_files)
        self.assertNotIn("생략", out)


class TestSanitize(unittest.TestCase):
    def test_off_is_passthrough(self):
        diff = 'KEY="sk-ant-api03-ABCDEFGH12345678"'
        out, report = sanitize.sanitize(diff, safe_mode=False, max_files=1, max_lines=1)
        self.assertEqual(diff, out)
        self.assertEqual(0, report.total_masked)
        self.assertFalse(report.truncated)

    def test_on_masks_and_limits(self):
        diff = 'diff --git a/a.py b/a.py\nKEY="sk-ant-api03-ABCDEFGH12345678"\n' + _fake_diff(30, 5)
        out, report = sanitize.sanitize(diff, safe_mode=True, max_files=3, max_lines=200)
        self.assertNotIn("sk-ant-api03", out)
        self.assertTrue(report.total_masked > 0)
        self.assertTrue(report.truncated)
        self.assertIn("마스킹", report.describe())


if __name__ == "__main__":
    unittest.main()
