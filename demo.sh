#!/bin/bash
#
# demo.sh — 평가 때 보여줄 것을 순서대로 돌린다.
#
#   bash demo.sh
#
# 평가표 항목 1(동작 확인)의 줄들을 위에서 아래로 그대로 따라간다.
#
# 공용 컴퓨터에서 돌릴 때
#   - 패키지를 설치하지 않아도 된다. anthropic 패키지가 없으면 표준 라이브러리로 보낸다.
#   - API 키를 파일이나 셸 설정에 남기지 않는다. 없으면 실행할 때 물어보고, 그 프로세스 안에서만 쓴다.
#   - 끝나고 아무것도 남지 않는다.

set -u
cd "$(dirname "$0")"

# ----------------------------------------------------------------------
# 파이썬 고르기
# ----------------------------------------------------------------------
# .venv 가 있으면 그걸 쓴다. 없으면 시스템 python3 로도 돌아간다.
# anthropic 패키지가 없으면 ai_client.py 가 표준 라이브러리 경로로 넘어간다.
if [ -x ".venv/bin/python" ]; then
    PY=".venv/bin/python"
else
    PY="python3"
fi
echo "파이썬  : $PY ($($PY -V 2>&1))"
if $PY -c "import anthropic" 2>/dev/null; then
    echo "전송    : 공식 SDK (anthropic 패키지)"
else
    echo "전송    : 표준 라이브러리 urllib (anthropic 패키지 없음 — 설치 안 해도 됩니다)"
fi

# ----------------------------------------------------------------------
# 주소와 키
# ----------------------------------------------------------------------
# 주소는 비밀이 아니다. 코디세이 API 콘솔 '문서' 탭에 적혀 있는 값이다.
: "${ANTHROPIC_BASE_URL:=https://copa.codyssey.kr}"
export ANTHROPIC_BASE_URL
echo "API 주소: $ANTHROPIC_BASE_URL"

# 키는 저장소에도, 이 스크립트에도 넣지 않는다.
# 환경변수에 없으면 여기서 물어본다. read -s 라 화면에 안 찍힌다.
if [ -z "${ANTHROPIC_API_KEY:-}" ] && [ -z "${AI_API_KEY:-}" ]; then
    echo
    echo "API 키가 환경변수에 없습니다."
    echo "코디세이 API 콘솔 > API 키 에서 발급한 sk-cody-live-... 를 붙여 넣으세요."
    echo "(입력한 글자는 화면에 보이지 않고, 이 실행에서만 쓰이고 사라집니다)"
    echo "그냥 Enter 를 누르면 키가 필요 없는 항목(0~3번)만 돌립니다."
    printf "키: "
    read -r -s TYPED_KEY
    echo
    [ -n "$TYPED_KEY" ] && export ANTHROPIC_API_KEY="$TYPED_KEY"
fi

HAVE_KEY="no"
[ -n "${ANTHROPIC_API_KEY:-}${AI_API_KEY:-}" ] && HAVE_KEY="yes"
echo "키      : $([ "$HAVE_KEY" = yes ] && echo '있음' || echo '없음 (4번 이후는 건너뜁니다)')"

step() {
    echo
    echo "################################################################"
    echo "## $1"
    echo "################################################################"
}
pause() { echo; read -r -p "[Enter] 다음..." _ || true; }
need_key() {
    if [ "$HAVE_KEY" = "no" ]; then
        echo "[건너뜀] API 키가 없습니다."
        return 1
    fi
    return 0
}

# 끝나거나 중간에 끊겨도 임시 변경을 되돌린다
cleanup() { git checkout -- README.md 2>/dev/null; }
trap cleanup EXIT

step "0. 테스트 — API 키 없이 전부 돈다"
$PY -m unittest discover -s tests -t . 2>&1 | tail -4
pause

step "1. 변경 사항이 없을 때 (안내 후 종료, 종료 코드 0)"
if [ -n "$(git status --porcelain)" ]; then
    echo "[건너뜀] 지금 변경 사항이 있습니다. git status 를 정리하고 다시 돌리면 볼 수 있습니다."
else
    $PY -m aicommit commit
    echo "종료 코드 = $?"
fi
pause

# 이 아래부터는 diff 가 필요하다. README 를 임시로 고친다. (끝에 되돌린다)
printf '\n<!-- demo.sh 임시 변경. 끝나면 되돌립니다. -->\n' >> README.md

step "2. API 키가 없을 때 (오류 출력 후 종료, 종료 코드 2)"
env -u ANTHROPIC_API_KEY -u AI_API_KEY $PY -m aicommit commit
echo "종료 코드 = $?"
pause

step "3. 프롬프트만 확인 (API 안 부름, 요금 0)"
$PY -m aicommit commit --safe-mode --dry-run 2>&1 | head -32
pause

step "4. 커밋 메시지 생성 (실제 호출)"
need_key && $PY -m aicommit commit --safe-mode
pause

step "5. PR 제목/본문 생성 — Why / What / How to Test"
need_key && $PY -m aicommit pr --safe-mode
pause

step "6. temperature 를 바꾸면 결과가 달라진다"
if need_key; then
    echo "--- temperature 0.0 ---"
    $PY -m aicommit commit --safe-mode --temperature 0.0 2>&1 | sed -n '/--- Commit Message ---/,/^\[검증\]/p'
    echo "--- temperature 1.0 ---"
    $PY -m aicommit commit --safe-mode --temperature 1.0 2>&1 | sed -n '/--- Commit Message ---/,/^\[검증\]/p'
fi
pause

step "7. max-tokens 를 줄이면 출력이 잘린다"
need_key && $PY -m aicommit commit --safe-mode --max-tokens 120 2>&1 | tail -18
pause

step "8. temperature 범위 검사 (게이트웨이가 0..1 로 강제한다)"
$PY -m aicommit commit --temperature 5.0
echo "종료 코드 = $?"
pause

step "9. safe-mode 마스킹 — 민감정보가 [MASKED] 로 바뀐다"
printf '\n<!-- API_KEY="sk-ant-api03-FAKEFAKEFAKEFAKE" / 연락처 someone@example.com -->\n' >> README.md
git diff README.md | $PY -m aicommit mask 2>&1 | tail -14

echo
echo "끝. README.md 의 임시 변경은 되돌렸습니다."
