"""구 경로 호환 shim. 실제 구현은 verification.gate에 있다. Phase 3에서 제거한다."""
from .verification.gate import *  # noqa: F401,F403
