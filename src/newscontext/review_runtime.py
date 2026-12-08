"""CLI 검토 재개의 공통 검증·기록. 모델 호출·그래프 실행은 하지 않는다."""
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from .contracts import sha256
from .review_contracts import ReviewDecision


def build_decision(decision: str, reviewer: str, note: str = "") -> ReviewDecision:
    """CLI 인자로 검토 결정을 만든다.

    입력: decision approved/rejected/held, reviewer 검토자, note 사유(선택).
    출력: 검증된 ReviewDecision. 형식 오류는 pydantic.ValidationError다."""
    return ReviewDecision(decision=decision, reviewer=reviewer, note=note)


def file_hashes(files: Mapping[str, Path]) -> dict[str, str]:
    """재개 호환성 확인에 쓸 코드 파일 해시를 계산한다.

    입력: files 이름→파일 경로 매핑. 출력: 이름→SHA-256 문자열 사전."""
    return {name: sha256(path.read_bytes()) for name, path in files.items()}


def load_run_record(run_dir: Path) -> dict:
    """실행 폴더의 run.json을 읽는다.

    입력: run_dir 실행 산출물 폴더. 출력: 실행 기록 사전. 파일이 없으면 OSError다."""
    return json.loads((run_dir / "run.json").read_text(encoding="utf-8"))


def verify_resume(record: dict, *, input_hashes: Mapping[str, str],
                  code_hashes: Mapping[str, str]) -> str:
    """재개 가능한 실행 기록인지 확인하고 thread_id를 돌려준다.

    입력: record 실행 기록, input_hashes 입력 해시 기대값, code_hashes 코드 해시 기대값.
    출력: 재개할 thread_id. 영속 체크포인트·검토 대기·입력·코드 불일치는 ValueError다."""
    if record.get("checkpoint") != "postgres":
        raise ValueError("resume requires a postgres checkpoint run")
    thread_id = record.get("thread_id")
    if not thread_id:
        raise ValueError("run record has no thread_id")
    if record.get("status") != "awaiting_human_review":
        raise ValueError("run is not awaiting human review")
    for key, expected in input_hashes.items():
        if record.get(key) != expected:
            raise ValueError(f"resume input mismatch: {key}")
    stored_code = record.get("code_hashes") or {}
    # 코드·스키마가 바뀐 체크포인트는 호환성을 보장할 수 없으므로 재개를 막는다.
    for key, expected in code_hashes.items():
        if stored_code.get(key) != expected:
            raise ValueError(f"resume code mismatch: {key}")
    return thread_id


def write_review_result(run_dir: Path, *, thread_id: str, state: dict,
                        decision: ReviewDecision, clock=lambda: datetime.now(UTC)) -> dict:
    """검토 결정과 그래프 최종 상태를 실행 폴더에 기록한다.

    입력: run_dir 실행 폴더, thread_id 체크포인트 키, state 그래프 최종 상태,
        decision 검토 결정, clock 시각 주입(테스트용).
    출력: 기록한 review 사전. review-decision.json과 run.json을 갱신하며 공개·DB 쓰기는 하지 않는다."""
    payload = {
        "thread_id": thread_id,
        "decision": decision.model_dump(),
        "status": state.get("status"),
        "review": state.get("review"),
        "reviewed_at": clock().isoformat(),
    }
    # 승인 기록은 파일에만 남긴다. 공개·업무 DB 쓰기는 별도 승인 절차의 몫이다.
    (run_dir / "review-decision.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    record = load_run_record(run_dir)
    record.update(status=state.get("status"), human_approval=decision.decision, review=payload)
    (run_dir / "run.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload
