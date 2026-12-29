# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""The numbers an umpire can change for one game.

rules.py holds the standard value of everything. When a world is made, the
table below and those values are written into its database. From then on the
database is the authority: the config programs (config.py) read names, limits,
descriptions and values from there and nowhere else, and every command lays
the game's values over rules.py before it starts.

To let umpires change something else, add a line to TABLE and make a world.
"""
import copy
from . import config, rules as R

TERRAINS = [t[0] for t in R.TERRAIN if t[0] not in ("SEA", "GLASS")]
W, N = True, False              # whole numbers, or not

# name (THING.PART reaches into a table), whole, least, most, what it does, new worlds only, stays below
TABLE = {
    "Farms": [
        ("FARM_WORKERS", W, 1, 100, "the most workers that are any use on one farm"),
        ("FARM_FIRST", N, .01, 1, "how well one works alone, as a share of a man in a full crew. 1: crews make no difference"),
        ("FEED_YIELD", N, 0, 20, "animal feed grown by a man who would have grown one ration"),
        *((f"FARMS.{t}", W, 0, 1000, f"farms round a town on {t.lower()}") for t in TERRAINS)],
    "Pace": [
        ("SPEED_HORSE", W, 1, 100, "everybody riding, no wagons. A walker is 10, which is one march a day on open ground"),
        ("SPEED_CONVOY", W, 1, 100, "wagons, with everybody driving or riding"),
        ("SPEED_WAGON", W, 1, 100, "wagons, with anybody on foot"),
        ("SPEED_CART", W, 1, 100, "with any handcarts"),
        ("BACK_DRAG", N, 0, .1, "share of the pace lost for each day of food past two on a back")],
    "Horses and wagons": [
        ("HORSE_EATS", N, 0, 50, "feed a horse eats a day where there is no grass"),
        ("HORSE_BAG", N, 0, 60, "days of feed a horse carries for itself"),
        ("HORSE_LASTS", W, 0, 60, "days a horse goes on with nothing to eat before they start to die"),
        ("HORSE_MEAT", N, 0, 1000, "rations on one horse"),
        ("HORSE_BREED", N, 0, 5, "foals a year for each horse, in a town that feeds them. 0: none"),
        ("HORSE_FREE", N, 2, 10, "days of food a rider carries before he slows"),
        ("GRASS_SEASON", N, 0, 1.85, "when winter grass begins. 0: never; .5: deep winter; 1: the whole winter half"),
        ("WINTER_GRASS", N, 0, 1, "how much of a horse's needs winter grass meets. 0: none; 1: as good as summer"),
        ("HORSE_HARDY", W, 0, 1000, "horses that live through any winter on the grass round a town, with no feed"),
        ("WAGON_LOAD", W, 1, 5000, "rations a wagon holds"),
        ("WAGON_TEAM", W, 1, 20, "horses to pull a wagon"),
        ("WAGON_WOOD", W, 0, 5000, "wood to build a wagon")],
    "Carts and wood": [
        ("CART_LOAD", W, 1, 1000, "rations a handcart holds"),
        ("CART_WOOD", W, 1, 1000, "wood to build a cart"),
        ("CUT_IN", N, 0, 100, "wood a man cuts in a day, in a forest", True),
        ("CUT_BY", N, 0, 100, "wood a man cuts in a day, one march from a forest", True),
        ("WOOD_KEPT", N, 0, 1000, "wood a head at which a town stops cutting"),
        ("WALL_WOOD", W, 0, 10000, "wood for the first level of walls; twice that for the second, and so on"),
        ("ARMS_WOOD", N, .1, 100, "wood to make one spear"),
        ("RAFT_WOOD", W, 0, 1000, "wood in a raft, for each person on it")],
    "Food and the road": [
        ("BACK_MAX", W, 2, 60, "days of food a back will bear"),
        ("FORAGE_CAP", W, 0, 10000, "rations a day a band can live off the land"),
        ("HEARSAY", W, 1, 1000, "marches people will walk to a place they only know by name"),
        ("SETTLE_MIN", W, 1, 1000, "people it takes to found a town"),
        ("GRUMBLE_AT", W, 1, 10000, "days without word before a town grumbles", False, "BREAK_AT"),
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
        *((f"START.{k}", W, lo, 9 if k == "walls" else 1000000, what) for k, lo, what in (
            ("pop", 50, "people"), ("food", 0, "rations"), ("feed", 0, "animal feed"), ("wood", 0, "wood"), ("carts", 0, "carts"),
            ("arms", 0, "spears"), ("horses", 0, "horses"), ("walls", 0, "levels of walls")))],
}


def _reach(name):
    a, _, b = name.partition(".")
    return a, b


def now(name):
    a, b = _reach(name)
    return getattr(R, a)[b] if b else getattr(R, a)


def _put(name, v):
    a, b = _reach(name)
    if b:
        getattr(R, a)[b] = v
    else:
        setattr(R, a, v)


STANDARD = {r[0]: copy.deepcopy(now(r[0])) for rows in TABLE.values() for r in rows}


def catalogue():
    """The rows a new game's database starts with."""
    out = []
    for section, rows in TABLE.items():
        for name, whole, least, most, about, *more in rows:
            fresh, under = (more + [False, None][len(more):])
            out.append(dict(k=name, ord=len(out), section=section, about=about, whole=whole, least=least, most=most,
                            standard=STANDARD[name], v=STANDARD[name], fresh=fresh, under=under))
    return out


def lay(pairs=()):
    """The standard rules, with these over them."""
    for n, v in {**STANDARD, **dict(pairs)}.items():
        if n in STANDARD:                       # a setting that newer code has dropped is no harm
            _put(n, int(v) if isinstance(STANDARD[n], int) and v == int(v) else v)


def load(db):
    """This game's rules from now on. Before there is a game, the standard ones."""
    lay((r["k"], r["v"]) for r in config.rows(db))


def ready(pairs):
    """Settings for a world about to be made. Returns its rows, and plays by them at once."""
    rows = catalogue()
    config.apply(rows, pairs)
    lay((r["k"], r["v"]) for r in rows)
    return rows


def store(cur, rows):
    cols = list(rows[0])
    cur.executemany(f"INSERT INTO setting ({','.join(cols)}) VALUES ({','.join(['%s'] * len(cols))})", [tuple(r.values()) for r in rows])
