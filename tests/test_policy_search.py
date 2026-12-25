from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.search import keyword_score, trigrams


def test_글자_조각은_단어마다_앞뒤를_채워_자른다() -> None:
    assert trigrams("숙박비") == {"  숙", " 숙박", "숙박비", "박비 "}


def test_조사가_붙어도_키워드_점수가_남는다() -> None:
    assert keyword_score("숙박비", "숙박비 한도") == 1.0
    assert keyword_score("숙박비", "숙박비는 1박에") == 0.75  # 조사 때문에 끝 조각 하나가 다름
    assert keyword_score("주차장", "숙박비는 1박에") == 0.0


def test_조항은_인용할_이름을_가진다() -> None:
    assert CLAUSES[1].cite == "출장규정 제7조 2항"
    assert len({c.cite for c in CLAUSES}) == len(CLAUSES)  # 같은 조항이 두 번 있지 않다
