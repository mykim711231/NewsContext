"""원문 버전·주장·인용의 최소 구조와 원문 일치 검사를 정의한다. LLM·DB 접근은 없다.

- `ArticleVersion`: 기사 원문 한 버전(본문 해시 포함).
- `Evidence`: 원문의 `[start, end)` 구간 인용.
- `Claim`: 주장 + 그 주장을 뒷받침하는 인용.
- `validate_evidence`: 버전·범위·문구 일치만 검사하며, 의미가 맞는지는 판정하지 않는다.
"""
import hashlib
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


def sha256(data: bytes) -> str:
    """내용 해시를 계산한다. 입력: data bytes. 출력: SHA-256 64자리 16진수 문자열."""
    return hashlib.sha256(data).hexdigest()


class Contract(BaseModel):
    """공통 입력·출력 계약.

    입력: 하위 클래스가 정의한 필드. 출력: 추가 필드를 거부하는 변경 불가 Pydantic 객체."""
    model_config = ConfigDict(extra="forbid", frozen=True)


class ArticleVersion(Contract):
    """정규화한 기사 원문 한 버전.

    입력: version_id/source_url/publisher_oid 식별 정보, published_at/collected_at 시간대 포함 시각,
        text 원문, text_sha256 해시, normalization_version 정규화 버전.
    출력: UTF-8 본문 해시를 검사한 객체. 원문의 사실성·시각의 진위는 별도 검토한다."""
    version_id: str = Field(min_length=1)
    source_url: str = Field(pattern=r"^https://")
    publisher_oid: Literal["009", "011", "015"]
    published_at: AwareDatetime
    collected_at: AwareDatetime
    text: str = Field(min_length=1)
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    normalization_version: Literal["v1"] = "v1"

    @model_validator(mode="after")
    def verify_hash(self) -> Self:
        """본문과 저장 해시를 대조한다. 입력: self 기사 버전. 출력: 검사를 통과한 self. 불일치는 ValueError다."""
        if sha256(self.text.encode("utf-8")) != self.text_sha256:
            raise ValueError("text_sha256 does not match UTF-8 text")
        return self


class Evidence(Contract):
    """저장 원문에서 직접 인용한 구간.

    입력: version_id 원문 버전, start/end 문자 위치 [시작, 끝), quote 인용문.
    출력: 유효한 위치 순서의 객체. offset은 Python Unicode 문자 기준이며 원문 일치는 별도로 검사한다."""
    version_id: str = Field(min_length=1)
    start: int = Field(ge=0, strict=True)
    end: int = Field(gt=0, strict=True)
    quote: str = Field(min_length=1)

    @model_validator(mode="after")
    def verify_range(self) -> Self:
        """인용 범위 순서를 확인한다. 입력: self 근거. 출력: self. end가 start 이하이면 ValueError다."""
        if self.end <= self.start:
            raise ValueError("end must exceed start")
        return self


class Claim(Contract):
    """원문 근거에 연결한 주장.

    입력: claim_id 식별자, statement 주장, epistemic_type 보도/전망/해석 구분,
        polarity 긍정/부정/불확실 구분, evidence 인용 구간. 출력: 형식을 검사한 주장 객체."""
    claim_id: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    epistemic_type: Literal["reported_fact", "forecast", "interpretation"]
    polarity: Literal["affirmative", "negated", "uncertain"]
    evidence: Evidence


def validate_evidence(article: ArticleVersion, claim: Claim) -> Claim:
    """주장의 인용 버전·위치·문구가 원문과 일치하는지 확인한다.

    입력: article 저장 원문 버전, claim 근거가 연결된 주장. 출력: 검사한 claim.
    버전 불일치·범위 초과·문구 불일치는 ValueError다. 의미 지지나 사실성은 검사하지 않는다."""
    evidence = claim.evidence
    if evidence.version_id != article.version_id:
        raise ValueError("evidence references another article version")
    if evidence.end > len(article.text):
        raise ValueError("evidence exceeds article text")
    if article.text[evidence.start:evidence.end] != evidence.quote:
        raise ValueError("evidence quote does not match text span")
    return claim
