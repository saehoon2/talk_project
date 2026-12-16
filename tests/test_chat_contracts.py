import pytest
from pydantic import ValidationError
from shared.chat import MessageEvent, ReadEvent, SendEvent, client_event, server_event


def test_type_칸을_보고_알맞은_모델로_읽는다() -> None:
    event = client_event.validate_json(
        '{"type": "send", "to": "lee", "body": "안녕", "client_id": "a1"}'
    )
    assert isinstance(event, SendEvent)
    assert event.to == "lee"
    assert isinstance(
        client_event.validate_json('{"type":"read","conversation_id":1,"up_to":5}'), ReadEvent
    )


def test_모르는_type은_거절한다() -> None:
    with pytest.raises(ValidationError):
        client_event.validate_json('{"type": "delete_all"}')


def test_빈_메시지와_틀린_아이디는_거절한다() -> None:
    with pytest.raises(ValidationError):
        SendEvent(to="lee", body="", client_id="a1")
    with pytest.raises(ValidationError):
        SendEvent(to="LEE!", body="안녕", client_id="a1")


def test_서버_이벤트도_JSON으로_오가고_그대로_돌아온다() -> None:
    raw = (
        '{"type":"message","client_id":null,"message":{"id":7,"conversation_id":1,'
        '"sender":"kim","body":"회의 3시","sent_at":"2026-12-07T05:00:00Z"}}'
    )
    event = server_event.validate_json(raw)
    assert isinstance(event, MessageEvent)
    assert event.message.sent_at.hour == 5
    assert server_event.validate_json(event.model_dump_json()) == event
