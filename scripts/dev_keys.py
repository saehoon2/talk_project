"""개발용 RS256 키 한 쌍을 .keys/ 폴더에 만든다.

.keys/는 .gitignore에 있어 GitHub에 올라가지 않는다.

실행: uv run python scripts/dev_keys.py
"""

from pathlib import Path

from auth_service.keys import generate_key_pair

KEYS = Path(".keys")


def main() -> None:
    KEYS.mkdir(exist_ok=True)
    private_pem, public_pem = generate_key_pair()
    (KEYS / "private.pem").write_bytes(private_pem)
    (KEYS / "private.pem").chmod(0o600)  # 나만 읽을 수 있게
    (KEYS / "public.pem").write_bytes(public_pem)
    print("만들었습니다:", KEYS / "private.pem", KEYS / "public.pem")


if __name__ == "__main__":
    main()
