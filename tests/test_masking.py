from agent_server.core.harness.masking import mask_text, mask_value


def test_한글_조사가_붙어도_가린다() -> None:
    assert mask_text("010-1234-5678로 연락") == "[전화번호]로 연락"
    assert mask_text("lee@example.com으로 보내") == "[이메일]으로 보내"
    assert mask_text("카드 1234-5678-9012-3456입니다") == "카드 [카드번호]입니다"


def test_안쪽_값까지_따라가며_가린다() -> None:
    data = {"memo": "연락처 01012345678", "items": ["a@b.co", 3]}
    assert mask_value(data) == {"memo": "연락처 [전화번호]", "items": ["[이메일]", 3]}


def test_개인정보가_없으면_그대로_둔다() -> None:
    assert mask_text("어제 거래처 점심 4명 18만 원") == "어제 거래처 점심 4명 18만 원"
    long_number = "주문번호 20261207123456789"  # 16자리보다 길면 카드번호가 아니다
    assert mask_text(long_number) == long_number
