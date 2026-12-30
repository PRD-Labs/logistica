# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""Connecting, and making a new world."""
import csv
import json
import math
import os
import random
import re
from pathlib import Path
import numpy as np
import psycopg
from psycopg.rows import dict_row
from . import grid as g, rules as R
from .path import landmasses, neighbour_table

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "data"


def connect(dsn=None):
    return psycopg.connect(dsn or os.environ.get("LOGISTICA_DB", "dbname=logistica"), row_factory=dict_row)


def tables():
    return re.findall(r"^CREATE TABLE (\w+)", (HERE / "schema.sql").read_text(), re.M)


def create_world(db, seed=None, wipe=False, pairs=()):
    """pairs: [(setting, value)], where this game differs from the standard rules."""
    from . import settings
    rows = settings.ready(pairs)
    seed = seed if seed is not None else random.SystemRandom().randrange(2 ** 31)
    rng = random.Random(seed)
    w = np.load(DATA / "world.npz")
    terr, mass = w["terrain"], w["landmass"]
    with db.cursor() as cur:
        if wipe:                                # the game's own tables, and nothing else in the database
            cur.execute(f"DROP TABLE IF EXISTS {', '.join(tables())} CASCADE")
        cur.execute((HERE / "schema.sql").read_text())
        settings.store(cur, rows)
        cur.executemany("INSERT INTO meta VALUES (%s,%s)",
                        [("day", str(R.FIRST_DAY)), ("seed", str(seed))])
        cur.executemany("INSERT INTO terrain VALUES (%s,%s,%s,%s,%s,%s,%s)",
                        [(i, *t) for i, t in enumerate(R.TERRAIN)])
        with cur.copy("COPY cell FROM STDIN") as cp:
            for c in np.flatnonzero(terr).tolist():
                la, lo = g.latlon(c)
                cp.write_row((c, int(terr[c]), int(mass[c]), round(la, 3), round(lo, 3)))
        rows = list(csv.DictReader(open(DATA / "places.csv")))
        guns = {r["country"]: (float(r["per100"]), int(r["make"])) for r in csv.DictReader(open(DATA / "guns.csv"))}
        cur.executemany("INSERT INTO ruin VALUES (%s,%s,%s,%s,%s)",
                        [(int(r["cell"]), r["name"], *guns[r["country"]], json.dumps(seed_rounds(rng, guns[r["country"]][1]))) for r in rows if r["kind"] == "glass"])
        rows = [r for r in rows if r["kind"] == "town"]
        with cur.copy("COPY place (id,name,kind,pop,food,wood,arms,bows,shields,horses,walls,guard,per100,make,gear,stores,carts,timber,pasture,work_farm,work_wood,work_build) FROM STDIN") as cp:
            for r in rows:
                cut = timber(lambda c: terr[c], int(r["cell"]))
                pop = int(rng.uniform(60, 160) + 55 * max(0, math.log10(int(r["oldpop"]) + 1) - 2))
                cp.write_row((int(r["cell"]), r["name"], "town", pop, pop * rng.randint(15, 50),
                              rng.randint(0, 200) if cut else rng.randint(0, 30), int(pop * rng.uniform(.03, .1)), int(pop * rng.uniform(0, .04)), int(pop * rng.uniform(0, .04)), rng.choice([0, 0, 2, 4, 9]),
                              rng.choice([0, 0, 0, 1, 1, 2]), 0, *guns[r["country"]], json.dumps(seed_guns(rng, pop, *guns[r["country"]])), json.dumps(seed_stores(rng, pop)), rng.randint(0, 3),
                              cut, pasture(lambda c: terr[c], int(r["cell"])), *((7, 1, 1) if cut else (8, 0, 1))))
        glass = [int(r["cell"]) for r in csv.DictReader(open(DATA / "places.csv")) if r["kind"] == "glass"]
        cur.executemany("UPDATE place SET knows=%s WHERE id=%s", seed_lore(rng, terr, [int(r["cell"]) for r in rows], glass))
        cur.executemany("INSERT INTO ship (id,name,cell) VALUES (%s,%s,%s)", seed_ships(rng, terr, rows))
    db.commit()
    return seed


def timber(terrain, cell):
    """Wood a man can cut in a day from this spot."""
    return R.CUT_IN if terrain(cell) in R.WOODED else R.CUT_BY if any(terrain(k) in R.WOODED for k, _ in g.neighbours(cell)) else 0


def pasture(terrain, cell):
    return any(terrain(k) in R.GRASSLAND for k in [cell] + [k for k, _ in g.neighbours(cell)])


