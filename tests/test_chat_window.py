"""채팅 화면 시험. 서버 대신 가짜 창구(FakeApi·FakeSender)를 끼우고, 이벤트를 직접 넣어 본다."""

from datetime import UTC, datetime

from messenger_client.chat_window import ChatWindow
from messenger_client.widgets import Bubble
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot
from shared.auth_api import MeResponse, UserSummary
from shared.chat import (
    ConversationOut,
    MessageEvent,
    MessageOut,
    PresenceEvent,
    ReadReceiptEvent,
    ReadyEvent,
)

ME = MeResponse(username="kim", display_name="김민준", role="employee", dept="영업팀")
PEOPLE = [
    UserSummary(username="kim", display_name="김민준", role="employee", dept="영업팀"),
    UserSummary(username="lee", display_name="이서연", role="team_lead", dept="영업팀"),
    UserSummary(username="park", display_name="박지호", role="finance", dept="재무팀"),
]


def message(id: int, sender: str, body: str) -> MessageOut:
    sent_at = datetime(2026, 12, 7, 1, id, tzinfo=UTC)
    return MessageOut(id=id, conversation_id=1, sender=sender, body=body, sent_at=sent_at)


class FakeApi:
    def __init__(self) -> None:
        self.history = [message(1, "lee", "자료 확인했어요"), message(2, "kim", "감사합니다")]

    def conversations(self) -> list[ConversationOut]:
        return [ConversationOut(id=1, peer="lee", last_message=self.history[-1], unread=1)]

    def messages(self, conversation_id: int, before: int | None = None) -> list[MessageOut]:
        return [m for m in self.history if before is None or m.id < before]


class FakeSender:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.read: list[tuple[int, int]] = []

    def send_message(self, to: str, body: str) -> str:
        self.sent.append((to, body))
        return "c-1"

    def mark_read(self, conversation_id: int, up_to: int) -> None:
        self.read.append((conversation_id, up_to))


def make_window(qtbot: QtBot) -> tuple[ChatWindow, FakeSender]:
    sender = FakeSender()
    window = ChatWindow(ME, FakeApi(), sender, lambda: PEOPLE)
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: window.people.count() == 2, timeout=3000)  # 나를 뺀 두 사람
    return window, sender


def spoken(window: ChatWindow) -> list[str]:
    role = Qt.ItemDataRole.AccessibleTextRole
    return [window.people.item(i).data(role) for i in range(window.people.count())]


def bubbles(window: ChatWindow) -> list[tuple[str, bool, str]]:
    found = [b for b in window.messages.items if isinstance(b, Bubble)]
    return [(b.text, b.mine, b.note) for b in found]


def test_사람_목록에_접속_표시와_안_읽은_수가_보인다(qtbot: QtBot) -> None:
    window, _ = make_window(qtbot)
    window.handle_event(ReadyEvent(username="kim", online=["kim", "lee"]))
    want = "이서연, 팀장, 영업팀, 접속 중, 안 읽은 메시지 1개"
    qtbot.waitUntil(lambda: want in spoken(window), timeout=3000)
    assert "박지호, 재무, 재무팀, 접속 안 함" in spoken(window)
    window.handle_event(PresenceEvent(username="lee", online=False))
    qtbot.waitUntil(lambda: "접속 안 함" in spoken(window)[0], timeout=3000)


def test_대화를_열면_이전_대화를_보여_주고_읽음_처리한다(qtbot: QtBot) -> None:
    window, sender = make_window(qtbot)
    window.people.itemClicked.emit(window.people.item(0))  # 이서연 클릭
    qtbot.waitUntil(lambda: len(bubbles(window)) == 2, timeout=3000)
    first, second = bubbles(window)
    assert first[:2] == ("자료 확인했어요", False)
    assert second[:2] == ("감사합니다", True) and "읽음" not in second[2]
    assert window.title.text() == "이서연"
    assert sender.read == [(1, 2)]
    window.handle_event(ReadReceiptEvent(conversation_id=1, reader="lee", up_to=2))
    assert bubbles(window)[1][2].startswith("읽음")


def test_받은_글은_HTML로_해석하지_않는다(qtbot: QtBot) -> None:
    bubble = Bubble("<b>굵게</b>", False, "이서연")
    qtbot.addWidget(bubble)
    shown = [w for w in bubble.findChildren(QLabel) if w.text() == "<b>굵게</b>"]
    assert [w.textFormat() for w in shown] == [Qt.TextFormat.PlainText]


def test_입력하고_Enter를_누르면_보내고_입력칸을_비운다(qtbot: QtBot) -> None:
    window, sender = make_window(qtbot)
    window.people.itemClicked.emit(window.people.item(0))
    window.input.setText("  내일 뵙겠습니다  ")
    window.input.returnPressed.emit()
    assert sender.sent == [("lee", "내일 뵙겠습니다")]
    assert window.input.text() == ""


def test_열지_않은_대화에_온_메시지는_안_읽은_수가_는다(qtbot: QtBot) -> None:
    window, _ = make_window(qtbot)
    qtbot.waitUntil(lambda: spoken(window)[0].endswith("1개"), timeout=3000)
    window.handle_event(MessageEvent(message=message(3, "lee", "급한 건입니다")))
    assert spoken(window)[0].endswith("2개")


def test_사람을_검색해_Enter로_대화를_열고_안_읽은_수는_그대로다(qtbot: QtBot) -> None:
    window, _ = make_window(qtbot)
    qtbot.waitUntil(lambda: spoken(window)[0].endswith("1개"), timeout=3000)
    counts: list[int] = []
    window.unread_changed.connect(counts.append)
    window.filter.search.setText("ㅂㅈㅎ")
    assert [s.split(",")[0] for s in spoken(window)] == ["박지호"]
    assert window.found.text() == "1명 찾음"
    assert counts[-1] == 1  # 검색으로 가려져도 안 읽은 메시지는 센다
    window.filter.search.returnPressed.emit()
    assert window.title.text() == "박지호"
    window.filter.search.setText("없는사람")
    assert (window.people.count(), window.found.text()) == (0, "찾는 사람이 없어요")
    window.filter.search.clear()
    assert spoken(window)[0].startswith("이서연")  # 최근에 대화한 사람이 위
    window.filter.depts.setCurrentIndex(window.filter.depts.findData("재무팀"))
    assert [s.split(",")[0] for s in spoken(window)] == ["박지호"]


def test_늦게_온_앞_사람의_대화는_지금_연_대화에_섞이지_않는다(qtbot: QtBot) -> None:
    window, _ = make_window(qtbot)
    window.open_peer("park")
    window._on_latest(("lee", [message(1, "lee", "이서연과의 비밀 이야기")]))
    window._on_older(("lee", [message(1, "lee", "더 옛날 이야기")]))
    assert bubbles(window) == []


def test_켤_때_사람_목록을_못_받았으면_붙은_뒤_다시_받는다(qtbot: QtBot) -> None:
    answers = [OSError("서버에 연결할 수 없습니다"), PEOPLE]

    def load() -> list[UserSummary]:
        answer = answers.pop(0)
        if isinstance(answer, OSError):
            raise answer
        return answer

    window = ChatWindow(ME, FakeApi(), FakeSender(), load)
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: "연결할 수 없" in window.status.text(), timeout=3000)
    window.handle_event(ReadyEvent(username="kim", online=["kim"]))
    qtbot.waitUntil(lambda: window.people.count() == 2, timeout=3000)
