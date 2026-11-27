"""Minimal Part A structural contract, independent of LLM and database access."""
import hashlib
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ArticleVersion(Contract):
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
        if sha256(self.text.encode("utf-8")) != self.text_sha256:
            raise ValueError("text_sha256 does not match UTF-8 text")
        return self


class Evidence(Contract):
    version_id: str = Field(min_length=1)
    start: int = Field(ge=0, strict=True)
    end: int = Field(gt=0, strict=True)
    quote: str = Field(min_length=1)

    @model_validator(mode="after")
    def verify_range(self) -> Self:
        if self.end <= self.start:
            raise ValueError("end must exceed start")
        return self


class Claim(Contract):
    claim_id: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    epistemic_type: Literal["reported_fact", "forecast", "interpretation"]
    polarity: Literal["affirmative", "negated", "uncertain"]
    evidence: Evidence


def validate_evidence(article: ArticleVersion, claim: Claim) -> Claim:
    """Offsets use Python Unicode code points in the saved normalized text.

    This checks provenance and exact spans, not factual truth or entailment.
    """
    evidence = claim.evidence
    if evidence.version_id != article.version_id:
        raise ValueError("evidence references another article version")
    if evidence.end > len(article.text):
        raise ValueError("evidence exceeds article text")
    if article.text[evidence.start:evidence.end] != evidence.quote:
        raise ValueError("evidence quote does not match text span")
    return claim
