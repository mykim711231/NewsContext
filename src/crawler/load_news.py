# ==========================================
# 1. 필요한 도구(라이브러리) 불러오기
# ==========================================
import sys
import argparse    # 터미널에서 명령어 인자(옵션)를 쉽게 받기 위한 도구
import re          # 정규식: 텍스트에서 특정 패턴(예: 기사 번호)을 찾기 위한 도구
import time       # 시간 관련 기능 (크롤링 속도 조절용)
from urllib.parse import urlparse, urlunparse # URL을 정리하고 가공하기 위한 도구

import requests    # 인터넷에서 웹페이지 데이터를 가져오기 위한 가장 대표적인 도구
from bs4 import BeautifulSoup # HTML 문서를 쉽게 분석하고 원하는 태그를 찾기 위한 도구
from requests.exceptions import RequestException # 인터넷 요청 중 발생하는 오류를 처리하기 위한 도구

from pathlib import Path # 파일 및 폴더 경로를 운영체제에 상관없이 안전하게 다루기 위한 도구


# ==========================================
# 2. 프로젝트 경로 및 기본 설정값 정의
# ==========================================
# 이 파일(load_news.py)이 있는 위치로부터 상위 폴더를 추적하여 프로젝트 최상위 폴더(MiniPrj)를 찾습니다.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

import psycopg  # noqa: E402
from src.db import postgres  # noqa: E402  뉴스 기사가 저장될 PostgreSQL 접속 모듈

# 네이버 차단을 방지하기 위한 요청 간 대기 시간 (초 단위)
REQUEST_DELAY = 2.0

# 명령어로 별도 지정하지 않았을 때 사용할 기본값들
DEFAULT_OID = "015"             # 기본 언론사 코드 (예: 015=한국경제)
DEFAULT_BASE_DATE = "20261020"  # 기본 수집 날짜 (YYYYMMDD 형식)
DEFAULT_MAX_PAGES = 0           # 최대 수집 페이지 수 (0이면 기사가 없을 때까지 무한 수집)


# ==========================================
# 3. 크롤링에 사용할 상수(고정값) 정의
# ==========================================
# 네이버 뉴스 목록 페이지 URL 구조 (oid: 언론사코드, date: 날짜, page: 페이지번호)
LIST_URL = (
    "https://news.naver.com/main/list.naver"
    "?mode=LPOD&mid=sec&oid={oid}&date={base_date}&page={page}"
)
# 기사 URL에서 언론사 코드와 기사 고유 번호를 추출하기 위한 정규식 패턴
# 예: "/mnews/article/015/12345678" -> 그룹1: "015", 그룹2: "12345678"
ARTICLE_PATH_RE = re.compile(r"/mnews/article/(\d+)/(\d+)")

# 크롤링을 즉시 중단해야 하는 치명적인 HTTP 오류 코드들
# 403: 접근 거부, 429: 너무 많은 요청(차단), 503: 서비스 사용 불가
STOP_HTTP_STATUSES = {403, 429, 503}
# 신규 기사가 없는 페이지가 이 횟수만큼 연속되면 그날 수집을 종료 (일부만 저장된 날짜를 이어받기 위해 1이 아님)
STALE_PAGE_LIMIT = 3


# ==========================================
# 4. 네이버 차단을 방지하는 지능형 요청 클라이언트
# ==========================================
class RateLimitedClient:
    """
    단순히 time.sleep()을 쓰는 것보다 정교하게 요청 간격을 조절하는 클래스입니다.
    서버 응답이 늦어지더라도 정확히 설정된 지연 시간(delay)을 보장하여 
    네이버의 자동 수집 차단 봇(Block)을 피하는 것이 목적입니다.
    """
    def __init__(self, delay: float = REQUEST_DELAY, timeout: int = 20) -> None:
        self.delay = max(0.0, delay)
        self.timeout = timeout
        self.session = requests.Session() # 여러 요청을 보낼 때 연결을 재사용하여 속도 향상
        self.last_request_at = 0.0        # 마지막 요청 시간을 기록
        
        # 네이버가 일반적인 브라우저 요청이라고 믿도록 가짜 사용자 정보(User-Agent)를 설정
        self.session.headers.update(
            {"User-Agent": "MiniPrjEconomicNewsCollector/1.0"}
        )

    def get(self, url: str) -> requests.Response:
        # 이전 요청 이후로 충분한 시간이 지났는지 확인
        elapsed = time.monotonic() - self.last_request_at
        if self.last_request_at and elapsed < self.delay:
            time.sleep(self.delay - elapsed) # 부족하면 남은 시간만큼 대기

        # 실제 웹페이지 요청
        response = self.session.get(url, timeout=self.timeout)
        self.last_request_at = time.monotonic() # 요청 성공 시 현재 시간 기록
        response.raise_for_status() # 오류(404, 500 등)가 발생하면 예외를 일으킴
        return response


