"""Invented data shared by the tests."""

import base64
import json
import secrets
import zlib

from coach_poe2.passives import Change, PassiveOption, Step

BUILD_XML = """<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
<Build level="40" className="Monk"></Build>
<Tree><Spec nodes="1,2,3"></Spec></Tree>
<Items>
<Item id="1">
Rarity: RARE
Old Loop
Iron Ring
Implicits: 0
+20 to Intelligence
</Item>
<Item id="2">
Rarity: RARE
Old Fang
Wooden Talisman
Implicits: 0
30% increased Physical Damage
</Item>
<ItemSet id="1">
<Slot name="Ring 1" itemId="1"/>
<Slot name="Ring 2" itemId="0"/>
<Slot name="Weapon 1 Swap" itemId="2"/>
</ItemSet>
</Items>
<Skills>
<Skill set1="true" set2="false"><Gem nameSpec="Palm Test" level="9"/><Gem nameSpec="Support One" level="1"/></Skill>
<Skill set1="false" set2="true"><Gem nameSpec="Bite Test" level="7"/></Skill>
</Skills>
</PathOfBuilding2>
"""


def item(item_class: str, *mods: str, rarity: str = "Rare", name: str = "Test Item", base: str = "Test Base",
         properties: str = "", level: int = 10) -> str:  # fmt: skip
    return (
        f"Item Class: {item_class}\nRarity: {rarity}\n{name}\n{base}\n--------\n{properties}--------\n"
        f"Requires: Level {level}\n--------\nItem Level: 71\n--------\n" + "\n".join(mods) + "\n"
    )


def build_code(xml: str = BUILD_XML) -> str:
    padded = xml + "<!--" + secrets.token_hex(400) + "-->"  # real codes are long
    return base64.urlsafe_b64encode(zlib.compress(padded.encode())).decode()


def options() -> list[PassiveOption]:
    """One notable for damage and one for defence, whose name looks like another one's."""
    strike = PassiveOption(
        path=[Step("Test Strike", ["10% increased Test Damage"])],
        damage=8.0,
        defence=0.0,
        changes=[Change("CombinedDPS", 1000, 1080)],
    )
    shimmering = PassiveOption(
        path=[
            Step("Test Dodge", ["12% increased Evasion Rating"]),
            Step("Shimmering", ["20% increased Evasion Rating if you haven't been Hit Recently"]),
        ],
        damage=0.0,
        defence=5.0,
        changes=[Change("Evasion", 100, 150), Change("EnergyShield", 10, 20), Change("TotalEHP", 1000, 1050)],
        confusable=["Shimmering Mirage"],
        conditions=["if you haven't been Hit Recently"],
    )
    return [strike, shimmering]


def character_response(name: str = "TestMonk", level: int = 43, item_ids: list[str] | None = None) -> str:
    """The shape of what Path of Building writes after a download; the content is invented."""
    gear = [{"inventoryId": "Ring", "id": item_id, "typeLine": "Iron Ring"} for item_id in item_ids or []]
    character = {"name": name, "level": level, "class": "Monk", "equipment": gear, "skills": [], "passives": {}}
    return json.dumps({"character": character})
