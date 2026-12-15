import asyncio
import hashlib
from pathlib import Path
from typing import Protocol


class EvidenceStore(Protocol):
    async def put(self, content: bytes) -> str: ...

    async def get(self, digest: str) -> bytes: ...


def digest_of(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class MemoryEvidenceStore:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    async def put(self, content: bytes) -> str:
        digest = digest_of(content)
        self.objects.setdefault(digest, content)
        return digest

    async def get(self, digest: str) -> bytes:
        return self.objects[digest]


class FileEvidenceStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, digest: str) -> Path:
        if len(digest) != 64 or not all(ch in "0123456789abcdef" for ch in digest):
            raise KeyError(digest)
        return self.root / digest[:2] / digest

    def _write(self, digest: str, content: bytes) -> None:
        path = self._path(digest)
        if path.exists():
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(content)
        tmp.replace(path)

    async def put(self, content: bytes) -> str:
        digest = digest_of(content)
        await asyncio.to_thread(self._write, digest, content)
        return digest

    async def get(self, digest: str) -> bytes:
        path = self._path(digest)
        if not path.exists():
            raise KeyError(digest)
        return await asyncio.to_thread(path.read_bytes)
