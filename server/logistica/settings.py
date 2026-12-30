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
import csv
import zlib
from collections import Counter
from pathlib import Path
from . import config, rules as R

TERRAINS = [t[0] for t in R.TERRAIN if t[0] not in ("SEA", "GLASS")]
NAMED = dict(food="rations", feed="animal feed", arms="spears", medium="medium armour", heavy="heavy armour")
W, N = True, False              # whole numbers, or not



def _lands():
    """{make: which cities those are}, from the same files the world is made of."""
    data = Path(__file__).resolve().parents[2] / "data"
    with open(data / "guns.csv") as f:
        make = {r["country"]: int(r["make"]) for r in csv.DictReader(f)}
    with open(data / "places.csv") as f:
        glass = [r["country"] for r in csv.DictReader(f) if r["kind"] == "glass"]
    out = {}
    for i, name in enumerate(R.MAKES[1:], 1):
        most = Counter(c for c in glass if make[c] == i).most_common()
        out[name] = f"the {sum(n for _, n in most)} cities with {name.capitalize()} guns (" + ", ".join(c for c, _ in most[:4]) + ("..." if len(most) > 4 else "") + ")"
    return out


LANDS = _lands()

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
        ("WAGON_TEAM", W, 1, 20, "horses to pull a wagon"),
        ("WAGON_WOOD", W, 0, 5000, "wood to build a wagon")],
    "Carts and wood": [
        ("CART_WOOD", W, 1, 1000, "wood to build a cart"),
        ("CUT_IN", N, 0, 100, "wood a man cuts in a day, in a forest", True),
        ("CUT_BY", N, 0, 100, "wood a man cuts in a day, one march from a forest", True),
        ("WOOD_KEPT", N, 0, 1000, "wood a head at which a town stops cutting"),
        ("WALL_WOOD", W, 0, 10000, "wood for the first level of walls; twice that for the second, and so on"),
        ("RAFT_WOOD", W, 0, 1000, "wood in a raft, for each person on it")],
    **{f"What a {c} holds": [(f"{c.upper()}_HOLDS.{k}", N, 0, 1000000, f"{NAMED.get(k, k)} to fill one, with nothing else on it. 0: it cannot go on one")
                            for k in getattr(R, f"{c.upper()}_HOLDS")] for c in ("cart", "wagon")},
    "Food and the road": [
        ("BACK_MAX", W, 2, 60, "days of food a back will bear"),
        ("FORAGE_CAP", W, 0, 10000, "rations a day a band can live off the land"),
        ("HEARSAY", W, 1, 1000, "marches people will walk to a place they only know by name"),
        ("SETTLE_MIN", W, 1, 1000, "people it takes to found a town"),
        ("GRUMBLE_AT", W, 1, 10000, "days without word before a town grumbles", False, "BREAK_AT"),
        ("BREAK_AT", W, 1, 10000, "days without word before a town is lost"),
        ("KEEP_DAYS", W, 0, 1000, "days of food a steward will not trade away")],
    "Arms and armour": [
        *((f"LABOUR.{k}", N, .1, 100000, f"days of one man's work to make {'a' if m.endswith('s') else 'a suit of'} {m.removesuffix('s')}") for k, m in zip(R.MAKING, R.MADE)),
        *((f"{m}_IN.{k}", N, 0, 1000, f"{m.lower()} in {'a' if n.endswith('s') else 'a suit of'} {n.removesuffix('s')}. 0: none")
          for m in ("WOOD", "METAL") for k, n in zip(R.MAKING, R.MADE)),
        ("METAL_FIND", N, 0, 100, "metal a digger finds in a day on glass"),
        ("BARE_POWER", N, .01, 100, "a man in a fight with nothing in his hands"),
        ("SPEAR_POWER", N, .01, 100, "a man with a spear"),
        ("SPEAR_HORSE", N, 0, 100, "what a spear adds against riders"),
        ("BOW_POWER", N, .01, 100, "a man with a bow"),
        ("BOW_WALL", N, .01, 100, "an archer defending walls"),
        ("GUN_POWER", N, .01, 100, "a man with a loaded gun"),
        ("HORSE_POWER", N, .1, 10, "riders in the open fight this many times better"),
        *((f"ARMOUR.{k}", N, 0, .95, f"share of blows stopped by {k if k == 'shields' else k + ' armour'}") for k in R.ARMOUR),
        ("ARMOUR_GUNS", N, 0, 1, "share of that which is no good against guns"),
        *((f"ARMOUR_WEIGHT.{k}", N, 0, 100, f"weight of a {'shield' if k == 'shields' else 'suit of ' + k + ' armour'}, in rations") for k in R.ARMOUR_WEIGHT)],
    "Know-how": [
        ("FARMING_LEVELS", W, 1, R.FARMING_ROOM, "levels of better farming, to be learnt one after another"),
        ("FARMING_GAIN", N, 0, 10, "what each level adds to a farm's yield, as a share of it. With .1, level 5 gives half as much again"),
        ("FARMING_HARDER", N, 1, 10, "each level takes this many times longer than the one before. 1: all the same"),
        *((f"KNOWN.{k}", W, 0, R.FARMING_ROOM if k == "farming" else 1, f"levels of {n} everybody has always known. 0: none" if k == "farming" else
           f"1: everybody has always known {n}. 0: it has to be learnt") for k, n in R.SUBJECT.items()),
        *((f"STUDY_DAYS.{k}", N, 1, 1000000, f"days of one person's study to work out {'the first level of ' if k == 'farming' else ''}{n}, with no teacher") for k, n in R.SUBJECT.items()),
        ("LESSON_TIME", N, .001, 1, "how long it takes with a teacher, as a share of that"),
        ("LESSON_FEE", N, 0, 1000, "rations a free town wants, for each day of study it saves you"),
        ("BREEDING_GAIN", N, 1, 100, "what horse breeding multiplies the number of foals by"),
        *((f"LORE.{k}", N, 0, 1, f"chance that a free town of the right sort knows {n}", True) for k, n in R.SUBJECT.items()),
        ("LORE_DEEPER", N, 0, 1, "chance that a free town which knows some better farming knows a level more, and again for the next", True),
        ("LORE_NEAR", W, 0, 50, "marches from the glass within which a town may know about armour", True)],
    "Guns and ships": [
        ("OLD_WORLD_LEFT", N, 0, 1, "the share of today's guns that are left", True),
        ("ROUNDS_PER_GUN", W, 0, 10000, "rounds lying beside each gun, on average", True),
        ("SHIPS", W, 0, 500, "real ships in the whole world", True),
        ("ROUNDS_A_FIGHT", W, 1, 1000, "rounds a gun fires in one battle"),
        ("GUN_FIND", N, 0, 10, "guns a digger finds in a day on glass, where everyone once had one"),
        ("SHIP_MEN", W, 1, 10000, "people a ship holds"),
        ("SHIP_CARTS", W, 0, 10000, "carts a ship holds. A wagon counts as three")],
    "Rounds under the glassed cities": [
        ("CITY_CHANCE", N, 0, 1, "chance that a city has any, before the six below", True),
        *((f"CITY_LAND.{k}", N, 0, 100, f"times that chance, and times the quantity, in {LANDS[k]}. 0: none have any", True) for k in R.CITY_LAND),
        ("CITY_LEAST", W, 1, 1000000, "the fewest in a city that has any, before the same six", True, "CITY_MOST"),
        ("CITY_MOST", W, 2, 1000000, "the most in a city, before the same six", True),
        ("ROUNDS_DIG", N, 0, 1, "chance in a day that one digger finds any one of the boxes of 20 still there. The fewer are left, the fewer they find")],
    "A new warlord starts with": [
        *((f"START.{k}", W, lo, 9 if k == "walls" else 1000000, what) for k, lo, what in (
            ("pop", 50, "people"), ("food", 0, "rations"), ("feed", 0, "animal feed"), ("wood", 0, "wood"), ("carts", 0, "carts"),
            ("arms", 0, "spears"), ("bows", 0, "bows"), ("shields", 0, "shields"), ("horses", 0, "horses"), ("walls", 0, "levels of walls")))],
}


