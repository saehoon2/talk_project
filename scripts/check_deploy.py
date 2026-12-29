"""배포 파일 점검: 올리기 전에 '보안상 꼭 지켜야 할 것'을 글자로 확인한다 (Docker 없이도 돈다).

실행: uv run python scripts/check_deploy.py
결과: 문제가 없으면 '배포 파일 점검 통과', 있으면 문제 목록과 종료 코드 1
"""

import sys
from pathlib import Path
from typing import Any

import yaml

DEPLOY = Path("deploy")
APPS = ("auth", "message", "agent", "web")
RECEIPTS = "/app/receipts"


def check_compose(text: str) -> list[str]:
    compose: dict[str, Any] = yaml.safe_load(text)
    services: dict[str, Any] = compose["services"]
    problems = []
    for name, service in services.items():
        if service.get("ports") and name != "caddy":
            problems.append(f"{name}: 밖으로 포트를 열면 안 됩니다 (Caddy만 80·443)")
    for name in APPS:
        command = services[name]["command"]
        if "--proxy-headers" not in command:
            problems.append(f"{name}: --proxy-headers가 없습니다 (진짜 접속 주소를 못 봄)")
        mounts = " ".join(services[name].get("volumes", []))
        if name != "auth" and "./keys:" in mounts:
            problems.append(f"{name}: 개인키가 든 keys 폴더 전체를 받으면 안 됩니다 (공개키만)")
    if services["web"].get("environment", {}).get("HTK_SECURE_COOKIE") != "1":
        problems.append("web: HTK_SECURE_COOKIE가 1이 아닙니다 (HTTPS 쿠키)")
    agent_mounts = [str(m).split(":") for m in services["agent"].get("volumes", [])]
    if RECEIPTS not in [m[1] for m in agent_mounts]:
        problems.append(f"agent: 영수증 폴더({RECEIPTS})가 없습니다 (새로 만들면 영수증이 사라짐)")
    if "HTK_AUTH_URL" not in services["agent"].get("environment", {}):
        problems.append("agent: HTK_AUTH_URL이 없습니다 (직원 정보를 못 가져와 결재가 안 됨)")
    if "healthcheck" not in services["db"]:
        problems.append("db: healthcheck가 없습니다 (DB가 준비되기 전에 서버가 켜짐)")
    return problems


def check_caddy(text: str) -> list[str]:
    problems = []
    for path in ("/notify", "/staff", "/admin", "/documents"):
        if f"handle {path}" in text:
            problems.append(f"Caddyfile: {path}는 밖에 열면 안 됩니다 (서버끼리·웹 포털만 씀)")
    for path in ("/auth/*", "/ws", "/agent/*"):
        if f"handle {path}" not in text:
            problems.append(f"Caddyfile: {path} 경로가 없습니다")
    return problems


def check_dockerfile(text: str) -> list[str]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    problems = []
    if not lines or not lines[0].startswith("FROM python:3.14"):
        problems.append("Dockerfile: 첫 명령이 FROM python:3.14…가 아닙니다")
    if not any(ln.startswith("USER ") and ln != "USER root" for ln in lines):
        problems.append("Dockerfile: USER가 없습니다 (관리자 계정으로 실행됨)")
    if not any("install -d -o app" in ln and RECEIPTS in ln for ln in lines):
        problems.append(f"Dockerfile: app 계정이 쓸 수 있는 {RECEIPTS}가 없습니다")
    if not any("uv sync --frozen --no-dev" in ln for ln in lines):
        problems.append("Dockerfile: uv sync --frozen --no-dev가 없습니다 (잠금 파일대로 설치)")
    return problems


def main() -> int:
    problems = (
        check_compose((DEPLOY / "compose.prod.yml").read_text(encoding="utf-8"))
        + check_caddy((DEPLOY / "Caddyfile").read_text(encoding="utf-8"))
        + check_dockerfile((DEPLOY / "Dockerfile").read_text(encoding="utf-8"))
    )
    for problem in problems:
        print("문제:", problem)
    print("배포 파일 점검 통과" if not problems else f"문제 {len(problems)}건")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
