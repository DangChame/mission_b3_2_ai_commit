"""프롬프트 조립만 하는 곳.

여기서는 API 를 부르지 않는다. 글자(프롬프트)를 만들어서 돌려줄 뿐이다.
그래서 API 키 없이도 테스트할 수 있다. 실제로 tests/test_prompts.py 가 그렇게 돈다.

프롬프트에 무엇을 넣었나 (과제 요구: '어떤 정보를 포함했고 왜 그렇게 구성했는지')
    1. 역할   - 너는 커밋 메시지를 쓰는 도구다. 설명이나 인사말을 붙이지 말라.
    2. 양식   - 출력 모양을 정확히 못 박는다. 뒤에서 기계가 검사해야 하므로.
    3. 규칙   - 길이 상한, 섹션 헤더, 불릿 최소 개수.
    4. 맥락   - 브랜치 이름, 바뀐 파일 목록, 변경 규모(파일 수/줄 수).
    5. 증거   - git diff 본문. 가장 길어서 맨 뒤에 둔다.
    사람이 쓴 지시(1~3)를 앞에, 기계가 모아온 자료(4~5)를 뒤에 두면
    지시가 자료 안의 문장에 묻히지 않는다.
"""

from __future__ import annotations

from .git_collect import GitChanges

COMMIT_TITLE_SOFT_LIMIT = 50
COMMIT_TITLE_HARD_LIMIT = 72
PR_TITLE_LIMIT = 80
PR_SECTIONS = ("Why", "What", "How to Test")

SYSTEM_PROMPT = (
    "당신은 Git 변경 사항을 읽고 커밋 메시지와 Pull Request 초안을 쓰는 도구입니다.\n"
    "지시한 양식만 출력합니다. 인사말, 설명, 코드 블록 표시(```)를 붙이지 않습니다.\n"
    "변경 내용에 실제로 근거가 있는 것만 씁니다. diff 에 없는 기능을 추측해서 쓰지 않습니다.\n"
    "한국어로 씁니다. 단, 커밋 제목의 타입 접두사(feat, fix, docs, refactor, test, chore)는 영어로 둡니다."
)


def _context_block(changes: GitChanges, diff_for_prompt: str) -> str:
    """4번(맥락) + 5번(증거)를 한 덩어리로 만든다."""
    file_list = "\n".join(f"- {name}" for name in changes.files) or "- (없음)"
    return (
        "[변경 맥락]\n"
        f"브랜치: {changes.branch}\n"
        f"변경 파일 수: {changes.file_count}\n"
        f"diff 줄 수: {changes.diff_line_count}\n"
        "변경 파일 목록:\n"
        f"{file_list}\n\n"
        "[git status --porcelain]\n"
        f"{changes.status_raw.strip() or '(출력 없음)'}\n\n"
        "[git diff]\n"
        f"{diff_for_prompt.strip() or '(diff 본문 없음. 새로 추가된 파일일 수 있음)'}\n"
    )


def build_commit_prompt(changes: GitChanges, diff_for_prompt: str, with_body: bool) -> str:
    """커밋 메시지용 프롬프트."""
    lines = [
        "아래 Git 변경 사항을 요약해 커밋 메시지를 작성하세요.",
        "",
        "[출력 양식]",
        "첫 줄: 커밋 제목 1줄",
    ]
    if with_body:
        lines += [
            "둘째 줄: 빈 줄",
            "셋째 줄부터: 본문. '- ' 로 시작하는 불릿 2~4개.",
        ]
    else:
        lines.append("본문은 쓰지 않습니다. 제목 1줄만 출력합니다.")

    lines += [
        "",
        "[규칙]",
        f"- 제목은 {COMMIT_TITLE_SOFT_LIMIT}자 이내를 권장하고 {COMMIT_TITLE_HARD_LIMIT}자를 넘기지 않습니다.",
        "- 제목은 'feat: ' 처럼 타입 접두사로 시작하고, 마침표로 끝내지 않습니다.",
        "- 제목은 명령형으로 씁니다. (예: '추가', '수정', '정리')",
    ]
    if with_body:
        lines += [
            "- 본문 불릿에는 바뀐 파일 또는 모듈 이름을 1~3개 언급합니다.",
            "- 본문 불릿에는 핵심 변경 사항을 1~2개 담습니다.",
        ]
    lines += ["", _context_block(changes, diff_for_prompt)]
    return "\n".join(lines)


def build_pr_prompt(changes: GitChanges, diff_for_prompt: str) -> str:
    """PR 제목/본문용 프롬프트."""
    section_rules = "\n".join(f"## {name}\n- 불릿 1개 이상" for name in PR_SECTIONS)
    lines = [
        "아래 Git 변경 사항을 바탕으로 Pull Request 제목과 본문 초안을 작성하세요.",
        "",
        "[출력 양식]",
        "첫 줄에 다음을 그대로 씁니다: TITLE: <PR 제목 1줄>",
        "그 다음 빈 줄 하나를 두고, 아래 구조의 본문을 씁니다.",
        "",
        section_rules,
        "",
        "[규칙]",
        f"- PR 제목은 {PR_TITLE_LIMIT}자를 넘기지 않습니다.",
        "- 섹션 헤더는 '## Why', '## What', '## How to Test' 세 개를 정확히 이 표기로 씁니다.",
        "- 각 섹션에는 '- ' 로 시작하는 불릿이 최소 1개 있어야 합니다.",
        "- Why 에는 이 변경이 필요했던 배경을, What 에는 실제로 바뀐 것을,",
        "  How to Test 에는 검증에 쓸 명령이나 확인 절차를 씁니다.",
        "- How to Test 의 불릿은 실행 가능한 형태로 씁니다.",
        "",
        _context_block(changes, diff_for_prompt),
    ]
    return "\n".join(lines)
