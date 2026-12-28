"""올린 영수증 보관함. 사람마다 폴더를 나눠 남의 영수증은 읽을 수 없고, 판독은 한 번만 한다."""

import hashlib
import re
from pathlib import Path
from typing import Protocol

from agent_server.slices.expense.receipt import ReceiptData, ReceiptError, ReceiptReader

MAX_BYTES = 5 * 1024 * 1024
KINDS = {b"\xff\xd8\xff": "jpg", b"\x89PNG\r\n\x1a\n": "png", b"%PDF-": "pdf"}
MEDIA = {"jpg": "image/jpeg", "png": "image/png", "pdf": "application/pdf"}
SAFE = re.compile(r"[a-z0-9_-]{1,40}")


class FileReader(Protocol):
    def read_file(self, path: Path) -> ReceiptData: ...


class ReceiptBox:
    def __init__(self, root: Path, fallback: ReceiptReader, files: FileReader | None) -> None:
        self._root = root
        self._fallback = fallback  # 올린 파일이 아닐 때 (연습용 번호)
        self._files = files  # 파일을 읽는 두뇌. 없으면 올려도 읽을 수 없다

    def inspect(self, content: bytes) -> tuple[str, str]:
        """저장하기 전에 형식과 크기를 보고 (영수증 번호, 종류)를 정한다. 같은 파일은 번호도 같다."""
        kind = next((k for magic, k in KINDS.items() if content.startswith(magic)), None)
        if kind is None:
            raise ReceiptError("JPG, PNG, PDF 파일만 올릴 수 있어요")
        if len(content) > MAX_BYTES:
            raise ReceiptError("영수증 파일은 5MB까지 올릴 수 있어요")
        return f"r-{hashlib.sha256(content).hexdigest()[:16]}", kind

    def save(self, user_id: str, content: bytes) -> str:
        receipt_id, kind = self.inspect(content)
        folder = self._folder(user_id)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{receipt_id}.{kind}").write_bytes(content)
        return receipt_id

    def read(self, receipt_id: str, user_id: str = "") -> ReceiptData:
        path = self._find(receipt_id, user_id)
        if path is None:
            return self._fallback.read(receipt_id, user_id)
        cached = path.with_suffix(".json")
        if cached.is_file():  # 다시 읽어 값이 달라지지 않게, 처음 읽은 결과를 그대로 쓴다
            return ReceiptData.model_validate_json(cached.read_text(encoding="utf-8"))
        if self._files is None:
            raise ReceiptError("올린 영수증을 읽으려면 서버에 OpenAI 판독기 설정이 필요해요")
        data = self._files.read_file(path)
        cached.write_text(data.model_dump_json(), encoding="utf-8")
        return data

    def has(self, receipt_id: str, user_id: str) -> bool:
        return self._find(receipt_id, user_id) is not None

    def original(self, receipt_id: str, user_id: str) -> tuple[bytes, str] | None:
        """올린 그대로의 파일과 형식. 연습용 번호처럼 올린 적이 없으면 None."""
        path = self._find(receipt_id, user_id)
        return None if path is None else (path.read_bytes(), MEDIA[path.suffix[1:]])

    def _folder(self, user_id: str) -> Path:
        if not SAFE.fullmatch(user_id):
            raise ReceiptError("영수증 주인을 알 수 없어요")
        return self._root / user_id

    def _find(self, receipt_id: str, user_id: str) -> Path | None:
        if not user_id or not SAFE.fullmatch(receipt_id):
            return None
        paths = (self._folder(user_id) / f"{receipt_id}.{kind}" for kind in KINDS.values())
        return next((p for p in paths if p.is_file()), None)
