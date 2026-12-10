"""온톨로지 제안·검사·수정·검토 카드 시제품. DB 쓰기·승인·KG 구축은 하지 않는다.

- `article_excerpts`: 기사 원문을 220자 조각으로 나눠 excerpt_id를 붙인다(근거 후보).
- `validate_proposal`: 타입·관계 참조와 excerpt_id 존재만 검사한다(의미 판정은 하지 않음).
- `run_loop`: 후보 생성→검사→필요 시 수정을 제한 횟수로 반복한다.
- `render_cards`: 사람/검증자가 읽을 검토 카드를 만든다.
"""
import copy
import json
from pathlib import Path
from typing import Callable, Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from newscontext.com.contracts import sha256
from newscontext.review_contracts import ReviewDecision, review_request, review_update, strip_interrupts


class Model(BaseModel):
    """온톨로지 후보의 공통 형식. 입력: 하위 클래스 정의 필드. 출력: 추가 필드를 거부하는 Pydantic 객체."""
    model_config = ConfigDict(extra="forbid")


EXCERPT_LIMIT = 220


def article_excerpts(source_id: str, content: str) -> list[dict]:
    """원문을 고정 길이 구간으로 나누고 선택 가능한 excerpt_id를 부여한다.

    입력: source_id 기사 키, content 정규화 원문. 출력: [{"excerpt_id", "text"}] 목록.
    ID는 source_id·구간 위치·문구로 계산한 안정 해시이며 모델은 문구를 복사하지 않고 ID만 선택한다."""
    result = []
    for index in range(0, len(content), EXCERPT_LIMIT):
        text = content[index:index + EXCERPT_LIMIT]
        if text:
            result.append({"excerpt_id": sha256(f"{source_id}:{index}:{text}".encode())[:12], "text": text})
    return result


class Example(Model):
    """정의에 첨부할 원문 사례.

    입력: excerpt_id 프로그램이 부여한 원문 구간 ID.
    출력: 검토용 사례 객체. excerpt_id가 기사와 원문을 전역으로 결정하므로 source_id는 받지 않는다."""
    excerpt_id: str = Field(min_length=1)


class TypeDefinition(Model):
    """온톨로지 타입 후보.

    입력: name 이름, meaning 의미, extract_when 기본 구축/질문 시점, examples 원문 사례.
    출력: 형식을 검사한 타입 정의. 승인된 타입은 아니다."""
    name: str = Field(min_length=1)
    meaning: str = Field(min_length=1)
    extract_when: Literal["base", "question"]
    examples: list[Example] = Field(min_length=1, max_length=3)


class RelationDefinition(Model):
    """온톨로지 관계 후보.

    입력: name/meaning 이름·의미, source_type/target_type 양 끝 타입, examples 원문 사례.
    출력: 형식을 검사한 관계 정의. 타입 참조·인용 일치는 별도로 검사한다."""
    name: str = Field(min_length=1)
    meaning: str = Field(min_length=1)
    source_type: str
    target_type: str
    examples: list[Example] = Field(min_length=1, max_length=3)


class OntologyProposal(Model):
    """최소 온톨로지 제안 묶음.

    입력: rationale 제안 이유, types/relations 정의, supported_questions 지원 질문, limitations 한계.
    출력: 개수·형식을 검사한 후보 객체. 의미 검증·승인은 포함하지 않는다."""
    rationale: str = Field(min_length=1)
    types: list[TypeDefinition] = Field(min_length=1, max_length=8)
    relations: list[RelationDefinition] = Field(max_length=12)
    supported_questions: list[str] = Field(min_length=1, max_length=5)
    limitations: list[str] = Field(min_length=1)


