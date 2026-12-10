"""구 경로 호환 shim. 실제 구현은 report.render에 있다. Phase 3에서 제거한다."""
from .report.render import *  # noqa: F401,F403
