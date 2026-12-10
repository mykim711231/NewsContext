"""holdout 선별·번들·매니페스트의 오프라인 단위 테스트. DB·네트워크를 쓰지 않는다."""
import json

from newscontext.com.evidence import load_inputs
from newscontext.verification.holdout import (
    article_key, group_articles, load_exclusions, select_articles, selection_digest, write_bundle,
)


def _row(oid, article_id, base_date, title="관세 협상", size=500, char="가"):
    """합성 기사 행을 만든다. 입력: 식별자·날짜·제목·본문 크기. 출력: 기사 사전."""
    return {"oid": oid, "article_id": article_id, "base_date": base_date, "title": title,
            "content": f"{title} {article_id} " + char * size,
            "article_url": f"https://x/{oid}/{article_id}"}


def test_select_filters_window_keywords_exclusions_and_duplicates():
    """입력: 창·키워드·제외·중복이 섞인 행. 출력: 없음. 선별 규칙을 검증한다."""
    rows = [
        _row("009", "1", "20250901", "관세 협상"),
        _row("009", "2", "20250902", "무역 통상"),
        _row("011", "3", "20250903", "한미 수출"),
        _row("015", "4", "20250904", "금리 인상"),
        _row("009", "7", "20250907", "관세 협상"),
        _row("009", "9", "20250701", "관세 협상"),
        _row("009", "6", "20250906", "관세 협상", size=10),
        {**_row("011", "8", "20250908", "관세 협상"), "content": _row("009", "1", "20250901", "관세 협상")["content"]},
    ]
    selected = select_articles(rows, exclude_keys={"009/7"}, start="20250901", end="20250930", limit=10)
    keys = [article_key(item) for item in selected]
    assert set(keys) == {"009/1", "009/2", "011/3"}
    assert len(keys) == len(set(keys))


def test_select_is_deterministic_and_spreads_oids():
    """입력: 같은 시드의 두 호출. 출력: 없음. 순서 안정성과 oid 라운드로빈을 검증한다."""
    rows = [_row("009", str(i), "20250901", "관세") for i in range(5)]
    rows += [_row("011", str(i), "20250901", "관세", char="나") for i in range(5)]
    first = select_articles(rows, exclude_keys=set(), start="20250901", end="20250930", limit=4)
    second = select_articles(rows, exclude_keys=set(), start="20250901", end="20250930", limit=4)
    assert [article_key(item) for item in first] == [article_key(item) for item in second]
    assert {item["oid"] for item in first[:2]} == {"009", "011"}


def test_group_articles_chunks_and_rejects_bad_size():
    """입력: 5건·크기 2. 출력: 없음. 그룹 분할과 범위 검증을 확인한다."""
    items = [{"id": index} for index in range(5)]
    assert [len(group) for group in group_articles(items, 2)] == [2, 2, 1]
    try:
        group_articles(items, 31)
    except ValueError:
        pass
    else:
        raise AssertionError("group_size 31 must fail")


def test_selection_digest_is_order_independent():
    """입력: 같은 해시의 다른 순서. 출력: 없음. 대표 해시의 순서 독립성을 검증한다."""
    first = [{"content_sha256": "a" * 64}, {"content_sha256": "b" * 64}]
    second = list(reversed(first))
    assert selection_digest(first) == selection_digest(second)


def test_write_bundle_is_load_inputs_compatible(tmp_path):
    """입력: 임시 폴더. 출력: 없음. 비공개 번들이 load_inputs 해시 검증을 통과하는지 확인한다."""
    rows = [_row("009", "1", "20250901"), _row("011", "2", "20250902", char="나")]
    selected = select_articles(rows, exclude_keys=set(), start="20250901", end="20250930", limit=2)
    result = write_bundle(tmp_path, selected, window=("20250901", "20250930"),
                          oids=["009", "011"], keywords=("관세",), seed=7)
    manifest, articles = load_inputs(tmp_path)
    assert len(articles) == 2 == result["count"]
    assert manifest["private_articles_file_sha256"] == result["bundle_sha256"]
    assert len(result["bundle_sha256"]) == 64


def test_load_exclusions_reads_pilot_manifests(tmp_path):
    """입력: 기사 키가 있는 매니페스트. 출력: 없음. 제외 키 수집을 검증한다."""
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"articles": [{"oid": "009", "article_id": "1"},
                                             {"oid": "011", "article_id": "2", "x": 1}]}),
                    encoding="utf-8")
    assert load_exclusions([path, tmp_path / "missing.json"]) == {"009/1", "011/2"}
