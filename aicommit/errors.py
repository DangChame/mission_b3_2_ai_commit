"""이 프로그램이 직접 던지는 예외들.

파이썬 문법 메모
    class ToolError(Exception): -> Exception 을 상속해서 내 예외를 만든다.
    상속해두면 except ToolError: 한 줄로 내가 만든 예외만 골라 잡을 수 있다.
    라이브러리가 던지는 예외(네트워크 오류 등)와 섞이지 않는다.
"""


class ToolError(Exception):
    """사용자에게 보여줄 메시지를 담은, 예상된 실패."""

    exit_code = 1


class MissingApiKey(ToolError):
    exit_code = 2


class NotAGitRepo(ToolError):
    exit_code = 3


class NoChanges(ToolError):
    """변경 사항이 없는 것은 오류가 아니다. 그래서 종료 코드 0."""

    exit_code = 0


class ApiCallFailed(ToolError):
    exit_code = 4
