"""Melee weapons and the Security kit. A weapon's "attack" is what it adds to an Attack while it is held."""

from space_online.game.objects.item_table import by_id, item


def _weapon(item_id, name, description, **attributes):
    return item(item_id, name, description, "Weapon", ["equip", "drop"], **attributes)


WEAPON_ITEMS = by_id(
    _weapon("crowbar", "Crowbar", "A steel pry bar. Opens crates, doors and arguments.", attack=10),
    _weapon("combat_knife", "Combat Knife", "A short, sharp fighting knife.", attack=14),
    _weapon("fire_axe", "Fire Axe", "A heavy axe from an emergency cabinet.", attack=22),
    _weapon("energy_sword", "Energy Sword", "A humming blade of light from the Security armory.", attack=30),
    _weapon("stun_baton", "Stun Baton", "A Security baton. It hits lightly, but a jab stuns whoever it touches.",
            attack=6, stun=2),
    item("handcuffs", "Handcuffs", "Security handcuffs. They go on someone who has been stunned.",
         "Security", ["drop"], plural=True),
)

ARMORY_ITEM_IDS = ("stun_baton", "handcuffs", "energy_sword")
