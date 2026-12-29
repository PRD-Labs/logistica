# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""The numbers an umpire can change for one game.

rules.py holds the standard value of everything. What is changed here is kept
in the game's own database and laid over rules.py whenever a command runs, so
two games on one server can differ. A change counts from the next turn, except
for the ones marked `new`, which only matter when a world is made.

To let umpires change something else, add a line to TABLE.
"""
import copy
import json
from . import rules as R

TERRAINS = [t[0] for t in R.TERRAIN if t[0] not in ("SEA", "GLASS")]
W, N = True, False              # whole numbers, or not

# name (THING.PART reaches into a table), whole, least, most, what it does, new worlds only
TABLE = {
    "Farms": [
        ("FARM_WORKERS", W, 1, 100, "the most workers that are any use on one farm"),
        ("FARM_FIRST", N, .01, 1, "how well one works alone, as a share of a man in a full crew. 1: crews make no difference"),
        ("FEED_YIELD", N, 0, 20, "animal feed grown by a man who would have grown one ration"),
        *((f"FARMS.{t}", W, 0, 1000, f"farms round a town on {t.lower()}") for t in TERRAINS)],
    "Horses and wagons": [
        ("HORSE_EATS", N, 0, 50, "feed a horse eats a day where there is no grass"),
        ("HORSE_BAG", N, 0, 60, "days of feed a horse carries for itself"),
        ("HORSE_LASTS", W, 0, 60, "days a horse goes on with nothing to eat before they start to die"),
        ("HORSE_MEAT", N, 0, 1000, "rations on one horse"),
        ("HORSE_BREED", N, 0, 5, "foals a year for each horse, in a town that feeds them. 0: none"),
        ("HORSE_FREE", N, 2, 10, "days of food a rider carries before he slows"),
        ("GRASS_SEASON", N, 0, 1.85, "how long grass lasts into winter. 0: all year; 1: only the summer half"),
        ("SPEED_HORSE", W, 1, 100, "pace of riders. A walker is 10"),
        ("SPEED_WAGON", W, 1, 100, "pace with wagons. A walker is 10"),
        ("WAGON_LOAD", W, 1, 5000, "rations a wagon holds"),
        ("WAGON_TEAM", W, 1, 20, "horses to pull a wagon"),
        ("WAGON_WOOD", W, 0, 5000, "wood to build a wagon")],
    "Carts and wood": [
        ("CART_LOAD", W, 1, 1000, "rations a handcart holds"),
        ("CART_WOOD", W, 1, 1000, "wood to build a cart"),
        ("SPEED_CART", W, 1, 100, "pace with handcarts. A walker is 10"),
        ("CUT_IN", N, 0, 100, "wood a man cuts in a day, in a forest", True),
        ("CUT_BY", N, 0, 100, "wood a man cuts in a day, one march from a forest", True),
        ("WOOD_KEPT", N, 0, 1000, "wood a head at which a town stops cutting"),
        ("WALL_WOOD", W, 0, 10000, "wood for the first level of walls; twice that for the second, and so on"),
        ("ARMS_WOOD", N, .1, 100, "wood to make one spear"),
        ("RAFT_WOOD", W, 0, 1000, "wood in a raft, for each person on it")],
    "Food and the road": [
        ("BACK_MAX", W, 2, 60, "days of food a back will bear"),
        ("BACK_DRAG", N, 0, .1, "pace lost for each day of food past two"),
        ("FORAGE_CAP", W, 0, 10000, "rations a day a band can live off the land"),
        ("HEARSAY", W, 1, 1000, "marches people will walk to a place they only know by name"),
        ("SETTLE_MIN", W, 1, 1000, "people it takes to found a town"),
        ("GRUMBLE_AT", W, 1, 10000, "days without word before a town grumbles"),
        ("BREAK_AT", W, 1, 10000, "days without word before a town is lost"),
        ("KEEP_DAYS", W, 0, 1000, "days of food a steward will not trade away")],
    "Guns and ships": [
        ("OLD_WORLD_LEFT", N, 0, 1, "the share of today's guns that are left", True),
        ("ROUNDS_PER_GUN", W, 0, 10000, "rounds lying beside each gun, on average", True),
        ("SHIPS", W, 0, 500, "real ships in the whole world", True),
        ("ROUNDS_A_FIGHT", W, 1, 1000, "rounds a gun fires in one battle"),
        ("GUN_POWER", N, .5, 100, "a man with a loaded gun in a fight. With a spear he is 1.3, with bare hands .5"),
        ("GUN_FIND", N, 0, 10, "guns a digger finds in a day on glass, where everyone once had one"),
        ("SHIP_MEN", W, 1, 10000, "people a ship holds"),
        ("SHIP_CARTS", W, 0, 10000, "carts a ship holds. A wagon counts as three")],
    "A new warlord starts with": [
        *((f"START.{k}", W, lo, 1000000, what) for k, lo, what in (
            ("pop", 50, "people"), ("food", 0, "rations"), ("feed", 0, "animal feed"), ("wood", 0, "wood"), ("carts", 0, "carts"),
            ("arms", 0, "spears"), ("horses", 0, "horses"), ("walls", 0, "levels of walls, 9 at most")))],
}
ROWS = {r[0]: (g, *r, *([False] * (6 - len(r)))) for g, rows in TABLE.items() for r in rows}


class Bad(ValueError):
    """What to tell the umpire."""


def _reach(name):
    a, _, b = name.partition(".")
    return a, b


def now(name):
    a, b = _reach(name)
    return getattr(R, a)[b] if b else getattr(R, a)


STANDARD = {n: copy.deepcopy(now(n)) for n in ROWS}


def _put(name, v):
    a, b = _reach(name)
    if b:
        getattr(R, a)[b] = v
    else:
        setattr(R, a, v)


def find(name):
    hits = [n for n in ROWS if n.lower() == name.lower()]
    if not hits:
        near = [n for n in ROWS if name.lower() in n.lower()]
        raise Bad(f"there is no setting {name}" + (". Did you mean " + ", ".join(near[:6]) + "?" if near else ""))
    return hits[0]


def check(name, value):
    name = find(name)
    _, _, whole, least, most, _, _ = ROWS[name]
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise Bad(f"{name} is a number, not {value}")
    if whole and v != int(v):
        raise Bad(f"{name} is a whole number")
    if not least <= v <= (9 if name == "START.walls" else most):
        raise Bad(f"{name} goes from {least} to {9 if name == 'START.walls' else most}")
    return name, int(v) if whole else v


def load(db):
    """Lay this game's numbers over the standard ones. Quietly does nothing before there is a game."""
    for n, v in STANDARD.items():
        _put(n, v)
    if not db.execute("SELECT to_regclass('setting') t").fetchone()["t"]:
        return
    for r in db.execute("SELECT * FROM setting").fetchall():
        if r["k"] in ROWS:                      # a setting that newer code has dropped is no harm
            _put(*check(r["k"], r["v"]))


