"""구 경로 호환 shim. 실제 구현은 report.run에 있다. Phase 3에서 제거한다."""
from .report.run import *  # noqa: F401,F403
from .report.run import main

if __name__ == "__main__":
    main()
