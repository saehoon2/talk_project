"""조립 지점: 설정(환경 변수)을 읽어 저장소·두뇌·하네스·슬라이스·앱을 만들어 끼운다.

실행: uv run uvicorn --factory agent_server.main:build_app --port 8003
"""

import logging
import os
import threading
import time
from pathlib import Path

import httpx
import psycopg
import redis
from fastapi import FastAPI

from agent_server.admin_api import create_admin_router
from agent_server.api import create_app
from agent_server.brain import WorkRuleLLM
from agent_server.core.agent.loop import Agent, describe
from agent_server.core.agent.memory import MemoryConversations
from agent_server.core.agent.pending import MemoryPendingStore, PendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.guard import BudgetLLM, Counter, MemoryCounter, RateLimiter, RedisCounter
from agent_server.core.harness.registry import ToolRegistry
from agent_server.core.harness.runner import Harness
from agent_server.core.jobs import ThreadJobQueue
from agent_server.core.llm.base import LLM
from agent_server.core.llm.openai_llm import DEFAULT_MODEL, OpenAILLM
from agent_server.core.llm.traced import TracedLLM
from agent_server.core.notify import Notifier
from agent_server.core.tracing import LangfuseTracer
from agent_server.notifier_http import HttpNotifier
from agent_server.people_http import HttpPeople
from agent_server.pg_store import PostgresAuditLog, PostgresPendingStore
from agent_server.slices.approval import tools as approval
from agent_server.slices.approval.org import SAMPLE_ORG, Org, PeopleError
from agent_server.slices.approval.pg_store import PostgresClaimStore
from agent_server.slices.approval.store import Claim, ClaimStore, HistoryEntry, MemoryClaimStore
from agent_server.slices.approval.workflow import FINAL, ApprovalService, OnFinal
from agent_server.slices.demo import tools as demo
from agent_server.slices.documents.pg_store import PostgresDocumentStore
from agent_server.slices.documents.service import DocumentService
from agent_server.slices.documents.store import (
    DecidedClaim,
    DocumentStore,
    HistoryLine,
    MemoryDocumentStore,
    Scan,
)
from agent_server.slices.expense import tools as expense
from agent_server.slices.expense.reader_openai import OpenAIReceiptReader
from agent_server.slices.expense.receipt import ReceiptReader, SampleReceiptReader
from agent_server.slices.expense.uploads import ReceiptBox
from agent_server.slices.policy_qa import tools as policy_qa
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.embed_openai import EmbeddingError, OpenAIEmbedder
from agent_server.slices.policy_qa.grounding import PolicyGrounding
from agent_server.slices.policy_qa.pg_index import PostgresPolicyIndex
from agent_server.slices.policy_qa.search import (
    Embedder,
    HashEmbedder,
    MemoryPolicyIndex,
    PolicyIndex,
)
from agent_server.work_api import create_work_router

log = logging.getLogger("uvicorn.error")  # 서버를 켠 터미널에 보이게
RECOVERY_TRIES, RECOVERY_WAIT = 30, 10.0  # 빠진 문서를 만들기 전에 인증 서버를 5분까지 기다린다


