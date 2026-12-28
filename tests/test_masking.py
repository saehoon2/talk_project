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


def test_주민번호와_계좌번호와_일반전화도_가린다() -> None:
    assert mask_text("900101-1234567입니다") == "[주민등록번호]입니다"
    assert mask_text("9001011234567") == "[주민등록번호]"
    assert mask_text("계좌 110-234-567890으로") == "계좌 [계좌번호]으로"
    assert mask_text("계좌번호는 110234567890") == "계좌번호는 [계좌번호]"
    assert mask_text("02-1234-5678") == "[전화번호]"


def test_날짜_금액_영수증_번호는_가리지_않는다() -> None:
    for text in ("2026-12-27", "27,200원", "2026-12-27 14:30", "EX-0001", "1박 150,000원"):
        assert mask_text(text) == text
    assert mask_text("r-1234567890123456") == "r-1234567890123456"  # 숫자뿐인 영수증 번호
    assert mask_text("r-a9001011234567bc") == "r-a9001011234567bc"
