"""작업 큐: 오래 걸리는 일(PDF 만들기 등)을 요청 처리와 떼어 뒤에서 한다.

요청은 '할 일'을 넣기만 하고 바로 답한다. 일꾼(worker)이 차례로 꺼내 실행한다.
여러 서버·재시작에도 남는 큐(arq + Redis)는 같은 약속으로 바꿔 끼울 수 있다.
"""

import logging
import queue
import threading
from collections.abc import Callable
from typing import Protocol

Job = Callable[[], object]  # 인자 없이 부르는 함수 하나 (돌려주는 값은 쓰지 않는다)
log = logging.getLogger(__name__)


class JobQueue(Protocol):
    def submit(self, job: Job) -> None: ...


class InlineJobQueue:
    """시험·연습용: 넣는 즉시 그 자리에서 실행한다(뒤로 미루지 않음)."""

    def submit(self, job: Job) -> None:
        job()


class ThreadJobQueue:
    """일꾼 스레드 하나가 줄 선 순서대로 실행한다. 서버를 끄면 남은 일은 사라진다(메모리 큐)."""

    def __init__(self) -> None:
        self._jobs: queue.Queue[Job] = queue.Queue()
        threading.Thread(target=self._work, daemon=True).start()

    def submit(self, job: Job) -> None:
        self._jobs.put(job)

    def join(self) -> None:
        """줄 선 일이 모두 끝날 때까지 기다린다(시험용)."""
        self._jobs.join()

    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            try:
                job()
            except Exception:  # 일 하나가 실패해도 일꾼은 계속 돈다 (실패는 기록)
                log.exception("작업 실패")
            finally:
                self._jobs.task_done()
