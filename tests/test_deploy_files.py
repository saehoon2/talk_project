"""배포 파일 점검 시험: 지금 파일은 통과하고, 일부러 틀리게 바꾼 파일은 잡아낸다."""

import sys
from pathlib import Path

sys.path.insert(0, "scripts")  # scripts 폴더의 점검 함수를 가져오려고
from check_deploy import check_caddy, check_compose, check_dockerfile  # noqa: E402

COMPOSE = Path("deploy/compose.prod.yml").read_text(encoding="utf-8")
CADDY = Path("deploy/Caddyfile").read_text(encoding="utf-8")
DOCKER = Path("deploy/Dockerfile").read_text(encoding="utf-8")


def test_지금의_배포_파일은_통과한다() -> None:
    assert check_compose(COMPOSE) == []
    assert check_caddy(CADDY) == []
    assert check_dockerfile(DOCKER) == []


def test_DB_포트를_밖에_열면_잡는다() -> None:
    broken = COMPOSE.replace("  db:\n    image", '  db:\n    ports: ["5432:5432"]\n    image', 1)
    assert check_compose(broken) == ["db: 밖으로 포트를 열면 안 됩니다 (Caddy만 80·443)"]


def test_개인키를_다른_서버에_주면_잡는다() -> None:
    broken = COMPOSE.replace(
        "./keys/public.pem:/app/.keys/public.pem:ro", "./keys:/app/.keys:ro", 1
    )
    assert check_compose(broken) == [
        "message: 개인키가 든 keys 폴더 전체를 받으면 안 됩니다 (공개키만)"
    ]


def test_notify를_밖에_열거나_USER가_없으면_잡는다() -> None:
    broken = CADDY.replace(
        "\thandle {\n", "\thandle /notify {\n\t\treverse_proxy message:8002\n\t}\n\thandle {\n"
    )
    assert check_caddy(broken) == [
        "Caddyfile: /notify는 밖에 열면 안 됩니다 (서버끼리·웹 포털만 씀)"
    ]
    assert check_dockerfile(DOCKER.replace("USER app\n", "")) == [
        "Dockerfile: USER가 없습니다 (관리자 계정으로 실행됨)"
    ]


def test_영수증_폴더가_없거나_쓸_수_없으면_잡는다() -> None:
    broken = COMPOSE.replace(
        "      - receipts:/app/receipts", "      # - receipts:/app/receipts", 1
    )
    assert check_compose(broken) == [
        "agent: 영수증 폴더(/app/receipts)가 없습니다 (새로 만들면 영수증이 사라짐)"
    ]
    assert check_dockerfile(DOCKER.replace("install -d -o app", "install -d")) == [
        "Dockerfile: app 계정이 쓸 수 있는 /app/receipts가 없습니다"
    ]