# The tech tree: what comes from what, and which settings are the numbers on it.
# key: name, about, then (needs or None, setting or None, what the number counts)
def _arms(k, name, about, *more):
    return name, about, ("wood", f"WOOD_IN.{k}", "wood"), ("metal", f"METAL_IN.{k}", "metal"), (None, f"LABOUR.{k}", "days of work"), *more


def _study(k):
    return (None, f"STUDY_DAYS.{k}", "days of study first"), (None, f"KNOWN.{k}", "known to all: 1")


def _armour(k, name, *more):
    return _arms(k, name, "worn", (None, f"ARMOUR.{k}", "of blows stopped"), (None, f"ARMOUR_WEIGHT.{k}", "in weight"), *more)


def _full(table):
    return [(None, f"{table}.{k}", f"{NAMED.get(k, k)} to fill it") for k in getattr(R, table)]


TREE = {
    "forest": ("Forest", "where the climate grows it"),
    "glass": ("Glass", "the old cities"),
    "farms": ("Farms", "in a warlord's towns", (None, "FARM_WORKERS", "workers at most on one"), (None, "FARM_FIRST", "worth of a man alone")),
    "grass": ("Grassland", "steppe and farmland"),
    "wood": ("Wood", "", ("forest", "CUT_IN", "a day for each man in it"), ("forest", "CUT_BY", "a day from a march away")),
    "metal": ("Metal", "", ("glass", "METAL_FIND", "a day for each digger")),
    "guns": ("Guns", "nobody can make them", ("glass", "GUN_FIND", "a day for each digger"), (None, "GUN_POWER", "in a fight")),
    "rounds": ("Rounds under the glass", "and no more, ever", ("glass", "CITY_CHANCE", "chance a city has any"),
               *((None, f"CITY_LAND.{k}", f"times both, {k.capitalize()} cities") for k in R.CITY_LAND),
               (None, "CITY_LEAST", "at the fewest"), (None, "CITY_MOST", "at the most"), (None, "ROUNDS_DIG", "a day of each box, for one digger")),
    "feed": ("Animal feed", "", ("farms", "FEED_YIELD", "in place of one ration")),
    "horses": ("Horses", "", ("grass", "WINTER_GRASS", "of its needs from winter grass"), ("feed", "HORSE_EATS", "feed a day without grass"),
               (None, "HORSE_BREED", "foals a year")),
    "farming": ("Better farming", "know-how", (None, "FARMING_LEVELS", "levels"), ("farms", "FARMING_GAIN", "more yield from each"), (None, "STUDY_DAYS.farming", "days of study for the first"), (None, "FARMING_HARDER", "times that for each one after"), (None, "KNOWN.farming", "levels known to all")),
    "breeding": ("Horse breeding", "know-how", ("horses", "STUDY_DAYS.breeding", "days of study"), (None, "KNOWN.breeding", "known to all: 1"), (None, "BREEDING_GAIN", "times the foals")),
    "spear": _arms("arms", "Spear", "a weapon", (None, "SPEAR_POWER", "in a fight")),
    "bow": _arms("bows", "Bow", "a weapon", (None, "BOW_POWER", "in a fight"), (None, "BOW_WALL", "defending walls"), *_study("bows")),
    "shield": _armour("shields", "Shield"),
    "medium": _armour("medium", "Medium armour", *_study("medium")),
    "heavy": _armour("heavy", "Heavy armour", ("medium", None, ""), *_study("heavy")),
    "cart": ("Handcart", "one person pushes it", ("wood", "CART_WOOD", "wood"), *_full("CART_HOLDS")),
    "raft": ("Raft", "", ("wood", "RAFT_WOOD", "wood for each person")),
    "walls": ("Walls", "", ("wood", "WALL_WOOD", "wood for the first level")),
    "wagon": ("Wagon", "one person drives it", ("wood", "WAGON_WOOD", "wood"), ("horses", "WAGON_TEAM", "horses"), *_study("wagons"), *_full("WAGON_HOLDS")),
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
        _put(n, int(v) if isinstance(STANDARD[n], int) and v == int(v) else v)


def made_for():
    """A mark of the database this code wants: its tables, and its settings."""
    return f"{zlib.crc32((Path(__file__).with_name('schema.sql').read_text() + repr([(r['k'], r['whole']) for r in catalogue()])).encode()):08x}"


def world(db):
    """None if there is no world, else whether this very version made it. No other will do: nothing is carried over."""
    if not db.execute("SELECT to_regclass('meta') t").fetchone()["t"]:
        return None
    r = db.execute("SELECT v FROM meta WHERE k='made_for'").fetchone()
    return bool(r) and r["v"] == made_for()


def load(db):
    """This game's rules from now on."""
    lay((r["k"], r["v"]) for r in config.rows(db))


def ready(pairs):
    """Settings for a world about to be made. Returns its rows, and plays by them at once."""
    rows = catalogue()
    config.apply(rows, pairs)
    lay((r["k"], r["v"]) for r in rows)
    return rows


def store(cur, rows):
    """Write the settings and the tree of a new game."""
    cur.execute("INSERT INTO meta VALUES ('made_for', %s)", (made_for(),))
    cols = list(rows[0])
    cur.executemany(f"INSERT INTO setting ({','.join(cols)}) VALUES ({','.join(['%s'] * len(cols))})", [tuple(r.values()) for r in rows])
    cur.executemany("INSERT INTO tech VALUES (%s,%s,%s,%s)", [(k, i, name, about) for i, (k, (name, about, *_)) in enumerate(TREE.items())])
    links = [(k, *ln) for k, (_, _, *lines) in TREE.items() for ln in lines]
    cur.executemany("INSERT INTO tech_link VALUES (%s,%s,%s,%s,%s)", [(i, *ln) for i, ln in enumerate(links)])
