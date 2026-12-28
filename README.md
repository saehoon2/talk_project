# 하네스톡 (talk_project)

가상회사의 **사내 메신저 + 업무 AI 에이전트**. 직원끼리 실시간으로 대화하고, 업무도우미에게 규정을 묻고 경비를 청구하면 팀장·재무 결재까지 이어진다. AI가 하는 모든 일은 **하네스**(권한 등급 L0~L4 · 도구 등록부 · 개인정보 가리기 · 감사 로그)를 거치고, 돈이 오가는 일은 사람이 버튼을 눌러야 실행된다.

> 실제 회사·실제 규정이 아니다. 계정·규정 숫자·영수증은 모두 연습용이다.

## 무엇이 되나
| 기능 | 어디서 | 핵심 |
|---|---|---|
| 로그인 | 앱 · 웹 | RS256 토큰(15분) + 리프레시 토큰(14일, 회전) |
| 1:1 채팅 | 앱 | WebSocket · 안 읽은 수 · 읽음 · 접속 상태 · 끊기면 다시 붙기 · PostgreSQL 저장 |
| 규정 질문 | 앱 · 웹 | 키워드 + 임베딩 하이브리드 검색, 근거 조항을 그대로 인용 |
| 경비 청구 | 앱 · 웹 | 영수증 검산·한도는 코드가 계산, 제출은 본인 확인(L2) |
| 결재 | 앱 · 웹 | 팀장 → (예외 건) 재무, 낙관적 락, 결재 이력은 추가만(DB 트리거) |
| 결재 문서 | 웹 | 결재가 끝나면 PDF(문서 번호·지문 SHA-256), 문서함 검색·합본 PDF·CSV |
| 관리자 | 웹 | 감사 로그 조회(관리자), 문서함·일괄 출력(재무·관리자) |
| 데모 보호 | 서버 | 1분 요청 제한, 하루 두뇌 호출 한도 (서버 여러 대면 Redis) |

## 구조
```
앱(PySide6) ─┬─ HTTPS ─ 인증 서버 8001 (auth 스키마, 개인키)
웹(HTMX)  ───┤          메시지 서버 8002 (messaging 스키마, WebSocket)
             │          업무도우미 서버 8003 (agent 스키마, 하네스·슬라이스)
             └─ Caddy ─ 웹 포털 8004 (화면만, DB 없음)
              PostgreSQL 17 + pgvector (스키마·계정을 서버마다 나눔)
```
- 서버끼리는 서로의 코드를 import하지 않는다(`shared` 계약으로만). `make check`의 import-linter가 강제한다.
- 각 서버는 **공개키만으로** 토큰을 검증한다. 개인키는 인증 서버에만 있다.
- 업무 슬라이스(policy_qa · expense · approval · documents)는 서로 모르고, 조립 지점(`agent_server/main.py`)이 잇는다.

## 내 컴퓨터에서 실행
```bash
uv sync
uv run python scripts/dev_keys.py          # 개발용 키 한 쌍
cp .env.example .env && docker compose up -d db
set -a; source .env; set +a

# 처음 한 번만: 표 · 연습용 계정 · 규정 색인
docker compose up -d --wait db            # DB가 준비될 때까지 기다림
for f in auth/001_users auth/002_refresh_tokens; do
  docker compose exec -T db psql -U auth_user -d harnesstalk < infra/db/$f.sql
done
docker compose exec -T db psql -U messaging_user -d harnesstalk < infra/db/messaging/001_chat.sql
for f in 001_agent 002_policy 003_claims 004_documents 005_document_exports; do
  docker compose exec -T db psql -U agent_user -d harnesstalk < infra/db/agent/$f.sql
done
uv run python scripts/seed_users.py
uv run python scripts/index_policies.py

# 터미널마다 먼저: set -a; source .env; set +a
uv run uvicorn --factory auth_service.main:build_app --port 8001     # 터미널 1
uv run uvicorn --factory message_server.main:build_app --port 8002   # 터미널 2
uv run uvicorn --factory agent_server.main:build_app --port 8003     # 터미널 3
uv run uvicorn --factory web_portal.main:build_app --port 8004       # 터미널 4 → http://127.0.0.1:8004
uv run harnesstalk                                                    # 데스크톱 앱
```
연습용 계정: `kim`(직원) · `lee`(팀장) · `park`(재무) · `choi`(관리자), 비밀번호 `harness-demo-1234`.

## 검사·평가·실험
```bash
make check        # ruff · mypy · import-linter · pytest (DB 시험은 HTK_TEST_*_DSN이 있을 때)
make eval         # 정답 세트 16문항: 하네스 켬/끔 비교
uv run python -m agent_server.evaluation_llm   # 같은 문항을 진짜 LLM으로 (OPENAI_API_KEY 필요, 요금 발생)
make experiment   # 비교 실험 → docs/experiment-1.md
uv run python scripts/load_test.py --users 20 --seconds 10
```
결과 숫자는 `docs/checkpoint-2.md`(v1 완료 점검)와 `docs/experiment-1.md`, 진짜 LLM 평가(새 18문항 67% → 96%, 확인 없는 실행 0건)는 `docs/evaluation-llm.md`에 있다.

## 배포
`deploy/`(Dockerfile · compose.prod.yml · Caddyfile · .env.prod.example). EC2 한 대, 밖으로 열린 문은 Caddy(80·443)뿐. 올리기 전 `uv run python scripts/check_deploy.py`.

## 데모 영상·화면 (직접 만들 것)
- `docs/media/app-chat.gif` — 앱 두 개로 채팅(안 읽은 수 → 읽음) 20초
- `docs/media/claim-flow.gif` — 규정 질문 → 청구 확인 → 팀장 승인 → 결과 알림 40초
- `docs/media/web-admin.gif` — 웹에서 감사 로그·결재 문서함·합본 PDF 20초
- 2분 소개 영상 링크

## 설계 결정 기록
`docs/checkpoint-1.md`(4권 점검), `docs/checkpoint-2.md`(v1 완료). 하네스·LLM·슬라이스의 이유는 따라치기 가이드 1~5권에 있다.
