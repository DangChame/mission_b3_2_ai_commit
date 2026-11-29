"""명령줄 입구. 옵션을 받고, 위 모듈들을 순서대로 불러서 화면에 찍는다.

흐름
    1) git 수집          git_collect.collect()
    2) safe-mode 손질    sanitize.sanitize()
    3) 프롬프트 조립     prompts.build_*_prompt()
    4) AI 호출           ai_client.AiClient.generate()   <- 여기서만 돈이 든다
    5) 검증/다듬기/출력  formatter.parse_* / print_*

파이썬 문법 메모
    argparse            --model 같은 옵션을 읽어주는 표준 라이브러리.
    add_subparsers()    'commit' / 'pr' 처럼 하위 명령을 만든다.
    action="store_true" 값 없이 --safe-mode 만 써도 True 가 되게 한다.
    sys.exit(코드)      종료 코드를 정해서 끝낸다. 0 이 정상.
"""

from __future__ import annotations

import argparse
import sys

from . import ai_client, formatter, git_collect, prompts, sanitize
from .errors import NoChanges, ToolError

PROGRAM = "python3 -m aicommit"
DEFAULT_SAFE_MAX_FILES = 10
DEFAULT_SAFE_MAX_LINES = 200


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description="git diff 를 읽어 커밋 메시지와 PR 초안을 AI 로 생성합니다.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(target: argparse.ArgumentParser) -> None:
        target.add_argument(
            "--model",
            default=ai_client.DEFAULT_MODEL,
            help=f"사용할 모델 (기본값 {ai_client.DEFAULT_MODEL})",
        )
        target.add_argument(
            "--temperature",
            type=float,
            default=ai_client.DEFAULT_TEMPERATURE,
            help=f"0.0~1.0. 0 에 가까우면 일정하고 딱딱하게, 1 에 가까우면 다양하게 (기본값 {ai_client.DEFAULT_TEMPERATURE})",
        )
        target.add_argument(
            "--base-url",
            default=None,
            help="API 주소. 코디세이 발급 키처럼 다른 서버를 쓸 때 (환경변수 ANTHROPIC_BASE_URL 로도 됨)",
        )
        target.add_argument(
            "--no-temperature",
            action="store_true",
            help="temperature 를 아예 보내지 않는다 (모델 기본값에 맡긴다)",
        )
        target.add_argument(
            "--max-tokens",
            type=int,
            default=ai_client.DEFAULT_MAX_TOKENS,
            help=f"응답 길이 상한 (기본값 {ai_client.DEFAULT_MAX_TOKENS})",
        )
        target.add_argument(
            "--staged",
            action="store_true",
            help="git add 한 변경만 본다 (git diff --cached)",
        )
        target.add_argument(
            "--safe-mode",
            action="store_true",
            help="diff 의 민감정보를 마스킹하고 전송 분량을 제한한다",
        )
        target.add_argument(
            "--safe-max-files",
            type=int,
            default=DEFAULT_SAFE_MAX_FILES,
            help=f"safe-mode 에서 보낼 최대 파일 수 (기본값 {DEFAULT_SAFE_MAX_FILES})",
        )
        target.add_argument(
            "--safe-max-lines",
            type=int,
            default=DEFAULT_SAFE_MAX_LINES,
            help=f"safe-mode 에서 보낼 최대 diff 줄 수 (기본값 {DEFAULT_SAFE_MAX_LINES})",
        )
        target.add_argument(
            "--show-prompt",
            action="store_true",
            help="AI 에 보낼 프롬프트를 먼저 보여준다 (API 호출 전에 확인용)",
        )
        target.add_argument(
            "--dry-run",
            action="store_true",
            help="프롬프트만 만들고 API 는 부르지 않는다 (요금 0원)",
        )

    commit = sub.add_parser("commit", help="커밋 메시지를 생성한다")
    add_common(commit)
    commit.add_argument(
        "--no-body",
        action="store_true",
        help="제목 1줄만 생성한다 (기본은 제목 + 본문 불릿)",
    )

    pr = sub.add_parser("pr", help="PR 제목과 본문 초안을 생성한다")
    add_common(pr)

    mask = sub.add_parser("mask", help="표준입력으로 받은 글의 민감정보를 마스킹해 보여준다")
    mask.add_argument("--file", help="파일에서 읽는다 (없으면 표준입력)")

    return parser


def _info(message: str) -> None:
    print(f"[INFO] {message}")


def _run_mask(args: argparse.Namespace) -> int:
    if args.file:
        with open(args.file, encoding="utf-8") as handle:
            text = handle.read()
    else:
        text = sys.stdin.read()
    masked, counts = sanitize.mask_text(text)
    print(masked, end="" if masked.endswith("\n") else "\n")
    total = sum(c for _, c in counts)
    detail = ", ".join(f"{name} {count}건" for name, count in counts) or "없음"
    print(f"\n[INFO] 마스킹 {total}건 ({detail})", file=sys.stderr)
    return 0


