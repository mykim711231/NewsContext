"""구 경로 호환 shim. 실제 구현은 report.search에 있다. Phase 3에서 제거한다."""
from .report.search import *  # noqa: F401,F403
