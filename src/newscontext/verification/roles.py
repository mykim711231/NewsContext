"""역할별 LLM 검증 호출자. 모델 호출·예산·기록만 담당하고 판정 집계는 하지 않는다."""
import json
import time
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import tracing_context

from newscontext.verification.arbiter import ROLE_GUIDANCE
from newscontext.com.contracts import sha256
from newscontext.com.llm import invoke_model
from newscontext.verification.contracts import ROLE_CHECKS, CheckResult, RoleDraft, TargetKind


class RoleCallers:
    """검증 역할별 모델 호출을 예산 안에서 수행하고 초안을 돌려준다.

    입력: 생성자에 모델·모델 ID·대상 종류·출력 경로·구조화 출력 설정·상한을 전달한다.
    출력: (역할, 요청)→RoleReport 필드 사전. 같은 모델을 쓰면 self_check=True로 기록한다.
    호출 실패·예산 초과는 예외 대신 UNKNOWN 판정으로 닫힌다(fail-closed)."""

    def __init__(self, model, *, model_id: str, target_kind: TargetKind, output: Path,
                 structured: bool = False, structured_method: str | None = None,
                 self_check: bool = True, max_calls: int | None = None,
                 token_budget: int = 200_000, output_tokens: int = 1200,
                 journal_name: str = "verification-calls.json",
                 seconds: int = 180, clock=time.monotonic):
        """검증 호출 환경과 예산을 준비한다.

        입력: model 채팅 모델, model_id 기록용 모델 ID, target_kind ontology/report,
            output 기존 실행 폴더, structured 구조화 출력 사용 여부, structured_method 공급자 방식,
            self_check 생성과 같은 모델인지, max_calls 최대 역할 호출 수(기본 역할 수),
            token_budget 예약 총량, output_tokens 호출당 출력 상한, seconds 요청 시작 허용 초,
            clock 주입 시계. 출력: 없음. 시간 제한은 호출 전 게이트다."""
        self.model, self.model_id, self.target_kind, self.output = model, model_id, target_kind, output
        self.roles = ROLE_CHECKS[target_kind]
        self.structured, self.structured_method = structured, structured_method
        self.self_check = self_check
        self.max_calls = max_calls if max_calls is not None else len(self.roles)
        self.token_budget, self.output_tokens = token_budget, output_tokens
        self.journal_name = journal_name
        self.clock, self.deadline = clock, clock() + seconds
        self.seconds, self._started = seconds, False
        self.journal, self.reserved = [], 0

    def __call__(self, role: str, request: dict) -> dict:
        """역할 하나를 호출해 checks·findings 초안을 만든다.

        입력: role 역할 이름, request verification_request가 만든 요청 사전.
        출력: RoleReport 필드 사전. 예산 초과·호출/파싱 실패는 UNKNOWN으로 닫는다."""
        # 모든 역할 caller가 같은 시점에 만들어지므로, 시간 예산은 실제 첫 호출부터 시작한다.
        if not self._started:
            self.deadline = self.clock() + self.seconds
            self._started = True
        assigned = self.roles.get(role, ())
        system = self._system_prompt(role, assigned)
        body = json.dumps({"role": role, "assigned_checks": list(assigned),
                           "request": request, "output_schema": RoleDraft.model_json_schema()},
                          ensure_ascii=False, separators=(",", ":"))
        prompt_hash = sha256((system + body).encode())
        # 토큰 상한 추정은 문자 수를 쓴다. UTF-8 바이트는 한글에서 약 3배 과대평가된다.
        reservation = len(system + body) + self.output_tokens + 2048
        if (len(self.journal) >= self.max_calls or self.reserved + reservation > self.token_budget
                or self.clock() >= self.deadline):
            return self._failure(role, assigned, prompt_hash, "verification call budget exhausted")
        self.reserved += reservation
        number = len(self.journal) + 1
        entry = dict(call=number, role=role, status="reserved", reservation=reservation,
                     prompt_hash=prompt_hash, model_id=self.model_id,
                     blind_context=True, self_check=self.self_check)
        self.journal.append(entry)
        self.save()
        started = self.clock()
        use_schema = RoleDraft if self.structured else None

        def retry_empty():
            """빈 checks 출력을 한 번 더 요청한다. 입력: 없음(closure). 출력: RoleDraft|None."""
            return self._retry_empty(role, assigned, request, system)

        try:
            with tracing_context(enabled=False):
                text, parsed, parsing_error, usage = invoke_model(
                    self.model, [SystemMessage(system), HumanMessage(body)], use_schema,
                    self.structured_method)
            entry.update(status="received", seconds=round(self.clock() - started, 3), usage=usage)
            if parsing_error is not None:
                entry["structured_error"] = type(parsing_error).__name__
                return self._failure(role, assigned, prompt_hash, "structured output failed")
            if use_schema is not None:
                draft = RoleDraft.model_validate(parsed if isinstance(parsed, dict) else {})
            else:
                draft = RoleDraft.model_validate(self._parse_text(text))
            return self._finish(role, assigned, draft, prompt_hash, retry=retry_empty)
        except Exception as exc:
            entry.update(status="structured_failed", error_type=type(exc).__name__)
            # 공급자 구조화 출력 스키마가 거부되면 같은 프롬프트를 JSON 텍스트로 1회 재시도한다.
            if use_schema is not None:
                try:
                    self.reserved += len(system + body) + self.output_tokens
                    with tracing_context(enabled=False):
                        fallback_text, _, fallback_error, fallback_usage = invoke_model(
                            self.model, [SystemMessage(system), HumanMessage(body)], None, None)
                    entry.update(status="received", structured_fallback=True,
                                 fallback_reservation=len(system + body) + self.output_tokens,
                                 seconds=round(self.clock() - started, 3), usage=fallback_usage)
                    if fallback_error is None:
                        draft = RoleDraft.model_validate(self._parse_text(fallback_text))
                        return self._finish(role, assigned, draft, prompt_hash, retry=retry_empty)
                    entry["parse_status"] = "invalid_json"
                except Exception as fallback_exc:
                    entry["fallback_error_type"] = type(fallback_exc).__name__
            return self._failure(role, assigned, prompt_hash, f"verifier error: {type(exc).__name__}")
        finally:
            self.save()

    def _system_prompt(self, role: str, assigned: tuple[str, ...]) -> str:
        """역할별 시스템 문구를 만든다. 입력: role·assigned. 출력: 검증 지침 문자열."""
        checks = ", ".join(assigned) if assigned else "없음(red_team 소견만)"
        return "\n".join([
            "# 역할",
            f"너는 {role} 검증자다. 생성자의 설명을 믿지 않고 target과 evidence만 본다.",
            "# 규칙",
            ROLE_GUIDANCE.get(role, "담당 검사만 판정한다."),
            f"- 담당 검사: {checks}",
            "- red_team은 checks를 빈 배열로 두고 findings만 낸다." if not assigned
            else "- 담당 검사만 checks에 넣는다.",
            "- 불확실하면 PASS 대신 FAIL 또는 UNKNOWN으로 답한다.",
            "- 근거 없는 PASS를 금지하고 원문 전문을 복사하지 않는다.",
            "- 예시(excerpt) 때문에 FAIL/UNKNOWN이면 evidence에 문제의 excerpt_id(12자리)를 그대로 적는다.",
            "# 출력",
            '{"checks":[{"check_id":"...","verdict":"PASS|FAIL|UNKNOWN",'
            '"evidence":"...","reason":"..."}],"findings":["..."]} JSON 하나만 반환한다.',
        ])

    def _finish(self, role: str, assigned: tuple[str, ...], draft: RoleDraft,
                prompt_hash: str, retry=None) -> dict:
        """검증 초안을 최종 보고로 바꾼다. 담당 검사가 비면 한 번 재요청한다.

        입력: role·assigned·draft·prompt_hash, retry 빈 출력 재요청 함수(선택).
        출력: RoleReport 필드 사전. 재요청도 비면 조용한 통과 대신 검증자 오류 소견으로 남긴다."""
        # 담당 검사가 비면 findings만 있어도 한 번 재요청한다(검사 누락은 invalid).
        if assigned and not draft.checks and retry is not None:
            retried = retry()
            if retried is not None and retried.checks:
                draft = RoleDraft(checks=retried.checks,
                                  findings=tuple(draft.findings) + tuple(retried.findings))
        if assigned and not draft.checks:
            return {"model_id": self.model_id, "prompt_hash": prompt_hash,
                    "blind_context": True, "self_check": self.self_check,
                    "checks": [], "findings": ["verifier error: empty output"]}
        return self._report(role, draft, prompt_hash)

    def _retry_empty(self, role: str, assigned: tuple[str, ...], request: dict,
                     system: str) -> RoleDraft | None:
        """빈 checks 출력에 대해 엄격한 JSON을 한 번 더 요청한다.

        입력: role·assigned·request·system. 출력: 재요청 RoleDraft(파싱/호출 실패는 None).
        재요청은 감사 목적으로 마지막 저널 항목에 표시하며 예산 검사와 별도로 1회만 수행한다."""
        body = json.dumps({
            "role": role, "assigned_checks": list(assigned),
            "instruction": "checks를 절대 비우지 말고 담당 검사를 모두 PASS/FAIL/UNKNOWN으로 판정한다.",
            "request": request, "output_schema": RoleDraft.model_json_schema(),
        }, ensure_ascii=False, separators=(",", ":"))
        try:
            with tracing_context(enabled=False):
                text, _, error, usage = invoke_model(
                    self.model, [SystemMessage(system + "\n- checks를 절대 비우지 않는다."),
                                 HumanMessage(body)], None, None)
        except Exception:
            return None
        if self.journal:
            self.journal[-1]["empty_retry"] = True
            self.journal[-1]["retry_usage"] = usage
        if error is not None:
            return None
        try:
            return RoleDraft.model_validate(self._parse_text(text))
        except Exception:
            return None

    def _report(self, role: str, draft: RoleDraft, prompt_hash: str) -> dict:
        """검증 초안을 RoleReport 필드 사전으로 바꾼다. 입력: role·draft·prompt_hash. 출력: 보고 사전."""
        # red_team은 담당 검사가 없다. 다른 checks를 반환해도 소견만 남긴다.
        assigned = self.roles.get(role, ())
        checks = [] if role == "red_team" else [
            check.model_dump() for check in self._normalize_checks(draft.checks, assigned)]
        return {"model_id": self.model_id, "prompt_hash": prompt_hash,
                "blind_context": True, "self_check": self.self_check,
                "checks": checks, "findings": list(draft.findings)}

    @staticmethod
    def _normalize_checks(checks, assigned: tuple[str, ...]) -> tuple[CheckResult, ...]:
        """행별 suffix가 붙은 검사를 할당 검사 ID로 집계한다.

        입력: checks 모델 검사 목록, assigned 역할의 필수 검사 ID.
        출력: assigned 순서의 CheckResult. 같은 검사는 FAIL > UNKNOWN > PASS로 집계한다.
        알 수 없는 검사 ID는 버리며, 누락 검사는 호출자가 fail-closed로 처리한다."""
        grouped = {check_id: [] for check_id in assigned}
        for check in checks:
            for check_id in assigned:
                if (check.check_id == check_id or check.check_id.startswith(check_id + ":")
                        or check.check_id.startswith(check_id + "_")):
                    grouped[check_id].append(check)
                    break
        normalized = []
        for check_id, items in grouped.items():
            if not items:
                continue
            verdict = ("FAIL" if any(item.verdict == "FAIL" for item in items)
                       else "UNKNOWN" if any(item.verdict == "UNKNOWN" for item in items)
                       else "PASS")
            normalized.append(CheckResult(
                check_id=check_id, verdict=verdict,
                evidence=" | ".join(item.evidence for item in items if item.evidence)[:2000],
                reason=" | ".join(item.reason for item in items if item.reason)[:2000]))
        return tuple(normalized)

    @staticmethod
    def _parse_text(text: str) -> dict:
        """비구조화 응답에서 JSON 객체를 파싱한다. 입력: text. 출력: 사전(실패는 빈 사전).

        코드 펜스나 앞뒤 설명이 있어도 첫 번째 균형 잡힌 JSON 객체를 추출한다."""
        candidate = text.strip()
        if candidate.startswith("```"):
            candidate = "\n".join(candidate.splitlines()[1:-1]).strip()
        try:
            value = json.loads(candidate)
            return value if isinstance(value, dict) else {}
        except json.JSONDecodeError:
            pass
        start = candidate.find("{")
        if start == -1:
            return {}
        depth = 0
        for index in range(start, len(candidate)):
            if candidate[index] == "{":
                depth += 1
            elif candidate[index] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        value = json.loads(candidate[start:index + 1])
                    except json.JSONDecodeError:
                        return {}
                    return value if isinstance(value, dict) else {}
        return {}

    def _failure(self, role: str, assigned: tuple[str, ...], prompt_hash: str, reason: str) -> dict:
        """호출 실패를 UNKNOWN 판정으로 닫는다. 입력: role·assigned·prompt_hash·reason. 출력: 보고 사전."""
        return {"model_id": self.model_id, "prompt_hash": prompt_hash,
                "blind_context": True, "self_check": self.self_check,
                "checks": [{"check_id": check, "verdict": "UNKNOWN", "evidence": "",
                            "reason": reason} for check in assigned],
                "findings": [reason] if role == "red_team" else []}

    def save(self):
        """검증 호출 이력을 저장한다. 입력: 없음(self 상태). 출력: 없음(저널 파일 갱신)."""
        (self.output / self.journal_name).write_text(
            json.dumps(self.journal, ensure_ascii=False, indent=2), encoding="utf-8")