# ==========================================
# 5. URL 및 HTML 데이터 정제 함수들
# ==========================================
def normalize_article_url(url: str) -> str:
    """기사 URL에서 불필요한 쿼리 문자열(?...)이나 앵커(#)를 제거하여 깔끔한 URL로 만듭니다."""
    parsed = urlparse(url.strip())
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def extract_article_links(html: str) -> list[dict[str, str]]:
    """
    웹페이지 HTML에서 뉴스 기사의 제목과 링크를 추출합니다.
    네이버의 HTML 구조가 바뀌어도 최대한 동작하도록 2단계로 검색합니다.
    """
    soup = BeautifulSoup(html, "html.parser")

    # 1차: 네이버 뉴스 목록의 일반적인 헤드라인 영역 검색
    anchors = soup.select("ul.type06_headline a[href*='/mnews/article/']")
    # 2차: 1차 실패 시, 조금 더 넓게 기사 링크가 포함된 모든 'a' 태그 검색 (안전장치)
    if not anchors:
        anchors = soup.select("a[href*='/mnews/article/']")

    results: list[dict[str, str]] = []
    seen_urls: set[str] = set() # 같은 페이지 내 중복 링크 제거용

    for anchor in anchors:
        raw_url = anchor.get("href", "").strip()
        if not raw_url:
            continue

        # 정규식을 사용해 URL에서 언론사 코드와 기사 번호가 맞는지 확인
        match = ARTICLE_PATH_RE.search(raw_url)
        if not match:
            continue

        article_url = normalize_article_url(raw_url)
        if article_url in seen_urls: # 이미 처리한 링크라면 건너뜀
            continue
        seen_urls.add(article_url)

        # 기사 제목 추출 (텍스트가 없으면 이미지 alt 텍스트 사용)
        title = anchor.get_text(" ", strip=True)
        if not title:
            image = anchor.find("img")
            if image:
                title = (image.get("alt") or "").strip()

        if title:
            results.append({
                "oid": match.group(1),          # 언론사 코드
                "article_id": match.group(2),   # 기사 고유 번호
                "article_url": article_url,     # 정리된 기사 URL
                "title": title,                 # 기사 제목
            })

    return results


def fetch_article_content(client: RateLimitedClient, article_url: str) -> str:
    """
    실제 기사 페이지에 접속하여 본문 텍스트만 깔끔하게 추출합니다.
    광고, 스크립트, 불필요한 버튼 등은 제거합니다.
    """
    response = client.get(article_url)
    # 인코딩이 깨지지 않도록 자동 감지된 인코딩 방식 적용
    response.encoding = response.apparent_encoding or response.encoding
    soup = BeautifulSoup(response.text, "html.parser")

    # 네이버 뉴스 본문이 위치한 영역 찾기. 기사 화면 구조가 두 가지라 순서대로 시도합니다.
    #  - 기존 구조: <article id="dic_area">
    #  - 신규 구조: <article id="comp_news_article"><div class="_article_content">
    body = None
    for selector in ("#dic_area", "#comp_news_article ._article_content", "#comp_news_article", "._article_content"):
        body = soup.select_one(selector)
        if body is not None:
            break
    if body is None:
        return ""

    # 본문 내에서 불필요한 요소(자바스크립트, 스타일, 광고, 자동요약 등)를 삭제
    for unwanted in body.select("script, style, iframe, button, .media_end_head_autosummary"):
        unwanted.decompose()

    # 남은 순수 텍스트만 줄바꿈(\n)을 유지하며 추출
    return body.get_text(separator="\n", strip=True)


# ==========================================
# 6. 데이터베이스(DB) 처리 함수들
# ==========================================
def article_is_complete(conn: psycopg.Connection, oid: str, article_id: str) -> bool:
    """
    해당 기사가 이미 데이터베이스에 본문(content)과 함께 완벽하게 저장되어 있는지 확인합니다.
    저장되어 있다면 True를 반환하여 불필요한 재수집을 막습니다.
    """
    row = conn.execute(
        """
        SELECT 1 FROM articles
        WHERE oid = %s AND article_id = %s AND char_length(btrim(content)) > 0
        """,
        (oid, article_id),
    ).fetchone()
    return row is not None


