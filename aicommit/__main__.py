"""python3 -m aicommit 으로 실행되는 입구.

try/except ImportError 를 둔 이유
    python3 -m aicommit  (패키지로 실행) 과
    python3 aicommit     (폴더를 직접 실행) 둘 다 되게 하려고.
    후자는 상대 import (.cli) 가 안 먹혀서 sys.path 에 부모 폴더를 넣고 다시 시도한다.
"""

import sys

try:
    from .cli import main
except ImportError:  # python3 aicommit 처럼 패키지 밖에서 실행된 경우
    import os

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from aicommit.cli import main

if __name__ == "__main__":
    sys.exit(main())
