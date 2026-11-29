"""Git 변경 사항 수집.

이 파일은 AI 를 모른다. git 명령을 돌려서 문자열을 돌려주는 일만 한다.
AI 호출(ai_client.py)과 분리해 둔 이유는 README 의 '왜 이렇게 나눴나' 에 적어뒀다.

파이썬 문법 메모
    subprocess.run(...)          다른 프로그램을 실행하고 끝날 때까지 기다린다.
    capture_output=True          그 프로그램이 찍은 글자를 변수로 받아온다.
    text=True                    bytes 가 아니라 str 로 받는다.
    @dataclass                   __init__ 을 자동으로 만들어 주는 장식(데코레이터).
    from __future__ import ...   아래 타입 힌트에서 list[str] 같은 표기를 쓰기 위한 것.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field

from .errors import NoChanges, NotAGitRepo


@dataclass
class GitChanges:
    """수집 결과를 한 덩어리로 묶어 들고 다니는 상자."""

    branch: str
    status_raw: str
    diff_raw: str
    files: list[str] = field(default_factory=list)

    @property
    def diff_line_count(self) -> int:
        if not self.diff_raw:
            return 0
        return len(self.diff_raw.splitlines())

    @property
    def file_count(self) -> int:
        return len(self.files)


def _run_git(args: list[str], cwd: str | None = None) -> str:
    """git 명령 하나를 돌리고 표준출력을 돌려준다. 실패하면 예외."""
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:  # git 자체가 깔려 있지 않은 경우
        raise NotAGitRepo("git 명령을 찾을 수 없습니다. git 을 먼저 설치하세요.") from exc

    if done.returncode != 0:
        message = (done.stderr or done.stdout).strip()
        raise NotAGitRepo(f"git {' '.join(args)} 실패: {message}")
    return done.stdout


def ensure_git_repo(cwd: str | None = None) -> None:
    """여기가 git 저장소의 루트인지 확인한다.

    과제 요구사항: 'CLI 실행은 Git이 초기화된 프로젝트 루트 디렉토리에서 수행'
    그래서 저장소인지 + 루트인지 둘 다 본다.
    """
    inside = _run_git(["rev-parse", "--is-inside-work-tree"], cwd).strip()
    if inside != "true":
        raise NotAGitRepo("여기는 git 저장소가 아닙니다.")

    top = _run_git(["rev-parse", "--show-toplevel"], cwd).strip()
    here = _run_git(["rev-parse", "--show-prefix"], cwd).strip()
    if here:
        raise NotAGitRepo(
            f"프로젝트 루트에서 실행하세요. 루트는 {top} 이고 지금은 그 안의 {here} 입니다."
        )


def current_branch(cwd: str | None = None) -> str:
    name = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd).strip()
    return name or "(detached)"


def _parse_porcelain(status_raw: str) -> list[str]:
    """git status --porcelain 한 줄에서 파일 이름만 꺼낸다.

    한 줄 모양:  ' M aicommit/cli.py'   '?? docs/new.md'   'R  old.py -> new.py'
    앞 2칸이 상태 기호, 3번째 칸부터가 경로다.
    """
    files: list[str] = []
    for line in status_raw.splitlines():
        if len(line) < 4:
            continue
        path = line[3:].strip()
        if " -> " in path:  # 이름이 바뀐 경우는 새 이름을 쓴다
            path = path.split(" -> ", 1)[1]
        path = path.strip('"')
        if path and path not in files:
            files.append(path)
    return files


def collect(staged_only: bool = False, cwd: str | None = None) -> GitChanges:
    """status + diff 를 모아 GitChanges 로 돌려준다.

    staged_only=True 면 git add 한 것만(--cached) 본다.
    변경이 하나도 없으면 NoChanges 예외를 던진다. 호출한 쪽에서 메시지를 찍고 끝낸다.
    """
    ensure_git_repo(cwd)

    status_raw = _run_git(["status", "--porcelain"], cwd)
    files = _parse_porcelain(status_raw)

    diff_args = ["--no-pager", "diff"]
    if staged_only:
        diff_args.append("--cached")
    diff_raw = _run_git(diff_args, cwd)

    # 새로 만든 파일(untracked)은 git diff 에 안 나온다. 목록만이라도 알려준다.
    if not diff_raw.strip() and not files:
        raise NoChanges("변경 사항이 없습니다.")

    return GitChanges(
        branch=current_branch(cwd),
        status_raw=status_raw,
        diff_raw=diff_raw,
        files=files,
    )