def load_inputs(root: Path) -> tuple[dict, dict[str, dict]]:
    """고정 표본 manifest와 기사 파일을 읽고 대조한다.

    입력: root manifest.json/articles.private.json이 있는 폴더.
    출력: (manifest 사전, oid/article_id→기사 사전). 파일/본문 해시·구성원 불일치는 ValueError다."""
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    raw = (root / "articles.private.json").read_bytes()
    if sha256(raw) != manifest["private_articles_file_sha256"]:
        raise ValueError("input file hash mismatch")
    rows = json.loads(raw)
    articles = {r["oid"] + "/" + r["article_id"]: r for r in rows}
    if len(rows) != len(articles) or len(rows) != len(manifest["articles"]):
        raise ValueError("duplicate or missing input articles")
    expected_ids = set()
    for item in manifest["articles"]:
        key = item["oid"] + "/" + item["article_id"]
        expected_ids.add(key)
        article = articles.get(key)
        if article is None or sha256(article["content"].encode()) != item["content_sha256"]:
            raise ValueError("article content hash mismatch")
    if expected_ids != set(articles):
        raise ValueError("manifest source membership mismatch")
    return manifest, articles


def validate_proposal(proposal: OntologyProposal, articles: dict[str, dict]) -> list[str]:
    """정의 중복·관계 타입 참조·인용 출처와 문구를 확인한다.

    입력: proposal 후보 객체, articles 기사 키→원문 사전. 출력: 중복 제거한 정렬 오류 문자열 목록.
    빈 목록도 의미 정확성·반례 충분성·사람 승인을 뜻하지 않는다."""
    errors = []
    excerpt_ids = {e["excerpt_id"] for key, a in articles.items() for e in article_excerpts(key, a["content"])}
    names = [t.name for t in proposal.types]
    if len(names) != len(set(names)):
        errors.append("duplicate type name")
    relations = [r.name for r in proposal.relations]
    if len(relations) != len(set(relations)):
        errors.append("duplicate relation name")
    for relation in proposal.relations:
        if relation.source_type not in names or relation.target_type not in names:
            errors.append(f"unknown relation endpoint: {relation.name}")
    for definition in [*proposal.types, *proposal.relations]:
        for example in definition.examples:
            if example.excerpt_id not in excerpt_ids:
                errors.append(f"unknown excerpt: {definition.name}/{example.excerpt_id}")
    return sorted(set(errors))


def prune_examples(proposal: dict, remove: set[str]) -> tuple[dict, list[str]]:
    """검증 실패로 지목된 excerpt 예시를 제거하고 예시가 빈 정의는 버린다.

    입력: proposal 후보 사전, remove 제거할 excerpt_id 집합.
    출력: (정규화한 사본, 실제 제거한 excerpt_id 정렬 목록).
    excerpt_id 일치만 결정적으로 처리하며 의미 판정·새 예시 생성은 하지 않는다."""
    if not isinstance(proposal, dict):
        return {}, []
    result = copy.deepcopy(proposal)
    removed: list[str] = []
    for key in ("types", "relations"):
        kept = []
        for definition in result.get(key, []) or []:
            remaining = []
            for example in definition.get("examples", []) or []:
                if example.get("excerpt_id") in remove:
                    removed.append(example["excerpt_id"])
                else:
                    remaining.append(example)
            if remaining:
                definition["examples"] = remaining
                kept.append(definition)
        result[key] = kept
    return result, sorted(set(removed))


class PilotState(TypedDict):
    """온톨로지 제안 반복 상태.

    입력: attempt 시도 수, proposal 후보, errors 오류, history 검사 이력, status 실행 상태.
    출력: LangGraph 노드가 주고받는 직렬화 가능한 사전."""
    attempt: int
    proposal: dict | None
    errors: list[str]
    history: list[dict]
    status: str
    review: dict | None


