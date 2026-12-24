from coach_poe2 import item_text
from samples import item


def test_advanced_copy_becomes_the_plain_one():
    advanced = (
        "Item Class: Helmets\r\nRarity: Rare\r\nSome Horn\r\nSome Hood\r\n--------\r\nItem Level: 58\r\n--------\r\n"
        '{ Prefix Modifier "Mamba\'s" (Tier: 3) — Defences }\r\n25(21-26)% increased Evasion Rating\r\n'
        "+18(17-20) to maximum Mana\r\n14.2(13.1-18) Life Regeneration per second\r\n"
        "-15(-20--10)% to Cold Resistance\r\nSomething — Unscalable Value\r\n"
    )
    clean = item_text.clean(advanced)
    assert "{" not in clean and "(21" not in clean and "\r" not in clean
    assert "25% increased Evasion Rating" in clean
    assert "+18 to maximum Mana" in clean
    assert "-15% to Cold Resistance" in clean
    assert clean.rstrip().endswith("Something")


def test_other_text_is_left_alone():
    assert item_text.clean("a password(1-2)") == "a password(1-2)"


def test_header_fields():
    text = item("Body Armours", name="Havoc", base="Corsair Vest", level=52)
    assert item_text.item_class(text) == "Body Armours"
    assert item_text.item_name(text) == "Havoc"
    assert item_text.base_type(text) == "Corsair Vest"
    assert item_text.required_level(text) == 52
    assert item_text.required_level("Item Class: Rings\n") == 0


def test_what_has_a_price():
    assert item_text.has_price(item("Rings"))
    assert item_text.has_price(item("Rings", rarity="Unique"))
    assert not item_text.has_price(item("Rings", rarity="Magic"))
    assert not item_text.has_price(item("Rings", "Unidentified"))


def test_relevant_copies():
    assert item_text.is_relevant(item("Rings", rarity="Magic"))
    assert item_text.is_relevant(item("Jewels"))
    assert not item_text.is_relevant(item("Stackable Currency", rarity="Currency"))
    assert not item_text.is_relevant("my secret password")
