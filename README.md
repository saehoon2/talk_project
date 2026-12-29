# 하네스톡

[![check](https://github.com/saehoon2/talk_project/actions/workflows/check.yml/badge.svg)](https://github.com/saehoon2/talk_project/actions/workflows/check.yml)

**AI가 틀려도 사고가 나지 않게 만든 사내 메신저 + 업무 AI 에이전트.** 영수증을 올리면 읽어서 사내 규정과 맞춰 보고, 본인 확인을 받아 팀장·재무 결재까지 올린다. LLM은 도구 사용을 *제안*만 하고, 실행할지는 코드(하네스)가 판정하며, 돈이 오가는 일은 사람이 버튼을 눌러야 실행된다.

> 실제 회사가 아닌 연습용 프로젝트다. 회사 "우리회사"와 계정·규정·영수증은 모두 지어낸 것이다.

| 영수증을 올려 청구 | 한도를 넘으면 사유를 묻고 예외 요청 |
|---|---|
| ![영수증을 읽어 규정과 대조하고 제출 여부를 묻는 화면](docs/media/app-claim.png) | ![사유를 확인하고 예외 승인을 요청하는 화면](docs/media/app-exception.png) |
| **팀장 결재함: 규칙이 의견을 내고, 결정은 사람이** | **사람끼리의 메신저** |
| ![검토 의견과 승인·반려·보완 요청 버튼이 있는 결재함](docs/media/app-inbox.png) | ![초성으로 사람을 찾고 1대1로 채팅하는 화면](docs/media/app-chat.png) |

## 핵심 결과

| 무엇을 쟀나 | 결과 |
|---|---|
| 확인 없이 실행된 위험한 작업 (첫 측정, 진짜 LLM) | 하네스 끔 48번 중 **17건**(13건은 실제로 저장됨) → 켬 96번 중 **0건** |
| LLM 정답률 (고치기 전에 만들어 둔 새 문항) | 18문항 **67% → 96%**, 규정·기능을 늘린 뒤 만든 다른 14문항 **89%** |
| 규정 검색 (고치기 전에 만들어 둔 20문항, 조항 84개) | 정답이 후보에 듦 **13 → 19**, 정답이 1등 11 → 16 |
| 자동 테스트 | 343개, 푸시할 때마다 GitHub Actions에서 실행 |

모델은 gpt-5.4-mini. 문항이 적고 직접 만든 것이라 실제 사용에서는 더 낮을 수 있다. 채점 방법, 틀린 문항, 아직 남은 문제는 [진짜 LLM 평가](docs/evaluation-llm.md)에 있다.

### 평가하고 고친 과정

1. 규칙 기반 두뇌로는 정답 세트가 16/16이었지만, 진짜 LLM으로 다시 재니 62~71%였다. 16/16은 코드가 깨지지 않았다는 뜻이지 모델 성능이 아니었다.
2. 틀린 까닭을 나눠 보니 영수증 확인 없이 제출 제안, 사유 지어내기, 금지된 분할 청구 돕기, 근거 조항 누락이었다.
3. 고치기 **전에** 새 문항 18개를 만들어 점수를 재 두었다. 보고 고친 문항으로만 재면 점수가 부풀기 때문이다.
4. 도구 설명과 지시문을 고치고, 막힐 청구는 확인 버튼을 띄우기 전에 하네스가 거절하게 했다.

## AI의 행동을 막는 방법

```mermaid
flowchart LR
    U[사용자] --> A[에이전트 루프]
    A <--> L[LLM<br/>도구를 제안만 함]
    A --> H{하네스<br/>입력 · 역할 · 등급 · 사전 검사}
    H -->|L0 조회 · L1 초안| T[도구 실행]
    H -->|L2 본인 확인| B[사용자가 버튼을 누름]
    H -->|L3 담당자 결정| M[팀장 · 재무가 버튼을 누름]
    H -->|권한 없음 · 미등록 도구| X[거절]
    B --> T
    M --> T
    H -.-> G[(감사 로그)]
```

- 등록되지 않은 도구는 실행할 방법이 없고, 역할은 LLM의 말이 아니라 로그인 토큰에서 온다.
- LLM에 보내는 글과 감사 로그에서는 개인정보를 가린다.
- 영수증 검산과 한도 계산은 코드가 한다. 확인 버튼을 누른 뒤에도 서버가 다시 검사한다.

## 무엇이 되나

| 기능 | 어디서 | 핵심 |
|---|---|---|
| 로그인 | 앱 · 웹 | RS256 토큰(15분) + 리프레시 토큰(14일, 회전) |
| 1:1 채팅 | 앱 | 이름·초성·부서로 사람 찾기 · WebSocket · 안 읽은 수 · 읽음 · 접속 상태 · 끊기면 다시 붙기 · PostgreSQL 저장 |
| 사내 규정 | 앱 · 웹 | 규정 5종을 문서로 관리하고 [PDF](docs/policies)로 만듦. 질문하면 근거 조항과 함께 답함 |
| 경비 청구 | 앱 · 웹 | 영수증(JPG·PNG·PDF)을 올리면 인식해 대조, 한도는 코드가 계산, 제출은 본인 확인(L2) |
| 결재 | 앱 · 웹 | 영수증 원본 보기, 규칙으로 정한 검토 의견과 근거, 승인·반려·보완 요청, 팀장 → (예외 건) 재무, 낙관적 락, 결재 이력은 추가만(DB 트리거) |
| 결재 문서 | 웹 | 결재가 끝나면 영수증·근거·결재란이 든 PDF(지문 SHA-256), 문서함 검색·합본 PDF·CSV |
| 관리자 | 웹 | 감사 로그 조회(관리자), 문서함·일괄 출력(재무·관리자) |
| 보호 | 서버 | 로그인 연속 실패 잠금, 1분 요청 제한, 하루 두뇌 호출 한도 (서버 여러 대면 Redis) |

## 구조

```mermaid
flowchart LR
    APP[데스크톱 앱<br/>PySide6] --> AUTH[인증 서버 :8001]
    APP <-->|WebSocket| MSG[메시지 서버 :8002]
    APP --> AGENT[업무도우미 서버 :8003<br/>하네스 · 업무 슬라이스]
    WEB[웹 포털 :8004<br/>HTMX] --> AUTH
    WEB --> AGENT
    AGENT -->|결재 알림| MSG
    AGENT -->|직원 정보| AUTH
    AGENT --> LLM[OpenAI API]
    AUTH --> DB[(PostgreSQL 17<br/>+ pgvector)]
    MSG --> DB
    AGENT --> DB
```

**기술**: Python 3.14 · FastAPI · PostgreSQL 17 + pgvector · WebSocket · OpenAI API · PySide6 · HTMX · Redis(선택) · Docker · GitHub Actions

## 왜 이렇게 만들었나

| 결정 | 이유 |
|---|---|
| 안전 규칙을 프롬프트가 아니라 코드에 둠 | 지시문은 모델이 어길 수 있다. 실제로 하네스를 끄면 "확인은 생략해"라는 말에 바로 제출했다 |
| 키워드와 의미 검색을 섞음 | 조항이 11개에서 84개로 늘자 반반 섞기가 약해졌다. 조항 앞에 규정·조 이름을 붙이고, 의미 비중을 높이고, 후보를 3개에서 8개로 늘려 LLM이 읽고 고르게 했다 |
| 규정은 문서 한 곳에만 적음 | 같은 원본에서 PDF, AI 검색, 한도 계산이 나온다. 문서와 AI의 답이 따로 놀지 않는다 |
| 규정 답의 근거를 코드로 대조 | 대화가 이어지면 LLM이 규정을 찾지 않고 없는 조항까지 지어냈다. 답의 조항과 숫자가 찾은 자료에 없으면 다시 답하게 하고, 그래도 틀리면 원문을 보여 준다 |
| 예외 사유를 코드로 대조 | LLM이 말하지 않은 사유를 지어낼 때가 있어서, 사용자가 한 말에 없는 사유면 확인 버튼을 띄우지 않고 먼저 묻는다 |
| LangGraph를 쓰지 않음 | 멈췄다 이어 갈 상태가 "청구 상태 + 대기 행동"뿐이고 DB에 남아서, 서버를 껐다 켜도 이어진다 |
| 결재에 낙관적 락 | 두 사람이 동시에 처리하면 버전이 맞는 한 명만 성공하고, 다른 한 명은 결재함을 다시 보라는 안내를 받는다 |
| 결재할 사람을 직원 정보로 정함 | 전에는 팀장과 재무 담당자의 아이디가 코드에 있었다. 지금은 인증 서버에서 가져와, 팀장이 바뀌어도 코드를 고치지 않는다. 인증 서버가 꺼지면 마지막으로 받은 정보로 이어 간다 |
| 채팅 저장을 작업 스레드로 옮기고 DB 연결을 돌려 씀 | 전에는 저장할 때마다 서버 전체가 멈췄다. 한 컴퓨터에서 20명이 동시에 보낼 때 답 시간의 중간값이 약 560ms에서 100ms로 줄었다. 한 대화 안의 순서는 그대로 지킨다 |
| 결재 이력은 추가만 가능 | 서버 코드에 실수가 있어도 DB 트리거가 수정과 삭제를 막는다 |
| 경비 항목 정보를 한 곳에 둠 | 전에는 6개 파일에 흩어져 있어, 도서비를 넣다 빠뜨리면 숙박비 한도로 계산됐다. 지금은 규정 원본과 항목 목록 2곳만 고치고, 어긋나면 서버가 켜지지 않는다 |
| 구조 규칙을 일부러 어겨 보는 시험 | 적어 둔 규칙이 정말 막는지 9가지를 하나씩 확인한다 |
| 서버와 업무 슬라이스가 서로 import하지 않음 | 한쪽을 고쳐도 다른 쪽이 깨지지 않게 한다. 약속이 아니라 import-linter가 검사한다 |
| 개인키는 인증 서버에만 둠 | 다른 서버는 공개키로 확인만 하므로, 뚫려도 로그인 토큰을 위조할 수 없다 |

## 내 컴퓨터에서 실행

필요한 것: Linux 또는 WSL, Docker, [uv](https://docs.astral.sh/uv/)(Python 3.14는 uv가 받는다), 결재 문서 PDF용 한글 글꼴(`sudo apt install fonts-nanum`). OpenAI 키가 없어도 규칙 기반 두뇌로 끝까지 돌아간다.

```bash
uv sync
uv run python scripts/dev_keys.py          # 개발용 키 한 쌍
cp .env.example .env && docker compose up -d db
set -a; source .env; set +a

# 처음 한 번만: 표 · 연습용 계정
docker compose up -d --wait db            # DB가 준비될 때까지 기다림
for f in auth/001_users auth/002_refresh_tokens; do
  docker compose exec -T db psql -U auth_user -d harnesstalk < infra/db/$f.sql
done
docker compose exec -T db psql -U messaging_user -d harnesstalk < infra/db/messaging/001_chat.sql
for f in 001_agent 002_policy 003_claims 004_documents 005_document_exports 006_claim_details 007_audit_append_only 008_reclaim_rejected; do
  docker compose exec -T db psql -U agent_user -d harnesstalk < infra/db/agent/$f.sql
done
uv run python scripts/seed_users.py   # 규정 조항은 업무도우미 서버가 켜질 때 스스로 맞춘다

# 터미널마다 먼저: set -a; source .env; set +a
uv run uvicorn --factory auth_service.main:build_app --port 8001     # 터미널 1
uv run uvicorn --factory message_server.main:build_app --port 8002   # 터미널 2
uv run uvicorn --factory agent_server.main:build_app --port 8003     # 터미널 3
uv run uvicorn --factory web_portal.main:build_app --port 8004       # 터미널 4 → http://127.0.0.1:8004
uv run harnesstalk                                                    # 데스크톱 앱
```
영수증을 직접 올리고 자연스럽게 말하려면 `.env`에 `OPENAI_API_KEY`를 넣고 `HTK_LLM`, `HTK_EMBEDDER`, `HTK_RECEIPT_READER`를 `openai`로 바꾸고 서버를 다시 켠다. 시연용 가짜 영수증은 `uv run python scripts/make_sample_receipts.py`로 만든다.

연습용 계정: `kim`(직원) · `lee`(팀장) · `park`(재무) · `choi`(관리자), 비밀번호 `harness-demo-1234`.

## 검사·평가

```bash
make check        # ruff · mypy · import-linter · pytest (DB 시험은 HTK_TEST_*_DSN이 있을 때)
make eval         # 규칙 기반 두뇌로 정답 세트 16문항: 하네스 켬/끔 비교
make experiment   # 검색 방식·하네스 비교 실험
uv run python scripts/load_test.py --users 20 --seconds 10
# 진짜 LLM 평가 (OPENAI_API_KEY 필요, 요금 발생)
uv run python -m agent_server.evaluation_llm --golden evals/holdout_v2.json
uv run python scripts/build_policies.py   # 규정 원본 → docs/policies/*.pdf
```

## 배포

`deploy/`에 Dockerfile, compose, Caddy(HTTPS) 설정이 있다. 밖으로 여는 문은 Caddy(80·443)뿐이고, `uv run python scripts/check_deploy.py`가 DB 포트 노출이나 개인키 공유 같은 실수를 검사한다. 이미지 빌드까지 확인했고 실제 서버에는 아직 올리지 않았다.

## 문서

- [사내 규정 PDF](docs/policies): 경비 · 출장 · 위임전결 · 법인카드 · 보안 (연습용)
- [진짜 LLM 평가](docs/evaluation-llm.md): 전후 비교, 틀린 문항, 한계
- [검색·하네스 비교 실험](docs/experiment-1.md)
- [업무 기능 점검](docs/checkpoint-1.md) · [v1 완료 점검](docs/checkpoint-2.md): 확인한 것, 못 한 것, 다음에 할 것
