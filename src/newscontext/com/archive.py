"""원문 bytes를 내용 해시 기준 gzip 객체로 보존한다. DB manifest 연동은 별도다."""
import gzip
from pathlib import Path
import re

from .contracts import sha256


def _path(root: Path, digest: str) -> Path:
    """해시로 archive 저장 경로를 계산한다.

    입력: root 저장 루트, digest 64자리 SHA-256 문자열. 출력: gzip 파일 Path.
    잘못된 해시는 ValueError로 거부하며 파일을 읽거나 만들지는 않는다."""
    if re.fullmatch(r"[a-f0-9]{64}", digest) is None:
        raise ValueError("invalid SHA-256 digest")
    return root / "objects" / digest[:2] / f"{digest}.gz"


def read_blob(root: Path, digest: str) -> bytes:
    """압축 원문을 읽고 해시를 대조한다.

    입력: root archive 루트, digest 원문 해시. 출력: 압축 해제한 bytes.
    파일/압축 오류는 전파하고 내용 해시 불일치는 ValueError로 거부한다."""
    data = gzip.decompress(_path(root, digest).read_bytes())
    if sha256(data) != digest:
        raise ValueError("archive content hash mismatch")
    return data


def write_blob(root: Path, data: bytes) -> str:
    """원문을 내용 해시 기준으로 압축 저장한다.

    입력: root archive 루트, data 원문 bytes. 출력: 원문 SHA-256 문자열.
    임시 파일을 완성한 뒤 하드 링크로 게시하며 기존 파일을 덮어쓰지 않는다. 기존 파일도 해시를 확인한다."""
    import os
    import tempfile

    digest = sha256(data)
    target = _path(root, digest)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        read_blob(root, digest)
        return digest
    descriptor, temporary = tempfile.mkstemp(dir=target.parent, suffix=".partial")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(gzip.compress(data, mtime=0))
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, target)
        except FileExistsError:
            pass
        read_blob(root, digest)
        return digest
    finally:
        Path(temporary).unlink(missing_ok=True)
