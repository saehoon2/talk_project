"""사람 찾기 시험: 이름·초성·부서로 거르고, 사람이 많아도 화면이 버티는지."""

import time

import pytest
from messenger_client.main_window import Directory
from messenger_client.people_search import MAX_ROWS, initials, matches
from pytestqt.qtbot import QtBot
from shared.auth_api import MeResponse, UserSummary

KIM = UserSummary(username="kim", display_name="김민준", role="employee", dept="영업팀")
LEE = UserSummary(username="lee", display_name="이서연", role="team_lead", dept="영업팀")
PARK = UserSummary(username="park", display_name="박지호", role="finance", dept="재무팀")
ME = MeResponse(username="kim", display_name="김민준", role="employee", dept="영업팀")


@pytest.mark.parametrize(
    ("query", "dept", "found"),
    [
        ("", "", ["kim", "lee", "park"]),
        ("서연", "", ["lee"]),
        ("ㄱㅁㅈ", "", ["kim"]),  # 초성
        ("ㅈㅎ", "", ["park"]),
        ("김ㅁ", "", ["kim"]),  # 글자와 초성을 섞어도
        ("이ㅇ", "", []),
        ("영업 ㅇ", "", ["lee"]),  # 자음 하나는 부서가 아니라 이름에서 찾는다
        ("영업", "", ["kim", "lee"]),
        ("영업 팀장", "", ["lee"]),  # 낱말이 모두 맞아야 한다
        ("PARK", "", ["park"]),
        ("", "재무팀", ["park"]),
        ("서연", "재무팀", []),
        ("없는사람", "", []),
    ],
)
def test_이름_초성_부서로_찾는다(query: str, dept: str, found: list[str]) -> None:
    assert [p.username for p in (KIM, LEE, PARK) if matches(p, query, dept)] == found


def test_초성은_한글만_바꾼다() -> None:
    assert initials("김Min준") == "ㄱminㅈ"


def many(count: int) -> list[UserSummary]:
    return [
        UserSummary(
            username=f"user{n}", display_name=f"직원{n}", role="employee", dept=f"{n % 20}팀"
        )
        for n in range(count)
    ]


def test_조직도에서_사람을_찾아_누르면_그_사람을_알린다(qtbot: QtBot) -> None:
    page = Directory(ME)
    qtbot.addWidget(page)
    page.set_people([KIM, LEE, PARK])
    assert [c.username for c in page.cards] == ["lee", "kim", "park"]  # 부서마다 팀장이 먼저
    page.filter.search.setText("ㅇㅅㅇ")
    assert [c.username for c in page.cards] == ["lee"]
    with qtbot.waitSignal(page.picked) as got:
        page.cards[0]._pick()
    assert got.args == ["lee"]
    page.filter.search.setText("김민준")
    page.cards[0]._pick()  # 나와의 대화는 열지 않는다 (오류도 나지 않는다)


def test_사람이_많으면_일부만_그리고_검색하면_나온다(qtbot: QtBot) -> None:
    page = Directory(ME)
    qtbot.addWidget(page)
    started = time.perf_counter()
    page.set_people(many(1000))
    assert time.perf_counter() - started < 2.0
    assert len(page.cards) == MAX_ROWS and "1,000명 중" in page.found.text()
    page.filter.search.setText("직원987")
    assert [c.username for c in page.cards] == ["user987"]
