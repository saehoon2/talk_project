"""예외 사유가 사용자가 직접 한 말인지 확인한다 (경비규정 제11조 2항).

LLM은 사유가 없으면 그럴듯하게 채워 넣을 때가 있다. 지시문으로 줄일 수는 있어도 막을 수는 없어서,
청구 내용(금액·장소·항목)을 뺀 나머지 말이 사용자의 말에 실제로 있는지 글자 조각으로 대조한다.
"""

import re

from agent_server.policies.categories import CATEGORIES, METRO

_NAMES = "|".join([*METRO, *(word for c in CATEGORIES.values() for word in c.words)])
CLAIM_WORDS = re.compile(
    rf"숙박비|택시비|{_NAMES}|출장|영수증|경비|청구|예외|승인|요청|한도|초과|규정|사유|금액|"
    r"r-[a-z0-9]+|[0-9,]+|만|천|원|박|명"
)
MIN_LETTERS = 4
MIN_OVERLAP = 0.5


def _pairs(text: str) -> set[str]:
    return {text[i : i + 2] for i in range(len(text) - 1)}


def said_by_user(reason: str, said: str) -> bool:
    rest = re.sub(r"[^가-힣a-z]", "", CLAIM_WORDS.sub("", reason.lower()))
    if len(rest) < MIN_LETTERS:  # 청구 내용을 되풀이했을 뿐 사유가 아니다
        return False
    pairs = _pairs(rest)
    heard = _pairs(re.sub(r"[^가-힣a-z]", "", said.lower()))
    return len(pairs & heard) / len(pairs) >= MIN_OVERLAP
