"""AI 가 돌려준 글을 검사하고 다듬고, 터미널에 구획 나눠 찍는 곳.

과제는 '검증 후 재생성' 과 '후처리' 중 하나를 고르라고 한다. 여기서는 후처리를 골랐다.
이유는 README 의 '설계 판단' 에 적어뒀다. 요약하면
    - API 를 한 번 더 부르면 돈과 시간이 두 배가 되는데, 고칠 내용은 길이 자르기와
      헤더 채우기처럼 기계가 확실히 할 수 있는 일뿐이다.
    - 재생성은 결과가 매번 달라져서, 같은 diff 로 두 번 돌렸을 때 같은 게 나오지 않는다.
    - 과제 제약이 '1회 실행 시 요청 1~2회' 다.

파이썬 문법 메모
    dataclass          값만 들고 있는 작은 클래스를 짧게 만든다.
    list[str]          문자열이 들어가는 리스트라는 타입 표기. 동작에 영향은 없고 읽기용.
    textwrap 은 쓰지 않았다. 한글은 글자 수와 칸 수가 달라서 직접 자르는 게 예측 가능하다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .prompts import (
    COMMIT_TITLE_HARD_LIMIT,
    COMMIT_TITLE_SOFT_LIMIT,
    PR_SECTIONS,
    PR_TITLE_LIMIT,
)

RULE = "=" * 64
THIN = "-" * 64


@dataclass
class CommitMessage:
    title: str
    body_lines: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def render(self) -> str:
        if self.body_lines:
            return self.title + "\n\n" + "\n".join(self.body_lines)
        return self.title


@dataclass
class PullRequestDraft:
    title: str
    sections: list[tuple[str, list[str]]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def render_body(self) -> str:
        blocks = []
        for name, bullets in self.sections:
            blocks.append(f"## {name}\n" + "\n".join(bullets))
        return "\n\n".join(blocks)


def _strip_fences(text: str) -> str:
    """AI 가 ``` 로 감싸서 보낸 경우 그 줄만 걷어낸다."""
    lines = [line for line in text.splitlines() if not line.strip().startswith("```")]
    return "\n".join(lines).strip()


def _cut(text: str, limit: int) -> tuple[str, bool]:
    """limit 글자를 넘으면 자른다. 가능하면 띄어쓰기 경계에서 끊는다."""
    if len(text) <= limit:
        return text, False
    head = text[: limit - 1]
    space = head.rfind(" ")
    if space >= limit // 2:  # 너무 앞에서 끊기면 의미가 사라지므로 절반 이후만 인정
        head = head[:space]
    return head.rstrip(" ,.;:-") + "…", True


def parse_commit(raw: str, with_body: bool) -> CommitMessage:
    """AI 응답 -> CommitMessage. 길이/형식 규칙을 여기서 적용한다."""
    notes: list[str] = []
    text = _strip_fences(raw)
    lines = [line.rstrip() for line in text.splitlines()]
    lines = [line for line in lines if line.strip() != ""] or ["chore: 변경 사항 정리"]

    title = lines[0].strip()
    if title.startswith("- "):  # 제목에 불릿을 붙여 보낸 경우
        title = title[2:].strip()
    title = title.rstrip(".")

    title, cut = _cut(title, COMMIT_TITLE_HARD_LIMIT)
    if cut:
        notes.append(f"제목이 {COMMIT_TITLE_HARD_LIMIT}자를 넘어 잘랐습니다.")
    elif len(title) > COMMIT_TITLE_SOFT_LIMIT:
        notes.append(
            f"제목이 {len(title)}자입니다. 권장 {COMMIT_TITLE_SOFT_LIMIT}자를 넘지만 "
            f"최대 {COMMIT_TITLE_HARD_LIMIT}자 안이라 그대로 둡니다."
        )

    body_lines: list[str] = []
    if with_body:
        for line in lines[1:]:
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith(("- ", "* ", "• ")):
                body_lines.append("- " + stripped[2:].strip())
            else:
                body_lines.append("- " + stripped)  # 불릿이 아니면 불릿으로 맞춘다
        if not body_lines:
            notes.append("본문을 요청했지만 응답에 본문이 없어 제목만 출력합니다.")

    return CommitMessage(title=title, body_lines=body_lines, notes=notes)


def _fallback_bullet(section: str, context: str) -> str:
    if section == "Why":
        return f"- (자동 보완) {context} 변경에 대한 배경 설명이 응답에 없어 직접 채워 넣어야 합니다."
    if section == "What":
        return f"- (자동 보완) {context}"
    return "- (자동 보완) 변경한 파일을 실행하거나 테스트를 돌려 동작을 확인합니다."