def build_app() -> FastAPI:
    public_key = Path(os.environ.get("HTK_PUBLIC_KEY", ".keys/public.pem")).read_bytes()

    dsn = os.environ.get("HTK_AGENT_DSN")  # 있으면 PostgreSQL, 없으면 메모리
    audit: PostgresAuditLog | MemoryAuditLog  # 쓰기(AuditLog)와 읽기(AuditReader)를 모두 지킨다
    pending: PendingStore
    claims: ClaimStore
    index: PolicyIndex
    documents_store: DocumentStore
    embedder = build_embedder()
    if dsn:
        audit = PostgresAuditLog(dsn)
        pending = PostgresPendingStore(dsn)
        claims = PostgresClaimStore(dsn)
        index = synced_index(dsn, embedder)
        documents_store = PostgresDocumentStore(dsn)
    else:
        audit = MemoryAuditLog()
        pending = MemoryPendingStore()
        claims = MemoryClaimStore()
        index = MemoryPolicyIndex(CLAUSES, embedder)
        documents_store = MemoryDocumentStore()

    message_url = os.environ.get("HTK_MESSAGE_URL", "http://127.0.0.1:8002")
    notify_key = os.environ.get("HTK_NOTIFY_KEY", "")
    notifier = HttpNotifier(
        httpx.Client(base_url=message_url, timeout=httpx.Timeout(5.0, connect=3.0)), notify_key
    )

    org = build_org(notify_key)
    receipts = build_receipts()

    def find_scan(claim: DecidedClaim) -> Scan | None:
        found = receipts.original(claim.receipt_id, claim.user_id)
        return Scan(*found) if found else None

    documents = DocumentService(documents_store, audit, ThreadJobQueue(), find_scan)
    on_final = document_hook(documents, org)
    recovery = (claims, documents, org)
    threading.Thread(target=recover_when_ready, args=recovery, daemon=True).start()
    registry = build_registry(notifier, claims, index, receipts, org, on_final)
    harness = Harness(registry, audit)
    counter = build_counter()
    llm = build_llm()
    daily_calls = int(os.environ.get("HTK_DAILY_LLM_CALLS", "0"))  # 0 = 한도 없음
    if daily_calls:
        llm = BudgetLLM(llm, counter, daily_calls)
    memory = MemoryConversations()
    agent = Agent(llm, harness, describe(registry), pending, memory=memory, check=PolicyGrounding())
    limit = int(os.environ.get("HTK_RATE_LIMIT", "20"))  # 한 사람이 1분에 보낼 수 있는 말 수
    limiter = RateLimiter(counter, limit, 60)
    app = create_app(public_key, agent, org, limiter)
    app.include_router(create_admin_router(public_key, audit, documents))
    app.include_router(create_work_router(public_key, harness, receipts, org, limiter))
    return app


def build_registry(
    notifier: Notifier,
    claims: ClaimStore,
    index: PolicyIndex,
    reader: ReceiptReader,
    org: Org,
    on_final: OnFinal | None = None,
) -> ToolRegistry:
    """슬라이스를 꽂는 곳. 경비 슬라이스의 제출 창구로 결재 슬라이스의 서비스를 넘겨 둘을 잇는다."""
    registry = ToolRegistry()
    desk = ApprovalService(claims, notifier, org, on_final)
    demo.register(registry, notifier)
    policy_qa.register(registry, index)
    expense.register(registry, reader, desk)
    approval.register(registry, desk)
    return registry


def document_hook(documents: DocumentService, org: Org) -> OnFinal:
    """결재 슬라이스의 청구·이력을 문서 슬라이스의 형식으로 바꿔 넘긴다 (두 슬라이스를 잇는 곳)."""

    def on_final(claim: Claim, history: list[HistoryEntry]) -> None:
        lines = tuple(
            HistoryLine(h.at, h.action, h.actor, h.from_status, h.to_status, h.comment)
            for h in history
        )
        decided = DecidedClaim(
            claim.claim_no,
            claim.user_id,
            claim.dept,
            claim.category,
            claim.amount,
            claim.reason,
            claim.exception,
            claim.status,
            lines[-1].at,
            lines,
            claim.receipt_id,
            claim.details,
            {u: org.name(u) for u in (claim.user_id, *(h.actor for h in lines))},
        )
        documents.claim_decided(decided)

    return on_final


def recover_documents(claims: ClaimStore, documents: DocumentService, on_final: OnFinal) -> None:
    """켜질 때 빠진 결재 문서를 다시 만든다. 결재 직후 서버가 꺼졌으면 문서가 없을 수 있다."""
    try:
        decided = {c.claim_no: c for c in claims.list_where(statuses=FINAL)}
        for claim_no in documents.without_document(list(decided)):
            if history := claims.history(claim_no):
                log.warning("빠진 결재 문서를 다시 만듭니다: %s", claim_no)
                on_final(decided[claim_no], history)
    except psycopg.Error as exc:
        log.warning("빠진 결재 문서를 확인하지 못했습니다 (%s)", exc)