def save_article(
    conn: psycopg.Connection, *, oid: str, base_date: str, page: int,
    article_id: str, article_url: str, title: str, content: str,
) -> bool:
    """
    수집한 기사 정보를 데이터베이스에 저장합니다.
    'ON CONFLICT DO NOTHING'으로 기본키·URL 중복만 건너뛰며,
    값이 길어 잘리는 등 다른 오류는 그대로 예외로 드러납니다.
    """
    if not content.strip(): # 본문이 비어있으면 저장하지 않음
        return False

    cursor = conn.execute(
        """
        INSERT INTO articles
            (oid, base_date, page, article_id, article_url, title, content)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT DO NOTHING
        """,
        (oid, base_date, page, article_id, article_url, title, content),
    )
    conn.commit() # 기사 한 건마다 확정 (중간에 중단되어도 저장분 보존)
    return cursor.rowcount == 1 # 실제로 새로운 행이 삽입되었으면 True 반환


# ==========================================
# 7. 핵심 수집 로직 (메인 엔진)
# ==========================================
def collect_news(
    oid: str, base_date: str, request_delay: float = REQUEST_DELAY, max_pages: int = DEFAULT_MAX_PAGES,
) -> None:
    """명령어로 받은 설정값을 바탕으로 실제 뉴스 수집을 수행하는 메인 함수입니다."""
    
    # 1. 입력값 검증 (잘못된 형식이 들어오면 미리 차단)
    if not re.fullmatch(r"\d{3}", oid):
        raise ValueError("언론사 코드(oid)는 3자리 숫자여야 합니다. (예: 015)")
    if not re.fullmatch(r"\d{8}", base_date):
        raise ValueError("날짜(base_date)는 YYYYMMDD 형식이어야 합니다. (예: 20261020)")
    if request_delay < 0 or max_pages < 0:
        raise ValueError("지연 시간과 최대 페이지 수는 0 이상이어야 합니다.")

    # 2. (PostgreSQL 접속과 articles 테이블 존재 여부는 아래 연결 단계에서 확인)

    # 3. 수집 준비
    client = RateLimitedClient(delay=request_delay)
    list_pages_seen = 0  # 처리한 목록 페이지 수
    inserted = 0         # 새로 저장한 기사 수
    skipped = 0          # 이미 있어서 건너뛴 기사 수
    failed = False       # 치명적 오류로 중단되었는지 여부

    print(f"📁 DB: {postgres.describe()}")
    print(f"🎯 수집 목표: 언론사 코드={oid}, 날짜={base_date}, 요청 대기={request_delay}초")

    try:
        # PostgreSQL 연결
        with postgres.connect() as conn:
            try:
                conn.execute("SELECT 1 FROM articles LIMIT 1")
                conn.rollback()  # 확인용 조회의 트랜잭션을 끝낸다
            except postgres.Error as exc:
                raise RuntimeError(
                    f"articles 테이블을 사용할 수 없습니다: {exc}\n"
                    "먼저 테이블 생성 스크립트를 실행해주세요: python -m src.db.create_tables"
                ) from exc

            page = 1
            stale_pages = 0
            while True:
                # 사용자가 지정한 최대 페이지 수에 도달하면 종료
                if max_pages and page > max_pages:
                    print(f"✅ 설정된 최대 페이지 수({max_pages}페이지)에 도달하여 종료합니다.")
                    break

                list_url = LIST_URL.format(oid=oid, base_date=base_date, page=page)
                print(f"\n[목록 요청] {page}페이지 -> {list_url}")

                # 웹페이지 목록 가져오기
                try:
                    response = client.get(list_url)
                except RequestException as exc:
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    print(f"❌ [중단] 목록 요청 실패: {exc}")
                    if status in STOP_HTTP_STATUSES:
                        print("🚫 네이버의 접근 차단 또는 과부하 응답입니다. 수집을 중단합니다.")
                    failed = True
                    break

                # HTML에서 기사 링크 추출
                links = extract_article_links(response.text)
                if not links:
                    print(f"✅ [중단] {page}페이지에서 더 이상 기사 링크를 찾을 수 없습니다.")
                    break

                list_pages_seen += 1
                print(f"📄 [처리] {page}페이지에서 {len(links)}개의 기사 링크를 발견했습니다.")

                # ★ [핵심] 무한 루프 방지를 위한 '현재 페이지 신규 저장 카운터' 초기화
                new_articles_on_this_page = 0

                # 발견된 각 기사 링크를 순회하며 본문 수집 및 저장
                for item in links:
                    # 사용자가 요청한 언론사 코드의 기사만 처리
                    if item["oid"] != oid:
                        continue

                    article_id = item["article_id"]
                    
                    # 이미 완벽하게 저장된 기사라면 건너뜀
                    if article_is_complete(conn, oid, article_id):
                        skipped += 1
                        print(f"  ⏭️ [건너뜀] 이미 저장됨: {article_id}")
                        continue

                    # 기사 본문 가져오기
                    try:
                        content = fetch_article_content(client, item["article_url"])
                    except RequestException as exc:
                        status = getattr(getattr(exc, "response", None), "status_code", None)
                        print(f"  ❌ [중단] 기사 본문 요청 실패 ({article_id}): {exc}")
                        if status in STOP_HTTP_STATUSES:
                            print("🚫 네이버의 접근 차단 또는 과부하 응답입니다. 수집을 중단합니다.")
                        failed = True
                        break

                    if not content.strip():
                        print(f"  ⚠️ [나중에 재시도] 본문이 비어있습니다: {article_id}")
                        continue

                    # 데이터베이스에 저장 시도
                    did_insert = save_article(
                        conn, oid=oid, base_date=base_date, page=page,
                        article_id=article_id, article_url=item["article_url"],
                        title=item["title"], content=content,
                    )
                    
                    if did_insert:
                        inserted += 1
                        new_articles_on_this_page += 1 # ★ 신규 저장 시 카운트 증가
                        print(f"  💾 [저장완료] {article_id}: {item['title']}")
                    else:
                        skipped += 1
                        print(f"  ⏭️ [건너뜀] 저장되지 않음: {article_id}")

                # ★ [핵심 로직] 링크는 존재했지만, 신규로 저장된 기사가 하나도 없다면 종료
                # (네이버가 마지막 페이지를 계속 반복해서 보여줄 때 무한 루프에 빠지는 것을 방지)
                if len(links) > 0 and new_articles_on_this_page == 0:
                    stale_pages += 1
                    if stale_pages >= STALE_PAGE_LIMIT:
                        print(f"✅ [중단] {page}페이지까지 {stale_pages}페이지 연속 새로운 기사가 없습니다. (모두 기존 기사이므로 수집을 종료합니다)")
                        break
                else:
                    stale_pages = 0

                if failed:
                    break

                # 다음 페이지로 이동 (네이버 페이지네이션은 1, 2, 3... 순으로 증가시킴)
                page += 1

    finally:
        # 프로그램이 정상 종료되든 오류로 중단되든, 네트워크 연결은 반드시 정리
        client.session.close()

    # 4. 최종 수집 결과 요약 출력
    print("\n" + "="*40)
    print("📊 수집 결과 요약")
    print("="*40)
    print(f"처리한 목록 페이지 수 : {list_pages_seen}개")
    print(f"새로 저장된 기사 수   : {inserted}개")
    print(f"건너뛴 기존 기사 수   : {skipped}개")
    print(f"오류로 중단 여부      : {'예' if failed else '아니오'}")
    print("💡 참고: 중단되더라도 그 이전에 저장된 데이터는 데이터베이스에 안전하게 남아있습니다.")


