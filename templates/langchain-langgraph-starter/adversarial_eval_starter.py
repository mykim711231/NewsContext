"""적대적 평가 시작 템플릿: 역할 검증 → Arbiter → 섀도 측정.

API 키 없이 실행: python templates/langchain-langgraph-starter/adversarial_eval_starter.py
실제 모델 연결은 model_adapter.py를 참고한다. 원문·프롬프트 전문은 남기지 않는다.
"""
from dataclasses import dataclass

# 판정이 나쁠수록 큰 값. UNKNOWN은 실제 판정이 아니라 "검증 불가"에 가깝다.
RANK = {"PASS": 0, "UNKNOWN": 1, "FAIL": 2}
REQUIRED = ("scope", "causal", "citation")


@dataclass
class Case:
    """평가 사례 하나. verdicts는 역할→판정, red_team은 추가 소견이다."""

    case_id: str
    expected: str  # known_bad | known_good
    verdicts: dict[str, str]
    red_team: tuple[str, ...] = ()


def arbitrate(verdicts: dict[str, str], red_team: tuple[str, ...] = ()) -> str:
    """역할 판정을 집계한다.

    입력: verdicts 역할→PASS/FAIL/UNKNOWN, red_team 소견.
    출력: verified | needs_revision | blocked.
    누락 검사는 blocked, FAIL/UNKNOWN이나 red_team 소견은 needs_revision, 전부 PASS만 verified다."""
    if any(check not in verdicts for check in REQUIRED):
        return "blocked"
    if any(verdicts[check] != "PASS" for check in REQUIRED) or red_team:
        return "needs_revision"
    return "verified"


def shadow_measurement(cases: tuple[Case, ...]) -> dict:
    """사전 등록 평가셋으로 활성화 허용 여부를 판정한다.

    입력: cases known_bad/known_good 사례.
    출력: 건수와 activation_allowed. known_bad 전부 비-verified, known_good 전부 verified일 때만 True."""
    bad = [case for case in cases if case.expected == "known_bad"]
    good = [case for case in cases if case.expected == "known_good"]
    bad_failed = sum(arbitrate(case.verdicts, case.red_team) != "verified" for case in bad)
    good_passed = sum(arbitrate(case.verdicts, case.red_team) == "verified" for case in good)
    allowed = (bool(bad) and bool(good)
               and bad_failed == len(bad) and good_passed == len(good))
    return {"known_bad_failed": bad_failed, "known_bad_total": len(bad),
            "known_good_passed": good_passed, "known_good_total": len(good),
            "activation_allowed": allowed}


CASES = (
    Case("bad-1", "known_bad", {"scope": "FAIL", "causal": "PASS", "citation": "PASS"}),
    Case("bad-2", "known_bad", {"scope": "PASS", "causal": "UNKNOWN", "citation": "PASS"}),
    Case("good-1", "known_good", {"scope": "PASS", "causal": "PASS", "citation": "PASS"}),
)


if __name__ == "__main__":
    for case in CASES:
        print(case.case_id, case.expected, "->", arbitrate(case.verdicts, case.red_team))
    print("measurement:", shadow_measurement(CASES))