def _run_generate(args: argparse.Namespace) -> int:
    changes = git_collect.collect(staged_only=args.staged)
    _info(f"현재 브랜치: {changes.branch}")
    _info(f"Git status 수집 완료: {changes.file_count}개 파일 변경 감지")
    _info(f"Git diff 수집 완료: {changes.diff_line_count}줄")

    diff_for_prompt, report = sanitize.sanitize(
        changes.diff_raw,
        safe_mode=args.safe_mode,
        max_files=args.safe_max_files,
        max_lines=args.safe_max_lines,
    )
    if args.safe_mode:
        _info(f"safe-mode ON — {report.describe()}")
    else:
        _info("safe-mode OFF — diff 를 그대로 전송합니다. (--safe-mode 로 켜세요)")

    with_body = args.command == "commit" and not args.no_body
    if args.command == "commit":
        user_prompt = prompts.build_commit_prompt(changes, diff_for_prompt, with_body)
    else:
        user_prompt = prompts.build_pr_prompt(changes, diff_for_prompt)

    if args.show_prompt or args.dry_run:
        print(formatter.RULE)
        print("--- Prompt (system) ---")
        print(formatter.RULE)
        print(prompts.SYSTEM_PROMPT)
        print(formatter.RULE)
        print("--- Prompt (user) ---")
        print(formatter.RULE)
        print(user_prompt)
        print(formatter.RULE)

    if args.dry_run:
        _info("dry-run 이라 API 를 부르지 않고 종료합니다. AI API 호출 횟수: 0")
        return 0

    temperature = None if args.no_temperature else args.temperature
    client = ai_client.AiClient(
        model=args.model,
        max_tokens=args.max_tokens,
        temperature=temperature,
        base_url=args.base_url,
    )
    _info(f"API 주소: {client.base_url or '(SDK 기본값 api.anthropic.com)'}")
    if temperature is None:
        _info("temperature 를 보내지 않습니다 (--no-temperature).")
    elif not ai_client.model_accepts_temperature(args.model):
        _info(
            f"모델 '{args.model}' 은 temperature 를 받지 않아 보내지 않습니다. "
            "temperature 차이를 보려면 --model claude-haiku-4 로 실행하세요."
        )
    else:
        _info(
            f"temperature={temperature} 를 보냅니다 "
            f"(anthropic-version {ai_client.LEGACY_API_VERSION} 고정)."
        )

    _info(f"AI API 요청 중... model={args.model} max_tokens={args.max_tokens}")
    result = client.generate(prompts.SYSTEM_PROMPT, user_prompt)
    _info(
        f"AI API 호출 횟수: {client.call_count} / "
        f"토큰 입력 {result.input_tokens} 출력 {result.output_tokens} / "
        f"temperature 전송값 {result.temperature_sent}"
    )

    if args.command == "commit":
        print("[DONE] 커밋 메시지 생성 완료")
        message = formatter.parse_commit(result.text, with_body)
        formatter.print_commit(message, with_body)
    else:
        print("[DONE] PR 초안 생성 완료")
        # 섹션이 비어 있을 때 '(자동 보완)' 불릿에 끼워 넣을 최소한의 맥락
        context_hint = (
            f"{', '.join(changes.files[:3]) or '변경 파일'} 등 "
            f"{changes.file_count}개 파일 수정"
        )
        draft = formatter.parse_pr(result.text, context_hint)
        formatter.print_pr(draft)
    return 0


def main(argv: list[str] | None = None) -> int:
    # 표준출력을 한 줄씩 바로 내보낸다.
    # 파이썬은 출력이 터미널이 아니면(파일/파이프) 글자를 모아 두는데,
    # 그러면 stderr 로 가는 [ERROR] 가 먼저 찍혀서 순서가 뒤집혀 보인다.
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, OSError):
        pass

    parser = build_parser()
    args = parser.parse_args(argv)

    # temperature 범위 검사.
    #
    # 코디세이 게이트웨이에 범위를 벗어난 값을 보내 보니 이렇게 돌려줬다.
    #     400 invalid_request_error / "temperature: range: 0..1"
    # 즉 파라미터가 실제로 전달되고 검증된다. 그 400 을 그대로 사용자에게 보여주는 것보다
    # 요청을 보내기 전에 여기서 막는 쪽이 낫다. 토큰도 안 쓴다.
    if getattr(args, "temperature", None) is not None and not (0.0 <= args.temperature <= 1.0):
        parser.error(f"--temperature 는 0.0 ~ 1.0 사이여야 합니다 (받은 값: {args.temperature})")

    try:
        if args.command == "mask":
            return _run_mask(args)
        return _run_generate(args)
    except NoChanges as exc:
        # 오류가 아니다. 안내만 하고 정상 종료.
        print(f"[INFO] {exc} 생성하지 않고 종료합니다.")
        return exc.exit_code
    except ToolError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        print("\n[INFO] 사용자가 중단했습니다.", file=sys.stderr)
        return 130
