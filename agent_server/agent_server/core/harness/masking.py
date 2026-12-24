"""개인정보 가리기. LLM에 보내거나 기록하기 전에 카드번호·전화번호·이메일을 바꿔 쓴다."""

import re
from typing import Any

# \b(단어 경계)는 쓰지 않는다. 파이썬에서는 한글도 '단어 글자'라서 "010-1234-5678로"처럼
# 숫자 바로 뒤에 조사가 붙으면 경계가 생기지 않아 가리기에 실패한다. 대신 앞뒤 숫자를 검사한다.
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?<!\d)\d{4}-?\d{4}-?\d{4}-?\d{4}(?!\d)"), "[카드번호]"),
    (re.compile(r"(?<!\d)01[016789]-?\d{3,4}-?\d{4}(?!\d)"), "[전화번호]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"), "[이메일]"),
]


def mask_text(text: str) -> str:
    for pattern, label in _PATTERNS:
        text = pattern.sub(label, text)
    return text


def mask_value(value: Any) -> Any:
    """문자열·리스트·딕셔너리를 끝까지 따라가며 가린다."""
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        return {key: mask_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [mask_value(item) for item in value]
    return value