def economy_numbers(day):
    """What economy.sql wants to know."""
    return dict(day=day, kept=R.WOOD_KEPT, wall=R.WALL_WOOD, labour=[R.LABOUR[m] for m in R.MAKING], wood=[R.WOOD_IN.get(m, 0) for m in R.MAKING], metal=[R.METAL_IN.get(m, 0) for m in R.MAKING],
                farms=[int(R.FARMS.get(t[0], 0)) for t in R.TERRAIN],
                crew=R.FARM_WORKERS, first=R.FARM_FIRST, feed=R.FEED_YIELD, eats=R.HORSE_EATS, breed=R.HORSE_BREED, grass=R.GRASS_SEASON, winter=R.WINTER_GRASS, hardy=R.HORSE_HARDY,
                everybody=R.known_to_all(), needs=[R.bit(m) if m in R.SUBJECTS else 0 for m in R.MAKING], farming=R.upto("farming", R.FARMING_LEVELS), farming_gain=R.FARMING_GAIN,
                breeding=R.bit("breeding"), breeding_gain=R.BREEDING_GAIN)


def seed_guns(rng, people, per100, make):
    """What is left of what that country has today."""
    n = people * per100 / 100 * R.OLD_WORLD_LEFT
    n = int(n) + (rng.random() < n % 1)
    return {str(make): [n, int(n * R.ROUNDS_PER_GUN * rng.uniform(.5, 1.5))]} if n else {}


def seed_rounds(rng, make):
    """What lies under one glassed city, for good."""
    much = R.CITY_LAND[R.MAKES[make]]           # both likelier and more
    if rng.random() >= R.CITY_CHANCE * much:
        return {}
    return {str(make): max(1, round(rng.randint(R.CITY_LEAST, R.CITY_MOST) * much))}


def seed_stores(rng, people):
    """The simple resources, as rules.EXTRAS says."""
    n = {str(i): int(people * e.get("start", 0) / 100 * rng.uniform(.5, 1.5)) for i, e in enumerate(R.EXTRAS)}
    return {k: v for k, v in n.items() if v}


def seed_lore(rng, terr, towns, glass):
    """Who knows what: [(bits, town)], for those who know anything."""
    nb, near = neighbour_table(), set(glass)
    for _ in range(R.LORE_NEAR):
        near |= {int(k) for c in near for k in nb[c] if k >= 0}
    out = []
    for c in towns:
        around = {int(terr[c])} | {int(terr[k]) for k in nb[c] if k >= 0}
        sort = dict(bows=bool(around & set(R.WOODED)), wagons=True, farming=terr[c] == R.FARM, breeding=bool(around & {R.STEPPE}) or terr[c] == R.FARM and rng.random() < .3,
                    medium=c in near, heavy=c in near)
        bits = sum(R.bit(s) for s in R.SUBJECTS if rng.random() < R.LORE[s] and sort[s])
        for s, first in R.BEFORE.items():
            bits |= R.bit(first) if bits & R.bit(s) else 0
        n = 1
        while bits & R.bit("farming") and n < R.FARMING_LEVELS and rng.random() < R.LORE_DEEPER:
            n += 1
            bits |= R.bit("farming", n)
        if bits:
            out.append((bits, c))
    return out


def seed_ships(rng, terr, towns):
    """A few hulls that still float, likeliest in what were the bigger ports."""
    seas = landmasses((terr == R.SEA).astype(np.uint8))     # label the waters, not the land
    big = {i for i, n in enumerate(np.bincount(seas)) if i and n > 1000}
    nb = neighbour_table()
    ports = [t for t in towns if any(int(seas[c]) in big for c in nb[int(t["cell"])])]
    names = SHIP_NAMES[:]
    rng.shuffle(names)
    out = []
    while len(out) < R.SHIPS and ports:
        t = rng.choices(ports, [int(p["oldpop"]) ** .5 for p in ports])[0]
        ports.remove(t)
        out.append((len(out) + 1, names[len(out) % len(names)], int(t["cell"])))
    return out


SHIP_NAMES = """PATIENCE|SECOND WIND|MARGUERITE|OLD DEBT|TERN|HOPE OF ELIM|LUCKY JIM|SALT WIFE|PELICAN|NOVEMBER|SANTA ROSA|
KITTIWAKE|IRON MAY|LONG SUMMER|FATHOM|GOOD NEIGHBOUR|ALBACORE|ESPERANZA|THRIFT|NORTH STAR|DELILAH|SMALL MERCY|HERON|
LAST ORDERS|CORMORANT|YOUNG TOM|MERIDIAN|BLUE HERRING|ANNA LUISA|WHIMBREL|FAIR COPY|TWO BROTHERS|PLOVER|QUIET LIFE|
STORMCOCK|CHARITY|GREAT AUNT|DOLPHIN|HALF A CROWN|EVENING""".replace("\n", "").split("|")
