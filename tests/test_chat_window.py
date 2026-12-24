"""채팅 화면 시험. 서버 대신 가짜 창구(FakeApi·FakeSender)를 끼우고, 이벤트를 직접 넣어 본다."""

from datetime import UTC, datetime

from messenger_client.chat_window import ChatWindow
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


def texts(widget: object) -> list[str]:
    return [widget.item(i).text() for i in range(widget.count())]  # type: ignore[attr-defined]


def test_사람_목록에_접속_표시와_안_읽은_수가_보인다(qtbot: QtBot) -> None:
    window, _ = make_window(qtbot)
    window.handle_event(ReadyEvent(username="kim", online=["kim", "lee"]))
    qtbot.waitUntil(lambda: "● 이서연 (팀장 · 영업팀)  [1]" in texts(window.people), timeout=3000)
    assert "○ 박지호 (재무 · 재무팀)" in texts(window.people)
    window.handle_event(PresenceEvent(username="lee", online=False))
    assert texts(window.people)[0].startswith("○ 이서연")


def test_대화를_열면_이전_대화를_보여_주고_읽음_처리한다(qtbot: QtBot) -> None:
    window, sender = make_window(qtbot)
    window.people.itemClicked.emit(window.people.item(0))  # 이서연 클릭
    qtbot.waitUntil(lambda: window.messages.count() == 2, timeout=3000)
    assert texts(window.messages)[0].endswith("이서연: 자료 확인했어요")
    assert texts(window.messages)[1].endswith("나: 감사합니다")
    assert sender.read == [(1, 2)]
    window.handle_event(ReadReceiptEvent(conversation_id=1, reader="lee", up_to=2))
    assert texts(window.messages)[1].endswith("감사합니다  · 읽음")


def test_입력하고_Enter를_누르면_보내고_입력칸을_비운다(qtbot: QtBot) -> None:
    window, sender = make_window(qtbot)
    window.people.itemClicked.emit(window.people.item(0))
    window.input.setText("  내일 뵙겠습니다  ")
    window.input.returnPressed.emit()
    assert sender.sent == [("lee", "내일 뵙겠습니다")]
    assert window.input.text() == ""


def test_열지_않은_대화에_온_메시지는_안_읽은_수가_는다(qtbot: QtBot) -> None:
    window, _ = make_window(qtbot)
    qtbot.waitUntil(lambda: texts(window.people)[0].endswith("[1]"), timeout=3000)
    window.handle_event(MessageEvent(message=message(3, "lee", "급한 건입니다")))
    assert texts(window.people)[0].endswith("[2]")
