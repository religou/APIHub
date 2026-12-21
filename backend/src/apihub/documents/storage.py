"""源文档原件的存储。上层只通过 DocumentStorage 访问，以后可以换成对象存储。"""

import uuid
from pathlib import Path
from typing import Protocol


class DocumentStorage(Protocol):
    def save(self, data: bytes, suffix: str) -> str:
        """保存原件，返回存储键。"""
        ...

    def read(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None: ...


class LocalStorage:
    """把原件存在本地目录（容器里是挂载卷）。"""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("非法的存储键")
        return path

    def save(self, data: bytes, suffix: str) -> str:
        key = f"{uuid.uuid4().hex}{suffix}"
        self._path(key).write_bytes(data)
        return key

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)
