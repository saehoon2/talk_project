"""사람 찾기: 이름 · 초성 · 부서 · 역할 · 아이디로 거른다. 대화 화면과 조직도가 함께 쓴다."""

from collections import Counter

from PySide6.QtCore import Signal
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QComboBox, QLineEdit, QVBoxLayout, QWidget
from shared.auth_api import UserSummary

from messenger_client import theme
from messenger_client.home_window import ROLE_NAMES

INITIALS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
MAX_ROWS = 100  # 한 번에 그리는 사람 수. 더 있으면 검색해서 좁히라고 알린다


def initials(text: str) -> str:
    """김민준 → ㄱㅁㅈ. 한글이 아닌 글자는 그대로 둔다."""
    return "".join(
        INITIALS[(ord(c) - 0xAC00) // 588] if "가" <= c <= "힣" else c for c in text.lower()
    )


def contains(text: str, word: str) -> bool:
    """word가 text에 있나. 자음만 쓴 글자는 초성과 견준다: '김ㅁ', 'ㄱㅁㅈ' 모두 김민준."""
    firsts = initials(text)
    return any(
        all(c == (firsts[at + n] if c in INITIALS else text[at + n]) for n, c in enumerate(word))
        for at in range(len(text) - len(word) + 1)
    )


def matches(person: UserSummary, query: str, dept: str = "") -> bool:
    """띄어 쓴 낱말이 모두 맞아야 한다. '영업 김'은 영업팀의 김씨를 찾는다."""
    if dept and person.dept != dept:
        return False
    fields = [person.display_name, person.dept, ROLE_NAMES[person.role], person.username]
    fields = [f.lower().replace(" ", "") for f in fields]

    def found(word: str) -> bool:
        # 자음 하나는 이름만 본다: '개발 ㄱ'이 '개발팀'의 '개'에 걸려 모두 나오지 않게
        single = len(word) == 1 and word in INITIALS
        return any(contains(f, word) for f in (fields[:1] if single else fields))

    return all(found(word) for word in query.lower().split())


class DeptBox(QComboBox):
    """부서 고르기. 누르면 펼쳐진다는 것을 알 수 있게 화살표를 그린다."""

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        arrow = theme.pixmap("down", theme.SUB, 18)
        QPainter(self).drawPixmap(self.width() - 29, (self.height() - 18) // 2, arrow)


class PeopleFilter(QWidget):
    """검색칸과 부서 고르기."""

    changed = Signal()
    entered = Signal()  # Enter: 맨 위 사람 고르기

    def __init__(self) -> None:
        super().__init__()
        self.search = QLineEdit(placeholderText="이름, 초성, 부서로 찾기")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("사람 찾기")
        self.depts = DeptBox()
        self.depts.setAccessibleName("부서 고르기")
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 10, 12, 10)
        box.setSpacing(7)
        box.addWidget(self.search)
        box.addWidget(self.depts)
        self.search.textChanged.connect(lambda _text: self.changed.emit())
        self.search.returnPressed.connect(self.entered.emit)
        self.depts.currentIndexChanged.connect(lambda _index: self.changed.emit())

    def set_people(self, people: list[UserSummary]) -> None:
        """부서 목록과 인원을 채운다. 고르던 부서는 그대로 둔다."""
        chosen = self.depts.currentData()
        counts = Counter(p.dept for p in people)
        self.depts.blockSignals(True)
        self.depts.clear()
        self.depts.addItem(f"모든 부서 ({len(people)}명)", "")
        for dept in sorted(counts):
            self.depts.addItem(f"{dept} ({counts[dept]}명)", dept)
        self.depts.setCurrentIndex(max(0, self.depts.findData(chosen)))
        self.depts.blockSignals(False)

    @property
    def active(self) -> bool:
        return bool(self.search.text().strip() or self.depts.currentData())

    def pick(self, people: list[UserSummary]) -> list[UserSummary]:
        query, dept = self.search.text(), self.depts.currentData() or ""
        return [p for p in people if matches(p, query, dept)]
