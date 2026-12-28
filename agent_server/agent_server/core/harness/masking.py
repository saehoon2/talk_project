"""개인정보 가리기. LLM에 보내거나 기록하기 전에 주민등록·카드·전화·계좌번호와 이메일을 가린다."""

import re
from typing import Any

# \b(단어 경계)는 쓰지 않는다. 파이썬에서는 한글도 '단어 글자'라서 "010-1234-5678로"처럼
# 숫자 바로 뒤에 조사가 붙으면 경계가 생기지 않아 가리기에 실패한다. 대신 앞뒤 글자를 검사한다.
# 영문자까지 보는 까닭: 영수증 번호(r-1a2b…) 안의 숫자를 개인정보로 잘못 가리지 않으려고.
_L, _R = r"(?<![0-9A-Za-z-])", r"(?![0-9A-Za-z])"
_BIRTH = r"\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])"
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(rf"{_L}{_BIRTH}\s?-?\s?[1-8]\d{{6}}{_R}"), "[주민등록번호]"),
    (re.compile(rf"{_L}\d{{4}}[- ]?\d{{4}}[- ]?\d{{4}}[- ]?\d{{4}}{_R}"), "[카드번호]"),
    (re.compile(rf"{_L}01[016789]-?\d{{3,4}}-?\d{{4}}{_R}"), "[전화번호]"),
    (re.compile(rf"{_L}0(?:2|[3-6]\d|70)-\d{{3,4}}-\d{{4}}{_R}"), "[전화번호]"),
    (re.compile(rf"{_L}(?=(?:\d-?){{10,14}}{_R})\d{{2,6}}-\d{{2,6}}-\d{{2,8}}{_R}"), "[계좌번호]"),
    (re.compile(rf"(?<=계좌)((?:번호)?[^\d\n]{{0,8}})\d[\d-]{{8,15}}\d{_R}"), r"\1[계좌번호]"),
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