def change(db, pairs):
    """All of them or none."""
    ready = [check(n, v) for n, v in pairs]
    for n, v in ready:
        if v == STANDARD[n]:
            db.execute("DELETE FROM setting WHERE k=%s", (n,))
        else:
            db.execute("INSERT INTO setting VALUES (%s,%s) ON CONFLICT (k) DO UPDATE SET v=excluded.v", (n, v))
        _put(n, v)
    if now("BREAK_AT") <= now("GRUMBLE_AT"):
        raise Bad("GRUMBLE_AT must be less than BREAK_AT")
    return ready


def change_now(pairs):
    """Back to the standard rules, then these, for a world about to be made."""
    ready = [check(n, v) for n, v in pairs]
    for n, v in STANDARD.items():
        _put(n, v)
    for n, v in ready:
        _put(n, v)


def changed():
    return {n: now(n) for n in ROWS if now(n) != STANDARD[n]}


def read_file(path):
    try:
        got = json.load(open(path))
        return list(got.items())
    except (OSError, ValueError, AttributeError) as e:
        raise Bad(f"cannot use {path}: {e}")


def line(name):
    _, _, _, _, _, what, new = ROWS[name]
    v, std = now(name), STANDARD[name]
    return f"{name:18} {v:<8g}" + (f"(was {std:g}) " if v != std else "") + what + (" [new worlds only]" if new else "")


def menu(db, ask=input, say=print):
    """The program an umpire sits at. Nothing is kept until he says so."""
    groups, todo = list(TABLE), {}
    db.execute("SELECT 1")                      # open a transaction, so that each change below waits for S
    try:
        while True:
            say("\nLogistica Ultima: the rules of this game\n")
            for i, g in enumerate(groups, 1):
                n = sum(r[0] in changed() for r in TABLE[g])
                say(f"  {i}  {g}" + (f"  ({n} changed)" if n else ""))
            pick = ask(f"\nA number, S to save{f' {len(todo)} changes' if todo else ''}, or Q to quit: ").strip().upper()
            if pick == "S":
                db.commit()
                return say("Saved. They count from the next turn." if todo else "Nothing to save.")
            if pick == "Q":
                if todo and ask("Throw your changes away? Y/N: ").strip().upper() != "Y":
                    continue
                db.rollback()
                return load(db)
            if not pick.isdigit() or not 1 <= int(pick) <= len(groups):
                continue
            rows = [r[0] for r in TABLE[groups[int(pick) - 1]]]
            while True:
                say(f"\n{groups[int(pick) - 1]}\n")
                for i, n in enumerate(rows, 1):
                    say(f"  {i:2}  {line(n)}")
                which = ask("\nWhich one? RETURN to go back: ").strip()
                if not which:
                    break
                if not which.isdigit() or not 1 <= int(which) <= len(rows):
                    continue
                n = rows[int(which) - 1]
                v = ask(f"{n} is {now(n):g}. New value, or * for the standard {STANDARD[n]:g}: ").strip()
                if not v:
                    continue
                old = now(n)
                try:
                    with db.transaction():
                        change(db, [(n, STANDARD[n] if v == "*" else v)])
                    todo[n] = 1
                except Bad as e:
                    _put(n, old)
                    say(f"No: {e}.")
    except (EOFError, KeyboardInterrupt):
        db.rollback()
        load(db)
        say("\nNothing was saved.")
