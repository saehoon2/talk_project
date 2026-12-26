"""작은 부하 테스트: 여러 사람이 동시에 업무도우미에게 말을 걸 때 몇 개를 얼마나 빨리 처리하나.

실행: uv run python scripts/load_test.py --users 20 --seconds 10
      인증 서버 8001과 업무도우미 서버 8003이 켜져 있어야 한다.
      요청 제한에 걸리지 않게 업무도우미 서버를 HTK_RATE_LIMIT=100000으로 켜고 재면
      순수한 처리 속도를 본다.
"""

import argparse
import asyncio
import statistics
import time
from collections import Counter

import httpx

USERS = ["kim", "lee", "park", "choi"]  # 연습용 계정을 돌려 가며 쓴다
QUESTION = "출장 숙박비 한도가 얼마야?"


async def login(client: httpx.AsyncClient, auth_url: str, user: str) -> str:
    body = {"username": user, "password": "harness-demo-1234"}
    resp = await client.post(f"{auth_url}/auth/login", json=body)
    return str(resp.json()["access_token"])


async def worker(
    client: httpx.AsyncClient,
    agent_url: str,
    token: str,
    until: float,
    results: list[tuple[int, float]],
) -> None:
    """정한 시각까지 쉬지 않고 묻는다. (상태 코드, 걸린 초)를 모은다."""
    headers = {"Authorization": f"Bearer {token}"}
    while time.monotonic() < until:
        start = time.monotonic()
        try:
            resp = await client.post(
                f"{agent_url}/agent/chat", json={"text": QUESTION}, headers=headers
            )
            code = resp.status_code
        except httpx.HTTPError:
            code = 0  # 연결 실패·시간 초과
        results.append((code, time.monotonic() - start))


def summary(results: list[tuple[int, float]], seconds: float) -> list[str]:
    ok = sorted(t for code, t in results if code == 200)
    codes = Counter(code for code, _ in results)
    lines = [
        f"요청 {len(results)}개 · 초당 {len(results) / seconds:.1f}개 · 상태 코드 {dict(codes)}"
    ]
    if ok:
        cuts = statistics.quantiles(ok, n=100) if len(ok) > 1 else [ok[0]] * 99
        lines.append(
            f"성공 응답 시간: 중간값 {cuts[49] * 1000:.0f}ms · 95% {cuts[94] * 1000:.0f}ms"
            f" · 99% {cuts[98] * 1000:.0f}ms · 최대 {ok[-1] * 1000:.0f}ms"
        )
    return lines


async def run(users: int, seconds: float, auth_url: str, agent_url: str) -> list[str]:
    limits = httpx.Limits(max_connections=users)
    async with httpx.AsyncClient(timeout=30.0, limits=limits) as client:
        tokens = [await login(client, auth_url, u) for u in USERS]
        results: list[tuple[int, float]] = []
        until = time.monotonic() + seconds
        await asyncio.gather(
            *(
                worker(client, agent_url, tokens[n % len(tokens)], until, results)
                for n in range(users)
            )
        )
    return summary(results, seconds)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--users", type=int, default=20)
    parser.add_argument("--seconds", type=float, default=10)
    parser.add_argument("--auth", default="http://127.0.0.1:8001")
    parser.add_argument("--agent", default="http://127.0.0.1:8003")
    args = parser.parse_args()
    print(f"동시 사용자 {args.users}명 · {args.seconds:.0f}초 · 질문: {QUESTION}")
    for line in asyncio.run(run(args.users, args.seconds, args.auth, args.agent)):
        print(line)


if __name__ == "__main__":
    main()
