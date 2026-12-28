"""진짜 판독기: 영수증 그림을 OpenAI 이미지 입력으로 보내 JSON으로 받는다(직접 실행).

받은 값은 ReceiptData 형식 검사를 통과해야 하고, 숫자는 다시 verify()가 검산한다.
"""

import base64
from pathlib import Path

import httpx
from pydantic import ValidationError

from agent_server.slices.expense.receipt import ReceiptData, ReceiptError

API_URL = "https://api.openai.com/v1/responses"
PROMPT = (
    "영수증 그림에서 날짜(date, YYYY-MM-DD), 가게 이름(merchant), 항목(items: name·amount), "
    "합계(total)를 읽어 JSON으로만 답하세요. 금액은 원 단위 정수입니다. "
    "읽을 수 없는 값을 지어내지 마세요."
)


class OpenAIReceiptReader:
    def __init__(self, http: httpx.Client, api_key: str, model: str, images: Path) -> None:
        self._http = http
        self._api_key = api_key
        self._model = model
        self._images = images  # 영수증 그림 폴더: <receipt_id>.jpg

    def read(self, receipt_id: str, user_id: str = "") -> ReceiptData:
        path = self._images / f"{receipt_id}.jpg"
        if not path.is_file():
            raise ReceiptError(f"영수증을 찾을 수 없습니다: {receipt_id}")
        return self.read_file(path)

    def read_file(self, path: Path) -> ReceiptData:
        data = base64.b64encode(path.read_bytes()).decode()
        kind = path.suffix.lstrip(".")
        attached: dict[str, str]
        if kind == "pdf":
            url = f"data:application/pdf;base64,{data}"
            attached = {"type": "input_file", "filename": path.name, "file_data": url}
        else:
            mime = "image/png" if kind == "png" else "image/jpeg"
            attached = {"type": "input_image", "image_url": f"data:{mime};base64,{data}"}
        payload = {
            "model": self._model,
            "input": [
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": PROMPT},
                        attached,
                    ],
                }
            ],
            "text": {"format": {"type": "json_object"}},
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            resp = self._http.post(API_URL, json=payload, headers=headers)
        except httpx.TransportError as exc:
            raise ReceiptError("OpenAI에 연결할 수 없습니다") from exc
        if resp.is_error:
            raise ReceiptError(f"OpenAI 오류 ({resp.status_code})")
        text = "".join(
            c["text"]
            for item in resp.json().get("output", [])
            if item.get("type") == "message"
            for c in item.get("content", [])
            if c.get("type") == "output_text"
        )
        try:
            return ReceiptData.model_validate_json(text)
        except ValidationError as exc:
            raise ReceiptError("영수증 판독 결과의 형식이 맞지 않습니다") from exc
