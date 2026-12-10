"""구 경로 호환 shim. 실제 구현은 ontology.run에 있다. Phase 3에서 제거한다."""
from .ontology.run import *  # noqa: F401,F403
from .ontology.run import main

if __name__ == "__main__":
    main()
