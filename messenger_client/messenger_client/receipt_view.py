"""영수증 원본 보기 창. 결재자가 AI가 읽은 값 대신 원본을 직접 확인한다."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QLabel, QScrollArea, QVBoxLayout, QWidget

from messenger_client.widgets import label

WIDTH, HEIGHT = 620, 760


class ReceiptDialog(QDialog):
    def __init__(self, parent: QWidget, title: str, picture: QPixmap) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"영수증 원본 — {title}")
        self.resize(WIDTH, HEIGHT)
        self.picture = QLabel()
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        shown = picture
        if picture.width() > WIDTH - 40:  # 너비만 맞추고, 긴 영수증은 아래로 넘겨 본다
            shown = picture.scaledToWidth(WIDTH - 40, Qt.TransformationMode.SmoothTransformation)
        self.picture.setPixmap(shown)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(self.picture)
        box = QVBoxLayout(self)
        box.addWidget(label("올린 그대로의 파일입니다. 금액·날짜·가게를 직접 확인하세요.", "sub"))
        box.addWidget(area)
