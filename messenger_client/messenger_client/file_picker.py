"""영수증 파일 찾기 창. 자주 쓰는 폴더(다운로드·사진 등)를 왼쪽에 두고, 마지막 폴더를 기억한다."""

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QFileDialog, QSplitter, QWidget

KINDS = (".jpg", ".jpeg", ".png", ".pdf")
WINDOWS_USERS = Path("/mnt/c/Users")  # WSL에서 본 Windows 사용자 폴더
_last: list[Path] = []  # 앱을 켜 둔 동안만 기억한다


def places(home: Path, windows_users: Path, here: Path) -> list[Path]:
    """바로 갈 수 있는 폴더: 연습용 영수증 · 홈 · 다운로드 · 사진 · Windows의 같은 폴더."""
    people = []
    if windows_users.is_dir():
        shared = {"Public", "Default", "Default User", "All Users"}
        people = [p for p in sorted(windows_users.iterdir()) if p.name not in shared]
    names = ("Downloads", "Pictures", "Desktop")
    found = [here / "samples", home, *(home / n for n in names)]
    found += [person / name for person in people for name in names]
    return [p for p in found if p.is_dir()]


def pick_receipt(parent: QWidget) -> Path | None:
    dialog = QFileDialog(parent, "영수증 파일 찾기")
    dialog.setOption(QFileDialog.Option.DontUseNativeDialog)  # 어느 컴퓨터에서나 같은 모양
    dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
    dialog.setNameFilter("영수증 (*.jpg *.jpeg *.png *.pdf *.JPG *.JPEG *.PNG *.PDF)")
    for part, text in {
        QFileDialog.DialogLabel.LookIn: "폴더",
        QFileDialog.DialogLabel.FileName: "파일 이름",
        QFileDialog.DialogLabel.FileType: "파일 종류",
        QFileDialog.DialogLabel.Accept: "올리기",
        QFileDialog.DialogLabel.Reject: "취소",
    }.items():
        dialog.setLabelText(part, text)
    folders = places(Path.home(), WINDOWS_USERS, Path.cwd())
    dialog.setSidebarUrls([QUrl.fromLocalFile(str(p)) for p in folders])
    dialog.setDirectory(str(_last[0] if _last else folders[0] if folders else Path.home()))
    dialog.resize(860, 520)
    if (split := dialog.findChild(QSplitter)) is not None:
        split.setSizes([170, 690])  # 왼쪽 폴더 이름이 잘리지 않게
    if not dialog.exec():
        return None
    path = Path(dialog.selectedFiles()[0])
    _last[:] = [path.parent]
    return path