def recover_when_ready(claims: ClaimStore, documents: DocumentService, org: Org) -> None:
    """문서에는 이름이 들어가고 나중에 고칠 수 없다. 인증 서버가 켜질 때까지 기다렸다 만든다."""
    for _ in range(RECOVERY_TRIES):
        try:
            org.name("")
        except PeopleError:
            time.sleep(RECOVERY_WAIT)
            continue
        return recover_documents(claims, documents, document_hook(documents, org))
    log.warning("직원 정보를 얻지 못해 빠진 결재 문서를 확인하지 못했습니다")


def build_org(service_key: str) -> Org:
    """직원 정보는 인증 서버에서 가져온다. 서버끼리 쓰는 열쇠가 없으면 연습용 직원을 쓴다."""
    if not service_key:
        log.warning("HTK_NOTIFY_KEY가 없어 연습용 직원 정보로 켭니다")
        return SAMPLE_ORG
    url = os.environ.get("HTK_AUTH_URL", "http://127.0.0.1:8001")
    http = httpx.Client(base_url=url, timeout=httpx.Timeout(5.0, connect=3.0))
    return Org(HttpPeople(http, service_key))


def build_counter() -> Counter:
    """HTK_REDIS_URL이 있으면 Redis(서버 여러 대가 함께 셈), 없으면 메모리."""
    url = os.environ.get("HTK_REDIS_URL")
    return RedisCounter(redis.Redis.from_url(url)) if url else MemoryCounter()


def build_embedder() -> Embedder:
    if os.environ.get("HTK_EMBEDDER", "hash") == "openai":
        return OpenAIEmbedder(httpx.Client(timeout=30.0), os.environ["OPENAI_API_KEY"])
    return HashEmbedder()


def synced_index(dsn: str, embedder: Embedder) -> PostgresPolicyIndex:
    """켜질 때 DB의 조항을 규정 원본과 맞춘다. 실패해도 결재는 써야 하니 켜기는 계속한다."""
    index = PostgresPolicyIndex(dsn, embedder)
    try:
        if count := index.sync(CLAUSES):
            log.warning("규정이 바뀌어 조항 %d개를 다시 넣었습니다", count)
    except (EmbeddingError, psycopg.Error) as exc:
        log.warning("규정 조항을 맞추지 못했습니다 (%s). 규정 검색이 안 될 수 있습니다", exc)
    return index


def build_receipts() -> ReceiptBox:
    """올린 영수증은 OpenAI 판독기로 읽고, 연습용 번호(r-1124 등)는 연습용 판독기로 읽는다."""
    reader = build_reader()
    files = reader if isinstance(reader, OpenAIReceiptReader) else None
    root = Path(os.environ.get("HTK_RECEIPT_DIR", "receipts"))
    return ReceiptBox(root, SampleReceiptReader(), files)


def build_reader() -> ReceiptReader:
    if os.environ.get("HTK_RECEIPT_READER", "sample") == "openai":
        model = os.environ.get("HTK_OPENAI_MODEL", DEFAULT_MODEL)
        images = Path(os.environ.get("HTK_RECEIPT_DIR", "receipts"))
        return OpenAIReceiptReader(
            httpx.Client(timeout=60.0), os.environ["OPENAI_API_KEY"], model, images
        )
    return SampleReceiptReader()


def build_llm() -> LLM:
    """HTK_LLM=rules(기본, 업무 규칙 두뇌) 또는 openai. LANGFUSE_HOST가 있으면 추적을 켠다."""
    llm: LLM
    if os.environ.get("HTK_LLM", "rules") == "openai":
        model = os.environ.get("HTK_OPENAI_MODEL", DEFAULT_MODEL)
        llm = OpenAILLM(httpx.Client(timeout=60.0), os.environ["OPENAI_API_KEY"], model)
    else:
        model = "rules"
        llm = WorkRuleLLM()
    host = os.environ.get("LANGFUSE_HOST")
    if not host:
        return llm
    auth = (os.environ["LANGFUSE_PUBLIC_KEY"], os.environ["LANGFUSE_SECRET_KEY"])
    tracer = LangfuseTracer(httpx.Client(base_url=host, auth=auth, timeout=5.0))
    return TracedLLM(llm, tracer, model)
