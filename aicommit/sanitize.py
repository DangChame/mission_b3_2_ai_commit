r"""--safe-mode 에서 diff 를 손보는 곳.

과제 제약: diff 에 섞여 들어갈 수 있는 민감정보를 프롬프트에 넣지 않는다.
두 가지를 같이 한다.
    (A) 패턴 마스킹  - API 키처럼 생긴 문자열, 이메일, 비밀번호 대입문을 [MASKED] 로 바꾼다
    (B) 분량 제한    - 파일 수 / 줄 수 상한을 넘으면 자른다 (토큰 비용과 유출 범위를 같이 줄인다)

파이썬 문법 메모
    re.compile(r"...")  정규식을 미리 컴파일해 둔다. r"" 은 백슬래시를 그대로 쓰는 문자열.
    (?i)                대소문자 구분 없이 매칭.
    pattern.sub(a, b)   b 안에서 패턴에 맞는 부분을 a 로 바꾼다.
    \g<1>               바꿀 때 괄호로 잡아둔 1번 그룹을 그대로 되살린다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MASK = "[MASKED]"

# 이 목록에 규칙을 추가하면 safe-mode 가 그만큼 넓어진다.
_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "anthropic_key",
        re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),
        MASK,
    ),
    (
        "generic_sk_key",
        re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
        MASK,
    ),
    (
        "aws_access_key",
        re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{12,}\b"),
        MASK,
    ),
    (
        "github_token",
        re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
        MASK,
    ),
    (
        "private_key_block",
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        f"-----BEGIN {MASK} PRIVATE KEY-----",
    ),
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
        MASK,
    ),
    (
        # KEY=값 / "password": "값" 꼴의 대입문. 값만 지우고 키 이름은 남긴다.
        "assignment",
        re.compile(
            r"(?i)\b([A-Za-z0-9_\-]*(?:api[_\-]?key|secret|token|password|passwd|credential)"
            r"[A-Za-z0-9_\-]*\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\g<1>" + MASK,
    ),
    (
        "jwt",
        re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
        MASK,
    ),
)


@dataclass
class SanitizeReport:
    """무엇을 얼마나 지웠고 얼마나 잘랐는지. 터미널에 그대로 찍어 준다."""

    masked_counts: list[tuple[str, int]]
    original_lines: int
    sent_lines: int
    original_files: int
    sent_files: int
    truncated: bool

    @property
    def total_masked(self) -> int:
        return sum(count for _, count in self.masked_counts)

    def describe(self) -> str:
        parts = []
        if self.total_masked:
            detail = ", ".join(f"{name} {count}건" for name, count in self.masked_counts)
            parts.append(f"마스킹 {self.total_masked}건 ({detail})")
        else:
            parts.append("마스킹 0건")
        if self.truncated:
            parts.append(
                f"분량 제한 적용: 파일 {self.sent_files}/{self.original_files}, "
                f"줄 {self.sent_lines}/{self.original_lines}"
            )
        else:
            parts.append(f"분량 제한 미적용 ({self.sent_lines}줄)")
        return " / ".join(parts)


def mask_text(text: str) -> tuple[str, list[tuple[str, int]]]:
    """민감정보 패턴을 [MASKED] 로 바꾼 글과, 규칙별 적중 횟수를 돌려준다."""
    counts: list[tuple[str, int]] = []
    out = text
    for name, pattern, replacement in _RULES:
        out, hits = pattern.subn(replacement, out)
        if hits:
            counts.append((name, hits))
    return out, counts


def _split_by_file(diff_raw: str) -> list[list[str]]:
    """diff 를 'diff --git' 줄 기준으로 파일별 덩어리로 쪼갠다."""
    chunks: list[list[str]] = []
    current: list[str] = []
    for line in diff_raw.splitlines():
        if line.startswith("diff --git ") and current:
            chunks.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        chunks.append(current)
    return [c for c in chunks if c]


def limit_diff(diff_raw: str, max_files: int, max_lines: int) -> tuple[str, bool, int, int]:
    """파일 수와 줄 수 상한에 맞춰 diff 를 자른다.

    돌려주는 것: (자른 diff, 잘랐는지 여부, 보낸 파일 수, 보낸 줄 수)
    자를 때는 파일 단위로 버린다. 파일 중간을 끊으면 AI 가 맥락을 잘못 읽는다.
    """
    chunks = _split_by_file(diff_raw)
    kept: list[list[str]] = []
    line_total = 0
    truncated = False

    for chunk in chunks:
        if len(kept) >= max_files:
            truncated = True
            break
        if line_total + len(chunk) > max_lines:
            remaining = max_lines - line_total
            if remaining > 10:  # 조금이라도 의미 있게 남으면 그만큼만 싣는다
                kept.append(chunk[:remaining] + ["... (줄 수 상한으로 생략)"])
                line_total += remaining
            truncated = True
            break
        kept.append(chunk)
        line_total += len(chunk)

    body = "\n".join("\n".join(chunk) for chunk in kept)
    if truncated:
        body += (
            f"\n\n... (safe-mode 분량 제한: 파일 {len(kept)}/{len(chunks)}, "
            f"줄 {line_total}/{len(diff_raw.splitlines())} 만 전송)"
        )
    return body, truncated, len(kept), line_total


def sanitize(
    diff_raw: str,
    safe_mode: bool,
    max_files: int,
    max_lines: int,
) -> tuple[str, SanitizeReport]:
    """safe_mode 가 꺼져 있으면 원본을 그대로, 켜져 있으면 마스킹 + 분량 제한."""
    original_lines = len(diff_raw.splitlines())
    original_files = len(_split_by_file(diff_raw))

    if not safe_mode:
        return diff_raw, SanitizeReport(
            masked_counts=[],
            original_lines=original_lines,
            sent_lines=original_lines,
            original_files=original_files,
            sent_files=original_files,
            truncated=False,
        )

    masked, counts = mask_text(diff_raw)
    limited, truncated, sent_files, sent_lines = limit_diff(masked, max_files, max_lines)
    return limited, SanitizeReport(
        masked_counts=counts,
        original_lines=original_lines,
        sent_lines=sent_lines,
        original_files=original_files,
        sent_files=sent_files,
        truncated=truncated,
    )
