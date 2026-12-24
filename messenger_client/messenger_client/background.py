"""오래 걸리는 일(서버 요청)을 작업 스레드에서 돌리고, 결과를 화면 스레드로 돌려주는 도우미.

1권 로그인 창의 _LoginTask를 여러 곳에서 쓸 수 있게 일반화한 것이다.
"""

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _Signals(QObject):
    done = Signal(object)  # 성공: 함수가 돌려준 값
    failed = Signal(str)  # 실패: 화면에 보여 줄 이유


class _Task(QRunnable):
    def __init__(self, work: Callable[[], Any]) -> None:
        super().__init__()
        self.signals = _Signals()
        self._work = work

    def run(self) -> None:  # 작업 스레드에서 실행된다
        try:
            result = self._work()
        except Exception as exc:  # 어떤 실패든 화면에 문장으로 알린다
            self.signals.failed.emit(str(exc))
            return
        self.signals.done.emit(result)


_running: set[_Task] = set()  # 끝날 때까지 작업 객체를 붙잡아 둔다


def run_in_background(
    work: Callable[[], Any], on_done: Callable[[Any], None], on_failed: Callable[[str], None]
) -> None:
    task = _Task(work)
    task.setAutoDelete(False)  # 파이썬 쪽에서 붙잡고 있으므로 Qt가 먼저 지우지 않게
    _running.add(task)
    task.signals.done.connect(on_done)  # 시그널 → 받는 함수는 화면 스레드에서 실행된다
    task.signals.failed.connect(on_failed)
    task.signals.done.connect(lambda _result: _running.discard(task))
    task.signals.failed.connect(lambda _reason: _running.discard(task))
    QThreadPool.globalInstance().start(task)
