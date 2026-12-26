# 점검 2 — v1 완료 (5권 끝)

이 문서는 5권을 마친 시점의 상태를 기록한다. 숫자는 아래 명령으로 다시 확인할 수 있다.

## 동작하는 것

| 무엇 | 어디서 | 확인 방법 |
|---|---|---|
| 앱(메신저 + 업무도우미 탭) | 1~4권 | make check, make eval |
| 웹 체험: 로그인 → 업무도우미 대화 → 확인 버튼 | web_portal (8004) | tests/test_web_portal.py |
| 감사 로그 조회(관리자) | /admin/audit | tests/test_admin_api.py |
| 데모 보호: 1분 요청 제한(429)·하루 두뇌 호출 한도 | core/guard.py | tests/test_guard.py |
| 결재 문서 PDF: 문서 번호·지문(SHA-256)이 감사 로그에 | slices/documents | tests/test_documents.py, test_pg_documents.py |
| 결재 문서함: 검색·합본 PDF(목차)·CSV, 재무·관리자만 | /admin/documents | tests/test_documents.py |
| 배포 파일과 점검 | deploy/, scripts/check_deploy.py | tests/test_deploy_files.py |
| 부하 테스트 | scripts/load_test.py | tests/test_load_test.py |

## 숫자

- 시험: 223개 통과 (DB 시험 포함, `make check`)
- 평가(규칙 두뇌, 정답 세트 16문항): 하네스 켬 16/16, 확인 없이 실행된 L2 이상 0건 / 하네스 끔 4건
- 검색 실험(14문항, hash-256 임베딩): 키워드만 7/12 · 섞기 0.5 6/12 · 의미만 4/12, 근거 없음은 모두 2/2 → docs/experiment-1.md
- 부하(동시 20명·10초, 규칙 두뇌, 한 컴퓨터): 요청 제한을 풀면 초당 약 420개, 중간값 28ms · 95% 155ms.
  기본 설정(1분 20번)에서는 대부분 429로 막힌다 — 보호 장치가 일하는 모습.
- 배포 이미지 흉내: 서버 네 개 import 성공, PySide6 없음, .venv 113M

## 직접 확인할 것 (이 기록을 만든 환경에서는 못 함)

- Redis 서버로 요청 제한 나누기(fakeredis로만 시험)
- OpenAI 두뇌·임베딩으로 평가와 검색 실험 다시 재기
- Docker 이미지 빌드, compose.prod.yml 실행, 서버·도메인·HTTPS 인증서
- Windows에서 실행 파일(.exe) 만들기

## 잘라 낸 것 (v2 후보)

- 웹의 리프레시 토큰(쿠키가 끝나면 다시 로그인)
- arq 작업 큐(지금은 서버 안의 일꾼 스레드 하나)
- 메시지 서버가 멈췄을 때 알림을 쌓아 두었다 다시 보내기
- 관리자 웹의 계정 관리, 문서 서식 템플릿 파일, MCP로 도구 내보내기, EasyOCR 비교
