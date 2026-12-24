"""로그인 뒤 큰 창: '대화' 탭(2권 채팅 화면)과 '업무도우미' 탭을 나란히 둔다."""

from PySide6.QtWidgets import QTabWidget
from shared.chat import AnyServerEvent

from messenger_client.assistant_tab import AssistantTab
from messenger_client.chat_window import ChatWindow


class MainWindow(QTabWidget):
    def __init__(self, chat: ChatWindow, assistant: AssistantTab) -> None:
        super().__init__()
        self.chat = chat
        self.assistant = assistant
        self.setWindowTitle(chat.windowTitle())
        self.resize(760, 500)
        self.addTab(chat, "대화")
        self.addTab(assistant, "업무도우미")

    def handle_event(self, event: AnyServerEvent) -> None:
        """실시간 이벤트 하나를 두 탭에 모두 전한다. 각 탭이 필요한 것만 골라 쓴다."""
        self.chat.handle_event(event)
        self.assistant.handle_event(event)