# ==========================================
# 8. 터미널 명령어 인자 파싱 및 실행 진입점
# ==========================================
def parse_args() -> argparse.Namespace:
    """터미널에서 입력받은 명령어 옵션을 해석하는 함수입니다."""
    parser = argparse.ArgumentParser(description="네이버 경제 뉴스 기사를 수집하여 PostgreSQL에 저장합니다.")
    parser.add_argument("--oid", default=DEFAULT_OID, help="언론사 코드 (예: 015)")
    parser.add_argument("--base-date", default=DEFAULT_BASE_DATE, help="수집 날짜 (YYYYMMDD 형식, 예: 20261020)")
    parser.add_argument("--delay", type=float, default=REQUEST_DELAY, help=f"요청 간 대기 시간(초) (기본값: {REQUEST_DELAY})")
    parser.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES, help="최대 수집 페이지 수 (0이면 기사가 없을 때까지)")
    return parser.parse_args()


# 이 스크립트가 직접 실행될 때만 아래 코드가 동작합니다.
if __name__ == "__main__":
    args = parse_args() # 터미널 입력값 읽기
    
    # 수집 메인 함수 실행
    collect_news(
        oid=args.oid,
        base_date=args.base_date,
        request_delay=args.delay,
        max_pages=args.max_pages,
    )