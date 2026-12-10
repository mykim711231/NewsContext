"""구 경로 호환 shim. 실제 구현은 verification.run_shadow에 있다. Phase 3에서 제거한다."""
from .verification.run_shadow import *  # noqa: F401,F403
from .verification.run_shadow import main

if __name__ == "__main__":
    main()
