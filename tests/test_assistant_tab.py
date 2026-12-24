"""업무도우미 탭 시험. 서버 대신 가짜 창구(FakeAgent)를 끼운다."""

from datetime import UTC, datetime

from messenger_client.assistant_tab import AssistantTab
from messenger_client.chat_window import ChatWindow
from messenger_client.main_window import MainWindow
from pytestqt.qtbot import QtBot
from shared.agent_api import ActionResult, ChatReply, PendingOut
from shared.auth_api import MeResponse
from shared.chat import ConversationOut, MessageEvent, MessageOut, ReadyEvent


class FakeAgent:
    def __init__(self) -> None:
        self.confirmed: list[str] = []
        self.rejected: list[str] = []

    def chat(self, text: str) -> ChatReply:
        if "알려" in text:
            pending = PendingOut(
                action_id="act_1",
                tool="send_notice",
                args={"to": "lee", "text": "3시 회의"},
                decision="need_confirm",
            )
            return ChatReply(reply="사용자 확인 필요", pending=pending, request_id="r1")
        return ChatReply(reply="오늘은 2026-12-07 월요일이에요.", request_id="r2")

    def confirm(self, action_id: str) -> ActionResult:
        self.confirmed.append(action_id)
        return ActionResult(decision="executed", output={"to": "lee", "message_id": 7})

    def reject(self, action_id: str) -> None:
        self.rejected.append(action_id)


def make_tab(qtbot: QtBot) -> tuple[AssistantTab, FakeAgent]:
    agent = FakeAgent()
    tab = AssistantTab(agent)
    qtbot.addWidget(tab)
    return tab, agent


def lines(tab: AssistantTab) -> list[str]:
    return [tab.transcript.item(i).text() for i in range(tab.transcript.count())]


def test_말을_걸면_답을_보여_준다(qtbot: QtBot) -> None:
    tab, _ = make_tab(qtbot)
    tab.input.setText("오늘 며칠이야?")
    tab.input.returnPressed.emit()
    qtbot.waitUntil(lambda: len(lines(tab)) == 2, timeout=3000)
    assert lines(tab) == ["나: 오늘 며칠이야?", "업무도우미: 오늘은 2026-12-07 월요일이에요."]
    assert tab.confirm_button.isHidden()


def test_확인_대기면_버튼이_나오고_누르면_실행한다(qtbot: QtBot) -> None:
    tab, agent = make_tab(qtbot)
    tab.input.setText("lee에게 '3시 회의' 알려 줘")
    tab.input.returnPressed.emit()
    qtbot.waitUntil(lambda: not tab.confirm_button.isHidden(), timeout=3000)
    assert tab.pending_label.text() == "확인 대기: send_notice {'to': 'lee', 'text': '3시 회의'}"
    tab.confirm_button.click()
    qtbot.waitUntil(lambda: lines(tab)[-1] == "업무도우미: 실행했어요", timeout=3000)
    assert agent.confirmed == ["act_1"]
    assert tab.confirm_button.isHidden()  # 한 번 누르면 사라진다


def test_거절하면_취소한다(qtbot: QtBot) -> None:
    tab, agent = make_tab(qtbot)
    tab.input.setText("lee에게 '3시 회의' 알려 줘")
    tab.input.returnPressed.emit()
    qtbot.waitUntil(lambda: not tab.reject_button.isHidden(), timeout=3000)
    tab.reject_button.click()
    qtbot.waitUntil(lambda: agent.rejected == ["act_1"], timeout=3000)
    assert lines(tab)[-1] == "업무도우미: 요청을 취소했어요"


def test_업무도우미의_알림만_이_탭에_보인다(qtbot: QtBot) -> None:
    tab, _ = make_tab(qtbot)
    sent_at = datetime(2026, 12, 7, 6, 0, tzinfo=UTC)
    notice = MessageOut(
        id=1, conversation_id=3, sender="assistant", body="회의실 변경", sent_at=sent_at
    )
    person = MessageOut(id=2, conversation_id=4, sender="kim", body="안녕", sent_at=sent_at)
    tab.handle_event(MessageEvent(message=notice))
    tab.handle_event(MessageEvent(message=person))
    assert lines(tab) == ["[알림] 회의실 변경"]


class NoChat:
    def conversations(self) -> list[ConversationOut]:
        return []

    def messages(self, conversation_id: int, before: int | None = None) -> list[MessageOut]:
        return []

    def send_message(self, to: str, body: str) -> str:
        return "c-1"

    def mark_read(self, conversation_id: int, up_to: int) -> None:
        return None


def test_큰_창에는_두_탭이_있고_이벤트를_둘_다에_전한다(qtbot: QtBot) -> None:
    me = MeResponse(username="lee", display_name="이서연", role="team_lead", dept="영업팀")
    chat = ChatWindow(me, NoChat(), NoChat(), lambda: [])
    tab, _ = make_tab(qtbot)
    window = MainWindow(chat, tab)
    qtbot.addWidget(window)
    assert [window.tabText(i) for i in range(window.count())] == ["대화", "업무도우미"]
    window.handle_event(ReadyEvent(username="lee", online=["lee"]))  # 대화 탭이 받는 이벤트
    sent_at = datetime(2026, 12, 7, 6, 0, tzinfo=UTC)
    notice = MessageOut(id=9, conversation_id=5, sender="assistant", body="알림", sent_at=sent_at)
    window.handle_event(MessageEvent(message=notice))
    assert lines(tab) == ["[알림] 알림"]
