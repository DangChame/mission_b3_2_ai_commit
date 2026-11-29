#!/bin/bash
#
# demo.sh — 평가 때 보여줄 것을 순서대로 돌린다.
#
#   bash demo.sh
#
# 평가표 항목 1(동작 확인)의 줄들을 위에서 아래로 그대로 따라간다.
#
# 미리 해둘 것
#   export ANTHROPIC_API_KEY="sk-cody-live-........"
#   export ANTHROPIC_BASE_URL="https://copa.codyssey.kr"
#
# 키가 없어도 1번과 2번은 돌아간다. 3~6번은 키가 필요하다.

set -u
cd "$(dirname "$0")"

# venv 가 있으면 그걸 쓴다.
# 시스템 python3 에는 anthropic 패키지가 없을 수 있다.
if [ -x ".venv/bin/python" ]; then
    PY=".venv/bin/python"
else
    PY="python3"
    echo "[주의] .venv 가 없습니다. 먼저 이렇게 만드세요:"
    echo "       python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
    echo
fi

step() {
    echo
    echo "################################################################"
    echo "## $1"
    echo "################################################################"
}
pause() { echo; read -r -p "[Enter] 다음..." _ || true; }

step "0. 테스트 — API 키 없이 전부 돈다"
$PY -m unittest discover -s tests -t . 2>&1 | tail -4
pause

step "1. 변경 사항이 없을 때 (안내 후 종료, 종료 코드 0)"
git stash list >/dev/null 2>&1
if [ -n "$(git status --porcelain)" ]; then
    echo "[건너뜀] 지금 변경 사항이 있습니다. 이 항목을 보려면 변경을 되돌리고 다시 돌리세요."
else
    $PY -m aicommit commit
    echo "종료 코드 = $?"
fi
pause

step "2. API 키가 없을 때 (오류 출력 후 종료, 종료 코드 2)"
# 일부러 변경을 하나 만든다
printf '\n# demo 용 임시 변경\n' >> README.md
env -u ANTHROPIC_API_KEY -u AI_API_KEY $PY -m aicommit commit
echo "종료 코드 = $?"
pause

step "3. 프롬프트만 확인 (API 안 부름, 요금 0)"
$PY -m aicommit commit --safe-mode --dry-run 2>&1 | head -30
pause

step "4. 커밋 메시지 생성 (실제 호출)"
$PY -m aicommit commit --safe-mode
pause

step "5. PR 제목/본문 생성 — Why / What / How to Test"
$PY -m aicommit pr --safe-mode
pause

step "6. temperature 를 바꾸면 결과가 달라진다"
echo "--- temperature 0.0 ---"
$PY -m aicommit commit --safe-mode --temperature 0.0 2>&1 | sed -n '/Commit Message/,/검증/p'
echo "--- temperature 1.0 ---"
$PY -m aicommit commit --safe-mode --temperature 1.0 2>&1 | sed -n '/Commit Message/,/검증/p'
pause

step "7. max-tokens 를 줄이면 출력이 잘린다"
$PY -m aicommit commit --safe-mode --max-tokens 120 2>&1 | tail -16
pause

step "8. temperature 범위 검사 (게이트웨이가 0..1 로 강제한다)"
$PY -m aicommit commit --temperature 5.0
echo "종료 코드 = $?"
pause

step "9. safe-mode 마스킹만 따로 보기"
git diff | $PY -m aicommit mask 2>&1 | tail -12

# 임시 변경 되돌리기
git checkout -- README.md 2>/dev/null
echo
echo "끝. README.md 의 임시 변경은 되돌렸습니다."
