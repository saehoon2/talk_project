# 하네스톡 서버 이미지. 인증·메시지·업무도우미·웹 포털 네 서버가 같은 이미지를 쓰고, 실행 명령만 다르다.
# 만들기(저장소 맨 위에서): docker build -f deploy/Dockerfile -t harnesstalk .
FROM python:3.14-slim

# 결재 문서 PDF에 쓸 한글 글꼴과, 상태 확인(healthcheck)에 쓸 curl
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-nanum curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY shared ./shared
COPY auth_service ./auth_service
COPY message_server ./message_server
COPY agent_server ./agent_server
COPY web_portal ./web_portal
COPY messenger_client/pyproject.toml ./messenger_client/pyproject.toml
COPY evals ./evals
COPY scripts ./scripts

# 서버에는 데스크톱 앱(PySide6)이 필요 없다: 앱 패키지와 Qt는 설치하지 않는다
RUN uv sync --frozen --no-dev \
    --no-install-package messenger-client \
    --no-install-package pyside6-essentials \
    --no-install-package shiboken6

ENV PATH="/app/.venv/bin:$PATH" \
    HTK_PDF_FONT=/usr/share/fonts/truetype/nanum/NanumGothic.ttf

# 관리자(root)가 아닌 계정으로 실행한다. 영수증 폴더는 그 계정이 쓸 수 있어야 한다
RUN useradd --create-home app && install -d -o app -g app /app/receipts
USER app
EXPOSE 8001 8002 8003 8004
