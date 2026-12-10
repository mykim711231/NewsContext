"""보고서 근거표의 데이터 계약. 검색·검증·실행 구현과 분리한 불변 모델."""
from typing import Literal

from pydantic import Field

from newscontext.com.contracts import Contract

SLOTS = {
    "notice": "통보·발언", "agreement": "합의", "order": "명령 서명",
    "scheduled": "시행 예정", "observed": "실제 시행 보도",
    "assessment_a": "평가 1", "assessment_b": "평가 2", "market": "시장 반응",
}


class Source(Contract):
    """검색에 사용할 원문 한 건.

    입력: source_id 식별자, url 출처, content 본문, list_date 목록일(선택).
    출력: 변경 불가한 원문 객체. 목록일은 사건일·공개시각으로 해석하지 않는다."""
    source_id: str = Field(min_length=1)
    url: str = Field(pattern=r"^https://")
    content: str = Field(min_length=1)
    list_date: str | None = None


class Segment(Contract):
    """원문에서 잘라 낸 근거 구간과 주변 문맥.

    입력: evidence_id 구간 ID, source_id 원문 ID, version_hash 본문 해시,
        start/end 문자 위치 [시작, 끝), text 구간, context 앞뒤 문단.
    출력: 원문 버전과 위치를 추적할 수 있는 변경 불가 객체."""
    evidence_id: str
    source_id: str
    version_hash: str
    start: int
    end: int
    text: str
    context: str


class Row(Contract):
    """질문 항목 하나에 대한 근거 선택 결과.

    입력: row_id 고정 항목, status 자료 상태, evidence_id 선택 근거(없으면 None),
        actor_quote/time_quote 원문의 발언자·시점 표현, policy_scope 정책 범위, reason 검토 사유.
    출력: 형식을 검증한 한 행. 값의 의미 정확성은 별도 검토한다."""
    row_id: Literal["notice", "agreement", "order", "scheduled", "observed",
                    "assessment_a", "assessment_b", "market"]
    status: Literal["supported", "partial", "insufficient"]
    evidence_id: str | None
    actor_quote: str = ""
    time_quote: str = ""
    policy_scope: Literal["reciprocal", "automobile", "other", "unspecified"]
    reason: str = Field(min_length=1, max_length=500)


class Table(Contract):
    """고정 8개 질문 항목의 근거표.

    입력: rows 근거 행 튜플. 출력: 8행의 변경 불가 객체.
    항목의 중복·누락은 validate_table에서 추가 검사한다."""
    rows: tuple[Row, ...] = Field(min_length=8, max_length=8)


class Issue(Contract):
    """수정할 위치와 오류 종류.

    입력: row_id 대상 행(*는 전체), field 필드명, code 오류 코드.
    출력: 검증 피드백과 부분 수정에 사용하는 변경 불가 객체."""
    row_id: str
    field: str
    code: str


class PatchChange(Contract):
    """부분 수정 한 건.

    입력: row_id 대상 행, updates 변경 필드→값.
    출력: 변경 불가 객체. 허용 행·필드는 apply_patch가 검사한다."""
    row_id: str = Field(min_length=1)
    updates: dict[str, str | None] = Field(min_length=1)


class Patch(Contract):
    """부분 수정 요청.

    입력: changes 변경 목록. 출력: 변경 불가 객체.
    행·필드 허용 여부와 정상 행 보존은 apply_patch가 검사한다."""
    changes: list[PatchChange] = Field(min_length=1)


class SelectionRow(Contract):
    """1단계 근거 선택 결과 한 행.

    입력: row_id 고정 항목, status 자료 상태, evidence_id 선택 근거(없으면 None),
        policy_scope 정책 범위, reason 검토 사유.
    출력: 형식을 검증한 선택 행. 인용문은 2단계에서 별도로 추출한다."""
    row_id: Literal["notice", "agreement", "order", "scheduled", "observed",
                    "assessment_a", "assessment_b", "market"]
    status: Literal["supported", "partial", "insufficient"]
    evidence_id: str | None
    policy_scope: Literal["reciprocal", "automobile", "other", "unspecified"]
    reason: str = Field(min_length=1, max_length=500)


class Selection(Contract):
    """1단계 근거 선택 묶음. 입력: rows 8행. 출력: 변경 불가 선택 객체."""
    rows: tuple[SelectionRow, ...] = Field(min_length=8, max_length=8)


class QuoteRow(Contract):
    """2단계 인용 추출 결과 한 행.

    입력: row_id 고정 항목, actor_quote 발언자 표현, time_quote 시점 표현(없으면 빈 문자열).
    출력: 선택 구간 context에서 복사한 인용 행."""
    row_id: Literal["notice", "agreement", "order", "scheduled", "observed",
                    "assessment_a", "assessment_b", "market"]
    actor_quote: str = ""
    time_quote: str = ""


class Quotes(Contract):
    """2단계 인용 추출 묶음. 입력: rows 0~8행. 출력: 변경 불가 인용 객체.
    모델이 일부 행을 빠뜨리거나 중복할 수 있으므로 병합은 selection_to_table이 담당한다."""
    rows: tuple[QuoteRow, ...] = Field(max_length=8)
