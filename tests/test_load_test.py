"""부하 테스트 요약 시험: 결과 목록을 넣으면 개수·초당 요청·백분위 응답 시간을 계산한다."""

import sys

sys.path.insert(0, "scripts")
from load_test import summary  # noqa: E402


def test_요약은_성공한_응답만으로_시간을_잰다() -> None:
    results = [(200, n / 1000) for n in range(1, 101)] + [(429, 0.001)] * 10
    head, times = summary(results, seconds=10)
    assert head == "요청 110개 · 초당 11.0개 · 상태 코드 {200: 100, 429: 10}"
    assert times.startswith("성공 응답 시간: 중간값 50ms · 95% 96ms")  # 백분위는 사이값으로 계산
    assert times.endswith("최대 100ms")
