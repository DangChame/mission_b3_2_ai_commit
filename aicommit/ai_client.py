"""AI API 호출만 담당하는 곳.

두 가지 방법으로 부를 수 있다
    1) 공식 SDK (anthropic 패키지). 설치되어 있으면 이쪽을 쓴다.
    2) 표준 라이브러리 urllib. 패키지가 없으면 이쪽으로 넘어간다.

왜 둘 다 두었나
    평가는 공용 맥에서 진행된다. 그 컴퓨터에 pip install 을 할 수 있을지,
    네트워크가 열려 있을지, 파이썬 환경이 외부 관리(externally-managed)인지 알 수 없다.
    패키지 설치가 막히면 과제 시연 자체를 못 한다.
    요청/응답 모양은 둘 다 같은 Messages API 라서, 없으면 직접 HTTP 로 보내면 된다.
    설치되어 있으면 SDK 를 쓰는 것이 낫다. 재시도와 오류 타입을 알아서 처리해 준다.

여기서는 git 을 모르고, 출력 모양도 모른다. '프롬프트를 받아 글자를 돌려준다' 만 한다.
덕분에 프롬프트 조립(prompts.py)과 결과 검증(formatter.py)은 API 키 없이 테스트할 수 있다.

쓰는 API
    Anthropic Messages API. 공식 파이썬 SDK(anthropic)를 쓴다.
    pip install -r requirements.txt

temperature 를 보내는 방법 (직접 확인한 내용, 2026-11-29)
    설치된 anthropic SDK 2.14.0 은
      - messages.create() 에 temperature 파라미터가 아예 없고 (TypeError 가 난다)
      - 기본으로 anthropic-version: 2026-10-21 헤더를 보내는데,
        그 API 버전은 temperature / top_p / top_k 를 모든 모델에서 400 으로 거절한다.
    과제는 temperature 를 CLI 옵션으로 바꿀 수 있어야 한다고 요구한다. 그래서
      - temperature 를 보낼 때만 anthropic-version 을 2023-06-01 로 고정하고
      - extra_body={"temperature": ...} 로 요청 본문에 직접 실어 보낸다.
    temperature 를 받지 않는 최신 모델을 --model 로 고르면 보내지 않고 화면에 알린다.
    기본 모델은 temperature 를 받는 claude-haiku-4-5 로 두었다.
    (--temperature 0 으로 주면 temperature 를 끄지 않고 0 을 보낸다.
     아예 안 보내려면 --no-temperature 를 쓴다.)

파이썬 문법 메모
    os.environ.get("A")        환경변수를 읽는다. 없으면 None.
    dict 언패킹 **{...}        함수에 넘길 키워드 인자를 딕셔너리로 조립해서 한번에 넘긴다.
    raise X(...) from exc      원래 예외를 숨기지 않고 '이것 때문에 생긴 예외' 로 묶는다.
    except A as exc:           잡은 예외 객체를 exc 라는 이름으로 쓴다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from .errors import ApiCallFailed, MissingApiKey

# 환경변수 이름. 앞에 있는 것부터 찾는다.
API_KEY_ENVS = ("ANTHROPIC_API_KEY", "AI_API_KEY")

# 다른 서버(게이트웨이)로 보낼 때 쓰는 주소.
#
# 코디세이가 과정 학습자에게 Anthropic 호환 API 키를 발급해 준다.
# 키는 sk-cody-live-... 로 시작하고, api.anthropic.com 이 아니라 과정 서버로 보내야 한다.
# "호환 방식: Anthropic" 이라 요청/응답 모양은 같고 주소만 다르다.
# 그래서 SDK 를 그대로 쓰고 base_url 만 바꾼다.
BASE_URL_ENVS = ("ANTHROPIC_BASE_URL", "AI_BASE_URL")

# temperature 를 받아 주는 마지막 API 버전. SDK 기본값(2026-10-21)은 거절한다.
LEGACY_API_VERSION = "2023-06-01"

# 기본 모델.
#
# 코디세이가 발급해 주는 키를 쓸 때는 코디세이 모델 ID 를 써야 한다.
# 같은 모델인데 이름이 다르다.
#     코디세이 claude-haiku-4   = Claude Haiku 4.5  (토큰 차감 0.5배)
#     코디세이 claude-sonnet-4  = Claude Sonnet 4.6 (1배)
#     코디세이 claude-opus-4-7  = Claude Opus 4.7   (1.5배)
# Anthropic 에 직접 붙을 때는 claude-haiku-4-5 처럼 원래 ID 를 쓴다.
#
# 기본값을 haiku 계열로 둔 이유
#   - 토큰 차감이 가장 적다 (0.5배)
#   - temperature 를 받는다. 과제가 그 옵션을 요구하는데 최신 모델은 받지 않는다.
DEFAULT_MODEL = "claude-haiku-4"
DEFAULT_MAX_TOKENS = 1024
DEFAULT_TEMPERATURE = 0.3

# temperature / top_p 를 받지 않는 모델들. 접두사로 비교한다.
NO_SAMPLING_PREFIXES = (
    "claude-opus-5",
    "claude-opus-4-6",
    "claude-opus-4-7",   # 코디세이 claude-opus-4-7 도 여기 걸린다
    "claude-opus-4-8",
    "claude-sonnet-5",
    "claude-sonnet-4",   # claude-sonnet-4-6 과 코디세이 claude-sonnet-4 를 같이 잡는다
    "claude-fable-5",
    "claude-mythos-5",
)


def model_accepts_temperature(model: str) -> bool:
    return not model.startswith(NO_SAMPLING_PREFIXES)


def find_base_url() -> str | None:
    """환경변수에서 API 주소를 찾는다. 없으면 None (= SDK 기본값 api.anthropic.com)."""
    for name in BASE_URL_ENVS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip().rstrip("/")
    return None


def find_api_key() -> str:
    """환경변수에서 키를 찾는다. 없으면 MissingApiKey.

    키를 코드에 적지 않는 이유는 README 의 '설계 판단' 에 적어뒀다.
    """
    for name in API_KEY_ENVS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    names = " 또는 ".join(API_KEY_ENVS)
    raise MissingApiKey(
        f"{names} 환경변수가 설정되지 않았습니다.\n"
        '  예) export ANTHROPIC_API_KEY="YOUR_KEY"'
    )


@dataclass
class AiResult:
    base_url: str
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    temperature_sent: float | None


class AiClient:
    """호출 횟수를 자기가 센다. 과제 제약(1회 실행 시 1~2회)을 눈으로 확인하려고."""

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        temperature: float | None = DEFAULT_TEMPERATURE,
        base_url: str | None = None,
    ) -> None:
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature
        # 인자로 준 것이 우선, 없으면 환경변수, 그것도 없으면 SDK 기본값
        self.base_url = (base_url or "").strip().rstrip("/") or find_base_url()
        self.call_count = 0
        self._client = None  # 실제로 부를 때 만든다 (키 없이 객체만 만들 수 있게)

    @property
    def sends_temperature(self) -> bool:
        """이번 실행에서 temperature 를 실제로 보내는가."""
        return self.temperature is not None and model_accepts_temperature(self.model)

    def _ensure_client(self):
        if self._client is not None:
            return self._client
        api_key = find_api_key()  # 키가 없으면 여기서 멈춘다
        try:
            import anthropic
        except ImportError:
            # 패키지가 없으면 표준 라이브러리로 직접 보낸다. 위 모듈 설명 참고.
            self._anthropic = None
            self._client = _UrllibTransport(api_key, self.base_url, self.sends_temperature)
            return self._client
        self._anthropic = anthropic

        headers = {}
        if self.sends_temperature:
            # 이 버전 고정이 없으면 temperature 가 400 으로 거절된다. 위 주석 참고.
            headers["anthropic-version"] = LEGACY_API_VERSION

        kwargs = {"api_key": api_key, "default_headers": headers}
        if self.base_url:
            kwargs["base_url"] = self.base_url
        self._client = anthropic.Anthropic(**kwargs)
        return self._client

    def generate(self, system_prompt: str, user_prompt: str) -> AiResult:
        client = self._ensure_client()
        anthropic = self._anthropic

        kwargs = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        temperature_sent = None
        if self.sends_temperature:
            # SDK 2.x 에는 temperature 파라미터가 없어서 요청 본문에 직접 싣는다.
            kwargs["extra_body"] = {"temperature": self.temperature}
            temperature_sent = self.temperature

        self.call_count += 1

        # 표준 라이브러리 경로. 오류를 ApiCallFailed 로 바꾸는 일은 그쪽에서 한다.
        if anthropic is None:
            text, usage = client.send(kwargs)
            if not text:
                raise ApiCallFailed("응답에 글자가 없습니다. (max-tokens 를 늘려 보세요)")
            return AiResult(
                base_url=self.base_url or "(기본값)",
                text=text,
                model=self.model,
                input_tokens=usage.get("input_tokens", 0) or 0,
                output_tokens=usage.get("output_tokens", 0) or 0,
                temperature_sent=temperature_sent,
            )

        try:
            response = client.messages.create(**kwargs)
        # 구체적인 것부터 넓은 것 순서로 잡는다. 순서를 바꾸면 뒤쪽이 안 걸린다.
        except anthropic.AuthenticationError as exc:
            raise ApiCallFailed(f"인증 실패입니다. API Key 를 확인하세요. ({exc})") from exc
        except anthropic.NotFoundError as exc:
            raise ApiCallFailed(
                f"모델 '{self.model}' 을 찾을 수 없습니다. --model 값을 확인하세요. ({exc})"
            ) from exc
        except anthropic.RateLimitError as exc:
            raise ApiCallFailed(f"요청이 너무 많습니다. 잠시 뒤 다시 시도하세요. ({exc})") from exc
        except anthropic.APIStatusError as exc:
            raise ApiCallFailed(
                f"API 가 오류를 돌려줬습니다. status={exc.status_code} / {exc}"
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise ApiCallFailed(f"네트워크 연결에 실패했습니다. ({exc})") from exc

        text = "".join(
            block.text for block in response.content if getattr(block, "type", "") == "text"
        ).strip()
        if not text:
            raise ApiCallFailed(
                f"응답에 글자가 없습니다. stop_reason={getattr(response, 'stop_reason', '?')} "
                "(max-tokens 를 늘려 보세요)"
            )

        usage = getattr(response, "usage", None)
        return AiResult(
            base_url=self.base_url or "(SDK 기본값)",
            text=text,
            model=self.model,
            input_tokens=getattr(usage, "input_tokens", 0) or 0,
            output_tokens=getattr(usage, "output_tokens", 0) or 0,
            temperature_sent=temperature_sent,
        )


class _UrllibTransport:
    """anthropic 패키지가 없을 때 쓰는 대체 전송기. 표준 라이브러리만 쓴다.

    Messages API 는 평범한 JSON POST 다.
        POST {base_url}/v1/messages
        헤더: x-api-key, anthropic-version, content-type
        본문: {"model", "max_tokens", "system", "messages", ("temperature")}

    파이썬 문법 메모
        urllib.request.Request(...)   요청 객체를 만든다 (헤더/본문 포함)
        urlopen(req)                  실제로 보내고 응답을 받는다
        with ... as r:                다 쓰면 연결을 닫는다
        HTTPError                     4xx/5xx 일 때 던져지는 예외. 본문을 e.read() 로 읽는다
        URLError                      연결 자체가 안 될 때 (DNS, 네트워크)
    """

    DEFAULT_HOST = "https://api.anthropic.com"

    def __init__(self, api_key: str, base_url: str | None, pin_version: bool) -> None:
        self.api_key = api_key
        self.base = (base_url or self.DEFAULT_HOST).rstrip("/")
        # temperature 를 보낼 때는 옛 API 버전으로 고정해야 한다. 위 LEGACY_API_VERSION 주석 참고.
        self.version = LEGACY_API_VERSION if pin_version else "2023-06-01"

    def send(self, kwargs: dict) -> tuple[str, dict]:
        import json
        import urllib.error
        import urllib.request

        body = {
            "model": kwargs["model"],
            "max_tokens": kwargs["max_tokens"],
            "system": kwargs["system"],
            "messages": kwargs["messages"],
        }
        # SDK 경로에서는 extra_body 에 담아 두었다. 여기서는 본문에 바로 넣는다.
        body.update(kwargs.get("extra_body") or {})

        request = urllib.request.Request(
            self.base + "/v1/messages",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": self.version,
                "content-type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            if exc.code == 401:
                raise ApiCallFailed(f"인증 실패입니다. API Key 를 확인하세요. (401 / {detail})") from exc
            if exc.code == 404:
                raise ApiCallFailed(
                    f"주소나 모델을 찾을 수 없습니다. --base-url / --model 을 확인하세요. (404 / {detail})"
                ) from exc
            if exc.code == 429:
                raise ApiCallFailed(f"요청이 너무 많습니다. 잠시 뒤 다시 시도하세요. (429 / {detail})") from exc
            raise ApiCallFailed(f"API 가 오류를 돌려줬습니다. status={exc.code} / {detail}") from exc
        except urllib.error.URLError as exc:
            raise ApiCallFailed(f"네트워크 연결에 실패했습니다. ({exc.reason})") from exc

        text = "".join(
            block.get("text", "")
            for block in payload.get("content", [])
            if block.get("type") == "text"
        ).strip()
        return text, payload.get("usage") or {}
