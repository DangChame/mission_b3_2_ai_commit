"""프롬프트에 필요한 정보가 다 들어갔는지 확인한다."""

import unittest

from aicommit import prompts
from aicommit.git_collect import GitChanges


def sample() -> GitChanges:
    return GitChanges(
        branch="feature/ai-commit",
        status_raw=" M aicommit/cli.py\n?? docs/new.md",
        diff_raw="diff --git a/aicommit/cli.py b/aicommit/cli.py\n+print('hi')",
        files=["aicommit/cli.py", "docs/new.md"],
    )


class TestPrompts(unittest.TestCase):
    def test_commit_prompt_has_context(self):
        text = prompts.build_commit_prompt(sample(), "diff 본문", with_body=True)
        self.assertIn("feature/ai-commit", text)
        self.assertIn("aicommit/cli.py", text)
        self.assertIn("diff 본문", text)
        self.assertIn(str(prompts.COMMIT_TITLE_HARD_LIMIT), text)

    def test_commit_prompt_without_body(self):
        text = prompts.build_commit_prompt(sample(), "d", with_body=False)
        self.assertIn("제목 1줄만", text)

    def test_pr_prompt_has_all_sections(self):
        text = prompts.build_pr_prompt(sample(), "diff 본문")
        for name in prompts.PR_SECTIONS:
            self.assertIn(f"## {name}", text)
        self.assertIn("TITLE:", text)
        self.assertIn(str(prompts.PR_TITLE_LIMIT), text)

    def test_diff_goes_last(self):
        """지시가 자료에 묻히지 않게 diff 를 맨 뒤에 둔다."""
        text = prompts.build_pr_prompt(sample(), "DIFFBODY")
        self.assertGreater(text.index("DIFFBODY"), text.index("[규칙]"))

    def test_system_prompt_forbids_guessing(self):
        self.assertIn("추측", prompts.SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
