"""구 경로 호환 shim. 실제 구현은 temporal.windows에 있다. Phase 3에서 제거한다."""
from .temporal.windows import *  # noqa: F401,F403
