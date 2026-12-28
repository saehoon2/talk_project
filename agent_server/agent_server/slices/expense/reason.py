"""예외 사유가 사용자가 직접 말한 이유인지 확인한다 (경비규정 제11조 2항).

LLM은 사유가 없으면 그럴듯하게 채워 넣거나, "한 번만 봐줘" 같은 부탁을 사유 칸에 적을 때가 있다.
지시문으로 줄일 수는 있어도 막을 수는 없어서 코드가 두 가지를 본다.
1) 부탁하는 문장과 청구 내용(금액·장소·항목)을 빼도 남는 말이 있는가
2) 남은 말이 사용자의 말에 실제로 있는가 (글자 조각으로 대조)
"""

import re

from agent_server.policies.categories import CATEGORIES, METRO

_NAMES = "|".join([*METRO, *(word for c in CATEGORIES.values() for word in c.words)])
CLAIM_WORDS = re.compile(
    rf"숙박비|택시비|{_NAMES}|출장|영수증|경비|청구|예외|승인|요청|한도|초과|규정|사유|금액|"
    r"r-[a-z0-9]+|[0-9,]+|만|천|원|박|명"
)
SENTENCE = re.compile(r"[.!?\n]+")
ASKING = re.compile(  # 부탁·명령으로 끝나는 문장
    r"(줘|줘요|주세요|주십시오|주라|달라|부탁\S*|올려|올려요|적어|써|넣어|할게|할게요|싶어|싶어요|있어요?|급해\S*)$"
)
BECAUSE = re.compile(
    r".*(때문에|(?<!알)[아어여해돼와워려라]서|이라|니까|느라|거든)(?=\s)"
)  # 이유를 잇는 말
MIN_LETTERS = 4
MIN_OVERLAP = 0.5


def _letters(text: str) -> str:
    return re.sub(r"[^가-힣a-z]", "", text.lower())


def _pairs(text: str) -> set[str]:
    return {text[i : i + 2] for i in range(len(text) - 1)}


def without_asking(text: str) -> str:
    """부탁하는 문장을 뺀다. "방이 없어서 예외로 올려 줘"처럼 이유가 함께 있으면 앞부분은 남긴다."""
    kept = []
    for sentence in (s.strip() for s in SENTENCE.split(text)):
        if not ASKING.search(sentence):
            kept.append(sentence)
        elif because := BECAUSE.match(sentence):
            kept.append(because[0])
    return " ".join(kept)


def said_by_user(reason: str, said: str) -> bool:
    rest = _letters(CLAIM_WORDS.sub("", without_asking(reason).lower()))
    if len(rest) < MIN_LETTERS:  # 청구 내용이나 부탁을 되풀이했을 뿐 이유가 아니다
        return False
    pairs = _pairs(rest)
    return len(pairs & _pairs(_letters(said))) / len(pairs) >= MIN_OVERLAP
