"""응답 파싱 / 길이·형식 규칙 후처리 테스트. API 를 부르지 않는다."""

import unittest

from aicommit import formatter
from aicommit.prompts import COMMIT_TITLE_HARD_LIMIT, PR_SECTIONS, PR_TITLE_LIMIT


class TestCommit(unittest.TestCase):
    def test_title_and_body(self):
        raw = "feat: 커밋 생성 기능 추가\n\n- cli.py 에 commit 명령 추가\n- 프롬프트 조립 분리"
        msg = formatter.parse_commit(raw, with_body=True)
        self.assertEqual("feat: 커밋 생성 기능 추가", msg.title)
        self.assertEqual(2, len(msg.body_lines))
        self.assertEqual([], formatter.validate_commit(msg, with_body=True))

    def test_long_title_is_cut(self):
        raw = "feat: " + ("아주긴제목" * 30)
        msg = formatter.parse_commit(raw, with_body=False)
        self.assertLessEqual(len(msg.title), COMMIT_TITLE_HARD_LIMIT)
        self.assertTrue(msg.notes)
        self.assertEqual([], formatter.validate_commit(msg, with_body=False))

    def test_code_fence_stripped(self):
        raw = "```\nfix: 오류 처리 보강\n```"
        msg = formatter.parse_commit(raw, with_body=False)
        self.assertEqual("fix: 오류 처리 보강", msg.title)

    def test_trailing_period_removed(self):
        msg = formatter.parse_commit("docs: README 보강.", with_body=False)
        self.assertFalse(msg.title.endswith("."))

    def test_non_bullet_body_becomes_bullet(self):
        raw = "feat: 추가\n\n첫째 줄 설명\n둘째 줄 설명"
        msg = formatter.parse_commit(raw, with_body=True)
        self.assertTrue(all(line.startswith("- ") for line in msg.body_lines))

    def test_empty_response_gets_fallback(self):
        msg = formatter.parse_commit("   \n\n  ", with_body=False)
        self.assertTrue(msg.title)
        self.assertEqual([], formatter.validate_commit(msg, with_body=False))


class TestPr(unittest.TestCase):
    GOOD = (
        "TITLE: feat: 커밋/PR 자동 생성 기능 추가\n\n"
        "## Why\n- 작성 시간이 오래 걸린다\n\n"
        "## What\n- cli.py 추가\n- prompts.py 추가\n\n"
        "## How to Test\n- python3 -m aicommit commit 실행\n"
    )

    def test_parses_all_sections(self):
        draft = formatter.parse_pr(self.GOOD, "테스트")
        self.assertEqual("feat: 커밋/PR 자동 생성 기능 추가", draft.title)
        self.assertEqual(list(PR_SECTIONS), [name for name, _ in draft.sections])
        self.assertEqual([], formatter.validate_pr(draft))
        self.assertEqual([], draft.notes)

    def test_missing_section_is_filled(self):
        raw = "TITLE: fix: 수정\n\n## Why\n- 이유\n\n## What\n- 내용\n"
        draft = formatter.parse_pr(raw, "테스트")
        self.assertEqual([], formatter.validate_pr(draft))
        self.assertTrue(any("How to Test" in note for note in draft.notes))

    def test_empty_section_is_filled(self):
        raw = "TITLE: fix: 수정\n\n## Why\n\n## What\n- 내용\n\n## How to Test\n- 확인\n"
        draft = formatter.parse_pr(raw, "테스트")
        bullets = dict(draft.sections)["Why"]
        self.assertEqual(1, len(bullets))
        self.assertIn("자동 보완", bullets[0])

    def test_long_pr_title_is_cut(self):
        raw = "TITLE: " + ("길다" * 80) + "\n\n## Why\n- a\n\n## What\n- b\n\n## How to Test\n- c\n"
        draft = formatter.parse_pr(raw, "테스트")
        self.assertLessEqual(len(draft.title), PR_TITLE_LIMIT)
        self.assertEqual([], formatter.validate_pr(draft))

    def test_markdown_title_without_prefix(self):
        raw = "# feat: 제목만 마크다운\n\n## Why\n- a\n\n## What\n- b\n\n## How to Test\n- c\n"
        draft = formatter.parse_pr(raw, "테스트")
        self.assertEqual("feat: 제목만 마크다운", draft.title)

    def test_section_order_is_normalized(self):
        raw = (
            "TITLE: x\n\n## How to Test\n- c\n\n## What\n- b\n\n## Why\n- a\n"
        )
        draft = formatter.parse_pr(raw, "테스트")
        self.assertEqual(list(PR_SECTIONS), [name for name, _ in draft.sections])

    def test_garbage_response_still_valid(self):
        draft = formatter.parse_pr("AI 가 양식을 무시하고 아무 말이나 했다", "테스트")
        self.assertEqual([], formatter.validate_pr(draft))
        self.assertEqual(3, len(draft.notes) - sum(1 for n in draft.notes if "제목" in n))


if __name__ == "__main__":
    unittest.main()
