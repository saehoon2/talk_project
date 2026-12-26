# PyInstaller 설정: 데스크톱 앱(PySide6)을 '폴더 하나에 실행 파일 + 필요한 파일'로 묶는다.
# Windows PowerShell에서(저장소 맨 위): uv run --with pyinstaller pyinstaller --noconfirm packaging/harnesstalk.spec
# 결과: dist/harnesstalk/harnesstalk.exe  (dist 폴더째로 압축해 나눠 준다)
import os

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.dirname(SPECPATH)  # SPECPATH = 이 파일이 있는 폴더(packaging)

a = Analysis(
    [os.path.join(ROOT, "messenger_client", "messenger_client", "app.py")],
    pathex=[os.path.join(ROOT, "messenger_client"), os.path.join(ROOT, "shared")],
    hiddenimports=collect_submodules("messenger_client") + collect_submodules("shared"),
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="harnesstalk", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="harnesstalk")