def run_loop(generate: Callable[[dict | None, list[str]], dict], articles: dict[str, dict],
             max_attempts: int = 3, initial_state: PilotState | None = None, *,
             checkpointer=None, thread_id: str | None = None, review: bool = False,
             resume: dict | None = None) -> PilotState:
    """제안→검사→필요한 수정을 제한된 횟수로 실행한다.

    입력: generate(이전 후보, 오류→새 후보) 함수, articles 원문 사전,
        max_attempts 최초 포함 상한(1~5), initial_state 이전 상태(선택),
        checkpointer LangGraph 체크포인터(없으면 InMemorySaver), thread_id 체크포인트 키,
        review가 참이면 검토 대기 상태에서 interrupt로 사람 결정을 기다린다,
        resume 검토 결정 사전(있으면 Command(resume=...)로 재개한다).
    출력: 종료 PilotState. 검토가 켜져 있으면 interrupt payload를 review_request에 담는다.
    상한 위반·재개 인자 누락은 ValueError이며 생성 함수 예외는 호출자에게 전달한다."""
    if not 1 <= max_attempts <= 5:
        raise ValueError("attempt limit must be between 1 and 5")
    if initial_state and initial_state["attempt"] >= max_attempts:
        raise ValueError("attempt budget is already exhausted")

    def propose(state):
        """모델 후보를 요청한다. 입력: state 이전 후보·오류. 출력: 다음 시도 수와 후보 변경분. 호출 오류는 전파한다."""
        # 호출 예약은 생성 함수가 담당하고, 정상 반환한 시도 수는 아래에서 갱신한다.
        candidate = generate(state["proposal"], state["errors"])
        return {"attempt": state["attempt"] + 1, "proposal": candidate}

    def check(state):
        """후보를 검사하고 다음 분기를 정한다.

        입력: state 후보·시도·이력. 출력: 오류·상태·누적 이력 변경분. 오류 개수의 감소로 개선 여부를 판단한다."""
        try:
            proposal = OntologyProposal.model_validate(state["proposal"])
            errors = validate_proposal(proposal, articles)
        except ValidationError as exc:
            errors = sorted({f"schema: {e['loc']}: {e['type']}" for e in exc.errors()})
        previous = state["history"][-1]["errors"] if state["history"] else None
        improved = previous is not None and len(errors) < len(previous)
        if not errors:
            status = "awaiting_human_review"
        elif previous is not None and not improved:
            status = "stopped_no_improvement"
        elif state["attempt"] >= max_attempts:
            status = "stopped_attempt_limit"
        elif state["attempt"] >= 3 and not improved:
            status = "stopped_attempt_limit"
        else:
            status = "retry"
        entry = {"attempt": state["attempt"], "errors": errors, "status": status}
        return {"errors": errors, "status": status, "history": [*state["history"], entry]}

    def review_node(state):
        """검토 대기 상태에서 사람 결정을 기다린다.

        입력: state 검사 종료 상태. 출력: review·status 변경분.
        interrupt 앞에는 부수 효과를 두지 않으며 재개 시 이 노드가 처음부터 다시 실행된다."""
        # 재개 값은 response_schema(ReviewDecision)로 검증되어 interrupt() 반환값이 된다.
        decision = interrupt(review_request("ontology", state),
                             response_schema=ReviewDecision)
        return review_update(ReviewDecision.model_validate(decision))

    # HITL은 review=True일 때만 review 노드를 붙인다. 기본 memory 실행은 기존 루프 그대로 둔다.
    hitl = review or resume is not None
    # 그래프 흐름: START → propose → check → (retry: propose | 검토 대기: review | 그 외: END)
    graph = StateGraph(PilotState)
    graph.add_node("propose", propose)
    graph.add_node("check", check)
    graph.add_edge(START, "propose")
    graph.add_edge("propose", "check")
    if hitl:
        graph.add_node("review", review_node)
        # 검토 대기일 때만 사람 입력 노드로 보내고, retry는 같은 생성 루프로 되돌린다.
        graph.add_conditional_edges(
            "check",
            lambda s: ("review" if s["status"] == "awaiting_human_review"
                       else "propose" if s["status"] == "retry" else "done"),
            {"review": "review", "propose": "propose", "done": END})
        graph.add_edge("review", END)
    else:
        # memory 모드는 기존처럼 interrupt 없이 검사 결과만 상태로 남긴다.
        graph.add_conditional_edges("check", lambda s: "propose" if s["status"] == "retry" else END)
    initial = initial_state or {"attempt": 0, "proposal": None, "errors": [],
                                "history": [], "status": "starting", "review": None}
    # thread_id는 checkpointer의 스레드 키다. resume은 같은 thread_id에서만 동작한다.
    # recursion_limit은 retry 루프가 무한히 돌지 않게 막는 상한이다.
    config = {"configurable": {"thread_id": thread_id or "ontology-pilot"}, "recursion_limit": 16}
    # checkpointer가 매 super-step 상태를 저장하므로 interrupt 이후 다른 프로세스에서도 재개할 수 있다.
    compiled = graph.compile(checkpointer=checkpointer or InMemorySaver())
    if resume is not None:
        if not thread_id:
            raise ValueError("resume requires thread_id")
        # Command(resume=...)만 재개 입력으로 쓴다. review 노드가 이 값을 interrupt() 반환값으로 받는다.
        state = compiled.invoke(Command(resume=resume), config)
    else:
        state = compiled.invoke(initial, config)
    return strip_interrupts(state)


