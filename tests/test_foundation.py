import gzip

import pytest
from pydantic import ValidationError

from newscontext.archive import read_blob, write_blob
from newscontext.contracts import ArticleVersion, Claim, sha256, validate_evidence


TEXT = "[합성 표본] 금리 인하 가능성이 보도됐다. 실제 인하 여부는 미확인."


def article(**overrides):
    fields = dict(version_id="synthetic-v1", source_url="https://example.org/synthetic",
                  publisher_oid="009", published_at="2026-11-18T09:00:00+09:00",
                  collected_at="2026-11-19T09:00:00+09:00", text=TEXT,
                  text_sha256=sha256(TEXT.encode()))
    return ArticleVersion(**(fields | overrides))


def claim(**evidence_overrides):
    start = TEXT.index("금리")
    quote = "금리 인하 가능성"
    evidence = dict(version_id="synthetic-v1", start=start, end=start + len(quote), quote=quote)
    return Claim(claim_id="c1", statement="금리 인하 가능성 보도", epistemic_type="forecast",
                 polarity="uncertain", evidence=evidence | evidence_overrides)


def test_unicode_evidence_roundtrip():
    assert validate_evidence(article(), claim()).epistemic_type == "forecast"


@pytest.mark.parametrize("overrides", [{"version_id": "other"}, {"quote": "인하 확정"}, {"end": 10000}])
def test_invalid_evidence_rejected(overrides):
    with pytest.raises(ValueError):
        validate_evidence(article(), claim(**overrides))


def test_article_hash_rejected():
    with pytest.raises(ValidationError):
        article(text_sha256="0" * 64)


def test_naive_timestamp_rejected():
    with pytest.raises(ValidationError):
        article(published_at="2026-11-18T09:00:00")


def test_archive_roundtrip_and_dedup(tmp_path):
    raw = b"<html>raw response</html>"
    digest = write_blob(tmp_path, raw)
    assert read_blob(tmp_path, digest) == raw
    assert write_blob(tmp_path, raw) == digest
    assert len(list(tmp_path.rglob("*.gz"))) == 1
    assert not list(tmp_path.rglob("*.partial"))


def test_archive_corruption_rejected_without_overwrite(tmp_path):
    digest = write_blob(tmp_path, TEXT.encode())
    path = next(tmp_path.rglob("*.gz"))
    changed = gzip.compress(b"tampered")
    path.write_bytes(changed)
    with pytest.raises(ValueError, match="hash mismatch"):
        write_blob(tmp_path, TEXT.encode())
    assert path.read_bytes() == changed


def test_archive_digest_cannot_escape_root(tmp_path):
    with pytest.raises(ValueError):
        read_blob(tmp_path, "../outside")
