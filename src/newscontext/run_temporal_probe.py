"""구 경로 호환 shim. 실제 구현은 temporal.run_probe에 있다. Phase 3에서 제거한다."""
from .temporal.run_probe import *  # noqa: F401,F403
from .temporal.run_probe import main

if __name__ == "__main__":
    main()
