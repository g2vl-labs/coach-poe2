"""Invented data shared by the tests."""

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
