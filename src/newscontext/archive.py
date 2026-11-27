"""Immutable content-addressed gzip blobs; DB manifests remain future work."""
import gzip
from pathlib import Path
import re

from .contracts import sha256


def _path(root: Path, digest: str) -> Path:
    if re.fullmatch(r"[a-f0-9]{64}", digest) is None:
        raise ValueError("invalid SHA-256 digest")
    return root / "objects" / digest[:2] / f"{digest}.gz"


def read_blob(root: Path, digest: str) -> bytes:
    data = gzip.decompress(_path(root, digest).read_bytes())
    if sha256(data) != digest:
        raise ValueError("archive content hash mismatch")
    return data


def write_blob(root: Path, data: bytes) -> str:
    """Publish completely written blobs atomically without replacing old ones."""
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