def parse_pr(raw: str, context_hint: str) -> PullRequestDraft:
    """AI 응답 -> PullRequestDraft.

    Why/What/How to Test 세 섹션이 다 있는지, 각 섹션에 불릿이 1개 이상인지 본다.
    없으면 헤더와 '(자동 보완)' 불릿을 끼워 넣고 notes 에 그 사실을 남긴다.
    사람이 보고 고쳐야 할 자리를 숨기지 않고 드러내는 쪽을 골랐다.
    """
    notes: list[str] = []
    text = _strip_fences(raw)
    lines = text.splitlines()

    title = ""
    rest_start = 0
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.upper().startswith("TITLE:"):
            title = stripped.split(":", 1)[1].strip()
            rest_start = index + 1
        else:
            title = stripped.lstrip("# ").strip()
            rest_start = index + 1
        break

    if not title:
        title = "chore: 변경 사항 정리"
        notes.append("응답에서 PR 제목을 찾지 못해 기본값을 넣었습니다.")

    title, cut = _cut(title, PR_TITLE_LIMIT)
    if cut:
        notes.append(f"PR 제목이 {PR_TITLE_LIMIT}자를 넘어 잘랐습니다.")

    # 섹션 모으기: '## 이름' 을 만나면 그 뒤 줄들을 그 섹션에 담는다.
    found: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines[rest_start:]:
        stripped = line.strip()
        if stripped.startswith("#"):
            name = stripped.lstrip("# ").strip()
            matched = None
            for wanted in PR_SECTIONS:
                if name.lower().startswith(wanted.lower()):
                    matched = wanted
                    break
            current = matched
            if current is not None:
                found.setdefault(current, [])
            continue
        if current is None or not stripped:
            continue
        if stripped.startswith(("- ", "* ", "• ")):
            found[current].append("- " + stripped[2:].strip())
        else:
            found[current].append("- " + stripped)

    sections: list[tuple[str, list[str]]] = []
    for name in PR_SECTIONS:
        bullets = found.get(name, [])
        if name not in found:
            notes.append(f"'{name}' 섹션이 없어 자동으로 채워 넣었습니다.")
        if not bullets:
            if name in found:
                notes.append(f"'{name}' 섹션에 불릿이 없어 자동으로 채워 넣었습니다.")
            bullets = [_fallback_bullet(name, context_hint)]
        sections.append((name, bullets))

    return PullRequestDraft(title=title, sections=sections, notes=notes)


def validate_commit(message: CommitMessage, with_body: bool) -> list[str]:
    """출력 직전 자체 점검. 통과하면 빈 리스트."""
    problems: list[str] = []
    if not message.title:
        problems.append("커밋 제목이 비어 있습니다.")
    if len(message.title) > COMMIT_TITLE_HARD_LIMIT:
        problems.append(f"커밋 제목이 {COMMIT_TITLE_HARD_LIMIT}자를 넘습니다.")
    if with_body and not message.body_lines:
        problems.append("본문을 요청했으나 본문이 없습니다.")
    return problems


def validate_pr(draft: PullRequestDraft) -> list[str]:
    problems: list[str] = []
    if len(draft.title) > PR_TITLE_LIMIT:
        problems.append(f"PR 제목이 {PR_TITLE_LIMIT}자를 넘습니다.")
    names = [name for name, _ in draft.sections]
    for wanted in PR_SECTIONS:
        if wanted not in names:
            problems.append(f"'{wanted}' 섹션이 없습니다.")
    for name, bullets in draft.sections:
        if not bullets:
            problems.append(f"'{name}' 섹션에 불릿이 없습니다.")
    return problems


def print_commit(message: CommitMessage, with_body: bool) -> None:
    print(RULE)
    print("--- Commit Message ---")
    print(RULE)
    print(message.render())
    print(RULE)
    _print_checks(
        length_line=f"제목 {len(message.title)}자 "
        f"(권장 {COMMIT_TITLE_SOFT_LIMIT} / 최대 {COMMIT_TITLE_HARD_LIMIT})",
        extra=[f"본문 불릿 {len(message.body_lines)}개"] if with_body else [],
        problems=validate_commit(message, with_body),
        notes=message.notes,
    )


def print_pr(draft: PullRequestDraft) -> None:
    print(RULE)
    print("--- PR Title ---")
    print(RULE)
    print(draft.title)
    print()
    print(RULE)
    print("--- PR Body ---")
    print(RULE)
    print(draft.render_body())
    print(RULE)
    _print_checks(
        length_line=f"제목 {len(draft.title)}자 (최대 {PR_TITLE_LIMIT})",
        extra=[f"{name} 불릿 {len(bullets)}개" for name, bullets in draft.sections],
        problems=validate_pr(draft),
        notes=draft.notes,
    )


def _print_checks(
    length_line: str,
    extra: list[str],
    problems: list[str],
    notes: list[str],
) -> None:
    print("[검증]")
    print(f"  {length_line}")
    for line in extra:
        print(f"  {line}")
    if problems:
        for line in problems:
            print(f"  [NG] {line}")
    else:
        print("  [OK] 길이/형식 규칙을 모두 만족합니다.")
    if notes:
        print(THIN)
        print("[다듬은 내역]")
        for line in notes:
            print(f"  - {line}")
    print(THIN)
    print("이 초안은 최종 결과가 아닙니다. 내용을 확인하고 고친 뒤 사용하세요.")
