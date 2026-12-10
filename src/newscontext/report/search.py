"""근거 후보 검색. 원문을 문단 구간으로 나누고 항목별 어휘 후보를 고른다."""
import re

from newscontext.com.contracts import sha256
from newscontext.report.contracts import Segment, Source

PATTERNS = {
    "notice": r"서한|통보|발언", "agreement": r"합의|타결|협정",
    "order": r"행정명령|서명", "scheduled": r"발효|시행|예정",
    "observed": r"발효|시행", "assessment_a": r"평가|비판|우려|주장|긍정|실패",
    "assessment_b": r"평가|비판|우려|주장|긍정|실패", "market": r"환율|주가|종가|마감|지수",
}
OBSERVED = r"정식 시행됐|발효된 가운데|시행에 들어갔|발효됐다|시행됐다|시행되었다"
FUTURE = r"예정|예상|시행될|발효될|시행할|발효할|발효 시|시행 시|우려가|전망된다|것으로 보인다"


def segment_sources(sources: tuple[Source, ...]) -> dict[str, Segment]:
    """원문을 문단으로 나누고 버전·위치 기반 ID를 부여한다.

    입력: sources 중복 ID가 없는 원문 튜플.
    출력: {구간 ID: Segment}; context에는 앞뒤 문단을 포함한다.
    중복 원문 ID는 ValueError로 거부한다."""
    if len({s.source_id for s in sources}) != len(sources):
        raise ValueError("duplicate source ID")
    result = {}
    for source in sources:
        digest = sha256(source.content.encode())
        matches = list(re.finditer(r"[^\n]+(?:\n|$)|\n", source.content))
        for index, match in enumerate(matches):
            # 20자리 ID는 모델이 복사하다 일부를 빠뜨리는 사례가 있어 12자리로 줄인다.
            key = sha256(f"{source.source_id}:{digest}:{match.start()}:{match.end()}".encode())[:12]
            result[key] = Segment(evidence_id=key, source_id=source.source_id, version_hash=digest,
                                  start=match.start(), end=match.end(), text=match.group(),
                                  context=source.content[matches[max(0, index-1)].start():
                                                         matches[min(len(matches)-1, index+1)].end()])
    return result


def retrieve_candidates(segments: dict[str, Segment], limit: int = 12) -> dict[str, list[str]]:
    """항목별 어휘 후보를 기사별로 순환 선택한다.

    입력: segments 전체 구간, limit 항목당 최대 후보 수(1~30).
    출력: {질문 항목: 구간 ID 목록}. 점수는 사실성·의미 검증 점수가 아니다."""
    if not 1 <= limit <= 30:
        raise ValueError("candidate limit out of range")
    result = {}
    for slot, pattern in PATTERNS.items():
        candidates = [s for s in segments.values() if re.search(pattern, s.text)]
        def score(s):
            """현재 항목의 표현 일치 가중치를 계산한다. 입력: s 구간. 출력: 정수 점수."""
            bonus = bool(re.search(OBSERVED, s.text)) * 10 if slot == "observed" else 0
            bonus += bool(re.search(r"서명했다|서명한", s.text)) * 5 if slot == "order" else 0
            bonus += bool(re.search(r"종가|마감", s.text)) * 3 if slot == "market" else 0
            return bonus
        candidates.sort(key=lambda s: -score(s))
        # 같은 기사 문단이 모든 후보를 차지하지 않도록 기사별 순환 선택한다.
        groups: dict[str, list[Segment]] = {}
        for item in candidates:
            groups.setdefault(item.source_id, []).append(item)
        selected = []
        while groups and len(selected) < limit:
            heads = sorted(groups, key=lambda k: -score(groups[k][0]))
            for source_id in heads:
                selected.append(groups[source_id].pop(0).evidence_id)
                if not groups[source_id]:
                    del groups[source_id]
                if len(selected) == limit:
                    break
        result[slot] = selected
    return result