def render_cards(result: dict, articles: dict[str, dict]) -> str:
    """사람 검토에 필요한 후보·근거·오류·한계를 Markdown으로 구성한다.

    입력: result 실행 결과, articles 기사 사전. 출력: 검토 카드 문자열.
    인용 불일치도 표시하며 다른 출처를 자동 교체하거나 승인·KG 적재를 수행하지 않는다."""
    lines = ["# 최소 온톨로지 후보 검토", "", f"실행 상태: {result['status']}",
             f"생성 시도: {result['attempt']}", "",
             "자동 검사는 구조·타입 참조·원문 excerpt 일치만 확인합니다.",
             "의미 지지·반례 충분성은 미검증이며 사람 승인 전입니다. 베이스 KG에 적재하지 않았습니다.", ""]
    if result["errors"]:
        lines.extend(["## 미해결 검사 오류", *[f"- {e}" for e in result["errors"]], ""])
    try:
        proposal = OntologyProposal.model_validate(result["proposal"])
    except ValidationError:
        return "\n".join(lines)
    excerpts = {}
    for key, article in articles.items():
        for item in article_excerpts(key, article["content"]):
            excerpts[item["excerpt_id"]] = (key, item["text"])
    lines.extend(["## 제안 이유", proposal.rationale, "", "## 미확인·한계",
                  *[f"- {item}" for item in proposal.limitations], ""])
    for definition in [*proposal.types, *proposal.relations]:
        lines.extend([f"## 판단 대상: {definition.name}", "", definition.meaning,
                      "", "변경 전: 이번 실험의 초기 제안으로 승인된 기존안 없음."])
        if isinstance(definition, TypeDefinition):
            lines.append(f"추출 시점 제안: {definition.extract_when}")
        else:
            lines.append(f"관계: {definition.source_type} → {definition.target_type}")
        for example in definition.examples:
            found = excerpts.get(example.excerpt_id)
            if found is None:
                lines.extend(["", "**원문 검증 실패 — 이 예시는 근거로 사용할 수 없음**",
                              f"AI가 지정한 excerpt_id: {example.excerpt_id}"])
                continue
            source_id, text = found
            a = articles[source_id]
            start = a["content"].index(text)
            context = a["content"][max(0, start - 100):start + len(text) + 100]
            lines.extend(["", f"출처: {source_id}, 목록 날짜 {a['base_date']}",
                          f"원문: {a['article_url']}", f"문구: {text}", f"앞뒤 문맥: {context}",
                          f"위치: [{start}, {start + len(text)}) (excerpt 구간)",
                          f"원문 SHA-256: {sha256(a['content'].encode())}"])
        check_note = ("실행 전체에 미해결 오류가 있으므로 승인/적재 차단. 위 검사 결과 확인."
                      if result["errors"] else "타입 참조·예시 원문 일치 통과. 의미 정확성은 미판정.")
        lines.extend(["", "자동 검사: " + check_note,
                      "확인 질문: 이 정의가 원문 의미를 보존하며 기존 정의와 불필요하게 겹치지 않는가?",
                      "반례 점검: 발언/시행, 예정/발생, 한국/일본, 상호/품목별 관세를 혼동하지 않는가?",
                      "영향: 승인 이후 추출 계약의 후보. 현재 DB·기존 보고서 변경 없음.",
                      "판단: [ ] 승인  [ ] 거절  [ ] 보류 — 이유:", ""])
    return "\n".join(lines)
