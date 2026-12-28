"""시연용 가짜 영수증 그림을 만든다. 날짜는 만든 날의 하루 전이다 (청구 기한 30일).

실행: uv run python scripts/make_sample_receipts.py  → samples/*.png (저장소에는 올리지 않음)
"""

import os
import sys
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter

OUT = Path("samples")
RECEIPTS = {
    "영수증_식대": ("한식당 가온", [("점심 정식 4인", 180_000)]),
    "영수증_택시": ("가상택시", [("운임", 22_000), ("심야 할증", 5_200)]),
    "영수증_도서": ("한길문고", [("파이썬 설계 책", 38_000)]),
    "영수증_호텔": ("부산 해운대 호텔", [("스탠다드 1박", 210_000)]),
}


def draw(merchant: str, items: list[tuple[str, int]], day: date) -> QImage:
    image = QImage(560, 420 + 44 * len(items), QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    p = QPainter(image)

    def line(y: int, left: str, right: str = "", size: int = 22, bold: bool = False) -> None:
        font = QFont("NanumGothic")
        font.setPixelSize(size)
        font.setBold(bold)
        p.setFont(font)
        room = QRectF(40, y, 480, 40)
        p.drawText(room, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, left)
        p.drawText(room, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, right)

    line(30, merchant, size=32, bold=True)
    line(80, "신용카드 매출전표 (연습용 가짜 영수증)", size=18)
    line(125, "거래일", day.isoformat())
    p.drawLine(40, 175, 520, 175)
    y = 190
    for name, amount in items:
        line(y, name, f"{amount:,}원")
        y += 44
    p.drawLine(40, y + 8, 520, y + 8)
    line(y + 24, "합계", f"{sum(a for _, a in items):,}원", 28, True)
    line(y + 90, "이용해 주셔서 감사합니다", size=18)
    p.end()
    return image


def main() -> None:
    app = QGuiApplication(sys.argv)
    OUT.mkdir(exist_ok=True)
    day = date.today() - timedelta(days=1)
    for name, (merchant, items) in RECEIPTS.items():
        path = OUT / f"{name}.png"
        draw(merchant, items, day).save(str(path))
        print(f"만들었습니다: {path}")
    del app


if __name__ == "__main__":
    main()
