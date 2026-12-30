# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plays the game through the post, exactly as a warlord would.

Needs an EMPTY scratch database:  LOGISTICA_TEST_DB="dbname=lu_test" pytest tests
Everything in that database is destroyed.
"""
import math
import os
import random
import re
import sys
from email.message import EmailMessage
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from logistica import cipher, disks, d64, db as D, grid as g, mail, rules as R, wire as W
from logistica.engine import World

DSN = os.environ.get("LOGISTICA_TEST_DB")
pytestmark = pytest.mark.skipif(not DSN, reason="set LOGISTICA_TEST_DB")


@pytest.fixture(scope="module")
def world_db():
    db = D.connect(DSN)
    db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    db.commit()
    D.create_world(db, 42)
    yield db
    db.close()


@pytest.fixture
def db(world_db):
    """Each test gets the pristine world and hands it back."""
    yield world_db
    world_db.rollback()


def order_disk(env):
    """A player's own disk, as his C64 leaves it."""
    d = d64.D64(name="MINE")
    d.write("CAMPAIGN", bytes(9000))
    d.write("OUTBOX", cipher.armour(env, "\r").encode())
    return bytes(d.d)


class Player:
    """What the C64 does, in Python."""
    n = 0

    def __init__(self, db, name, near=None):
        Player.n += 1
        self.db, self.addr, self.seq = db, f"p{Player.n}@example.org", 0
        self.marks, self.texts, self.serial = {}, [], 0
        assert "joined" in self.mail(f"JOIN {name}" + (f" NEAR {near}" if near else ""))
        letter = db.execute("SELECT * FROM outbox WHERE to_addr=%s", (self.addr,)).fetchone()
        first = d64.D64(mail.attachments(db, letter["disk"])[0][1])
        assert list(first.files()) == ["LOGISTICA", "POST FINEM", "CODEBOOK", "INBOX", "WORDS"]     # the game comes with the first disk
        code = first.read("CODEBOOK").decode().strip()
        assert code in letter["body"]
        code = code.replace("-", "")
        assert cipher.check(0, code[:26]) == code[26:]
        self.key = cipher._unb32(code[:26])
        self.wid = int.from_bytes(self.key[:2], "little")
        self.read()

    def mail(self, text, disk=None):
        m = EmailMessage()
        m["From"], m["Message-ID"] = self.addr, f"<{random.random()}@x>"
        m.set_content(text)
        if disk:
            m.add_attachment(disk, maintype="application", subtype="octet-stream", filename="MyDisk.D64")
        return mail.receive(self.db, m.as_bytes())

    def order(self, *orders):
        self.seq += 1
        env = cipher.seal(self.key, cipher.ORDERS, self.wid, W.pack_orders(self.seq, orders, self.book, disks.game()[0]))
        self.last = cipher.armour(env)
        return self.mail("Here is my disk.", order_disk(env))

    def cell(self, h):
        """Tests may peek at the umpire's side. The C64 cannot."""
        r = self.db.execute("SELECT cell FROM known WHERE warlord=%s AND h=%s", (self.wid, h)).fetchone()
        return r and r["cell"]

    def peek(self, h):
        """What the seat really has. The report only says it in words."""
        w = self.db.execute("SELECT * FROM warlord WHERE id=%s", (self.wid,)).fetchone()
        at = self.db.execute("SELECT * FROM party WHERE id=%s", (w["party"],)).fetchone() if w["party"] else \
            self.db.execute("SELECT * FROM place WHERE id=%s", (w["seat"],)).fetchone()
        at = at or dict(gear={}, men=0)
        ships = bool(at.get("ship")) if not h else self.db.execute("SELECT count(*) n FROM ship WHERE cell=%s", (w["seat"],)).fetchone()["n"]
        return dict(gear={int(k): v for k, v in at["gear"].items()}, pop=at.get("pop", at.get("men")), ships=int(ships), renown=w["renown"])

    def h(self, cell, name="X"):
        """The player's number for a cell, as if he had been told of it."""
        World(self.db).learn(self.wid, [dict(kind=W.RUIN, cell=cell, name=name, a=0)])
        return self.db.execute("SELECT h FROM known WHERE warlord=%s AND cell=%s", (self.wid, cell)).fetchone()["h"]

    def read(self):
        for r in self.db.execute("DELETE FROM outbox WHERE to_addr=%s AND disk IS NOT NULL RETURNING *", (self.addr,)).fetchall():
            disk = d64.D64(mail.attachments(self.db, r["disk"])[0][1])
            words = disk.read("WORDS") or disk.read("NEW WORDS")
            if words:
                self.book = int.from_bytes(cipher.signed(self.key, words)[1:3], "little")
            for env in cipher.dearmour(disks.from_petscii(disk.read("INBOX"))):
                rep = W.unpack_report(cipher.unseal(self.key, env))
                if rep["serial"] <= self.serial:
                    continue                                    # disks repeat themselves
                assert rep["book"] == self.book
                assert rep["serial"] == self.serial + 1
                self.serial = rep["serial"]
                self.seat, self.day, self.lines = dict(self.peek(rep["h"]), h=rep["h"], id=self.cell(rep["h"]), shown=rep["books"]), rep["day"], rep["lines"]
                self.texts += rep["texts"]
                for m in rep["marks"]:
                    if m["kind"] == W.GONE:
                        self.marks.pop(m["num"], None)
                    else:
                        self.marks[m["num"] or f"h{m['h']}"] = dict(m, cell=self.cell(m["h"]))


def turn(db, *players, days=1):
    for _ in range(days):
        w = World(db)
        w.turn()
        for p in players:
            mail.send_satchels(db, w, w.warlord(p.wid))
            p.read()
    return w


def safe_roads(monkeypatch):
    monkeypatch.setattr(R, "HAZARD", [0] * 12)
    monkeypatch.setattr(World, "raiders", lambda self: None)


def slip(p, *steps, men=1, **kw):
    """slip(p, ("GO", cell), ("HEAD", "EAST", 6), "RETURN")"""
    out = []
    for st in steps:
        v, *a = (st,) if isinstance(st, str) else st
        verb = R.VERBS.index(v)
        if verb == R.GO:
            out.append((verb, p.h(a[0]), 0))
        elif verb == R.HEAD:
            out.append((verb, g.COMPASS.index(a[0]) + 1, a[1]))
        else:
            out.append((verb, 0, a[0] if a else 0))
    return dict(op=W.SEND, origin=p.seat["h"], men=men, steps=out, **kw)


def test_cipher_vector_and_tamper():
    k = bytes([0, 1, 2, 3, 8, 9, 10, 11, 16, 17, 18, 19, 24, 25, 26, 27])
    pt = (0x7475432D).to_bytes(4, "little") + (0x3B726574).to_bytes(4, "little")
    assert cipher.block(cipher.schedule(k), pt) == (0x454E028B).to_bytes(4, "little") + (0x8C6FA548).to_bytes(4, "little")
    env = cipher.seal(k, 1, 5, b"attack at dawn")
    for i in range(1, len(env)):
        bad = bytearray(env); bad[i] ^= 1
        with pytest.raises(cipher.Garbled):
            cipher.unseal(k, bytes(bad))


def test_typing_slips_are_caught():
    text = cipher.armour(cipher.seal(bytes(16), 1, 5, bytes(range(60))))
    lines = text.split("\n")
    rng, missed = random.Random(1), 0
    for _ in range(400):
        ln = list(lines[2]); i, j = rng.sample([k for k, c in enumerate(ln) if c != " "], 2)
        if ln[i] == ln[j]: continue
        ln[i], ln[j] = ln[j], ln[i]
        try:
            cipher.dearmour("\n".join([lines[0], lines[1], "".join(ln)] + lines[3:])); missed += 1
        except cipher.Garbled: pass
    assert missed <= 2          # only 0/Z slips can hide, and the seal catches those


def test_grid_round_trips():
    rng = random.Random(3)
    for c in [0, g.NCELLS - 1] + [rng.randrange(g.NCELLS) for _ in range(500)]:
        assert g.from_latlon(*g.latlon(c)) == c
    for c in [rng.randrange(g.NCELLS) for _ in range(300)]:
        assert all(g.km(c, n) < 75 for n, _ in g.neighbours(c) if 60 < c // 800 < g.SHEETS - 60)


def test_nothing_is_known_until_someone_walks_home(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "ADA", "PRAGUE")
    towns = sorted((m for m in p.marks.values() if m["kind"] == W.FREE), key=lambda m: g.days(m["cell"], p.seat["id"]))
    assert towns and all(m["a"] == 0 for m in towns)       # names from the old atlas, no news
    t = towns[0]
    p.order(slip(p, ("GO", t["cell"]), "RETURN"))
    walked = 0
    key = f"h{t['h']}"
    while p.marks[key]["a"] == 0:
        turn(db, p); walked += 1
        assert walked < 40
    assert walked >= 2 * int(g.days(t["cell"], p.seat["id"]))
    assert p.marks[key]["day"] < p.day               # and the news is already old


def test_two_days_food_is_two_days(db, monkeypatch):
    """Alone in a land with nothing to eat, a man gets about three cells."""
    safe_roads(monkeypatch)
    monkeypatch.setattr(R, "FORAGE", [0] * 12)
    p = Player(db, "BO", "PRAGUE")
    db.execute("DELETE FROM place WHERE owner IS NULL")

    t = db.execute("SELECT c.id FROM cell c, cell s WHERE s.id=%s AND c.landmass=s.landmass AND c.terrain<>11 AND "
                   "abs(c.lat-s.lat)<.3 AND c.lon-s.lon BETWEEN 4 AND 5 LIMIT 1", (p.seat["id"],)).fetchone()["id"]
    p.order(slip(p, ("GO", t), "RETURN"))
    turn(db, p, days=12)
    assert not db.execute("SELECT 1 FROM party WHERE owner=%s", (p.wid,)).fetchone()
    assert any(m["kind"] == W.BAND for m in p.marks.values())   # and nobody has told the warlord
    turn(db, p, days=60)
    assert any("No sign of" in t for t in p.texts)


def test_more_food_goes_further_but_slower(db, monkeypatch):
    safe_roads(monkeypatch)
    monkeypatch.setattr(R, "FORAGE", [0] * 12)
    p = Player(db, "BEA", "PRAGUE")
    db.execute("DELETE FROM place WHERE owner IS NULL")
    w = World(db)
    man = lambda food: w.speed(dict(men=1, carts=0, mounted=False, food=food, wood=0, gear={}))
    assert man(1) == man(2) == 10 and man(4) == 9 and man(10) == 6
    p.order(slip(p, ("HEAD", "EAST", 4), "RETURN"), slip(p, ("HEAD", "EAST", 4), "RETURN", cargo=7),
            slip(p, ("HEAD", "EAST", 1), "RETURN", cargo=500))
    turn(db, p)
    assert sorted(r["food"] for r in db.execute("SELECT food FROM party WHERE owner=%s", (p.wid,)).fetchall()) == [1, 8, 9]
    assert any("all a back will bear" in t for t in p.texts)
    turn(db, p, days=20)
    print("\n".join(p.texts))
    assert sum("4 days east" in t for t in p.texts) == 1        # the one with nine days' food lived to tell it


def test_a_messenger_can_be_packed_for_the_trip(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "BUD", "PRAGUE")
    t = next(m for m in p.marks.values() if m["kind"] == W.FREE)
    db.execute("UPDATE place SET owner=%s, last_word=75 WHERE id=%s", (p.wid, t["cell"]))
    World(db).know(p.wid, "", [dict(kind=W.OWN, cell=t["cell"], day=75, name="X", a=1, b=0)])
    p.order(dict(op=W.WORK, flags=4 << W.PACK_SHIFT, origin=t["h"], work=[6, 1, 1, 1, 1, 0]))
    turn(db, p)
    assert db.execute("SELECT food FROM party WHERE owner=%s", (p.wid,)).fetchone()["food"] == 5


def test_depots_carry_a_messenger_further(db, monkeypatch):
    safe_roads(monkeypatch)
    monkeypatch.setattr(R, "FORAGE", [0] * 12)
    p = Player(db, "CY", "PRAGUE")
    db.execute("DELETE FROM place WHERE owner IS NULL")
    t = db.execute("SELECT c.id FROM cell c, cell s WHERE s.id=%s AND c.landmass=s.landmass AND c.terrain<>11 AND "
                   "abs(c.lat-s.lat)<.3 AND c.lon-s.lon BETWEEN 3 AND 4 LIMIT 1", (p.seat["id"],)).fetchone()["id"]
    path = World(db).paths.find(p.seat["id"], t)[:8]
    t = path[-1]                    # a week out; the last larder is one day short of it
    p.order(slip(p, ("GO", path[2]), "DROP", "RETURN", men=10, carts=10, cargo=400), slip(p, ("GO", path[4]), "DROP", "RETURN", men=10, carts=10, cargo=400),
            slip(p, ("GO", path[6]), "DROP", "RETURN", men=10, carts=10, cargo=400))
    turn(db, p, days=25)
    assert any("buried" in t for t in p.texts)
    p.order(slip(p, ("GO", t), "RETURN"))
    turn(db, p, days=45)
    assert any(x.count("march") and "Nobody lives here" in x or "It is glass" in x for x in p.texts), p.texts


def test_orders_take_time_and_distance(db, monkeypatch):
    """An order for another town is a man walking there first."""
    safe_roads(monkeypatch)
    p = Player(db, "DEE", "PRAGUE")
    t = next(m for m in p.marks.values() if m["kind"] == W.FREE)
    db.execute("UPDATE place SET owner=%s, last_word=75 WHERE id=%s", (p.wid, t["cell"]))
    order = dict(op=W.WORK, origin=t["h"], work=[1, 2, 3, 4, 0, 0])
    p.order(order); turn(db, p)
    assert "never been yours" in p.texts[-1]
    World(db).know(p.wid, "", [dict(kind=W.OWN, cell=t["cell"], day=75, name="X")])
    p.order(order); turn(db, p)
    get = lambda: db.execute("SELECT work_farm FROM place WHERE id=%s", (t["cell"],)).fetchone()["work_farm"]
    assert get() == 7
    turn(db, p, days=30)
    assert get() == 1 and any("sets 1 in ten" in x for x in p.texts)


def test_silence_loses_towns(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "EVE", "PRAGUE")
    t = next(m for m in p.marks.values() if m["kind"] == W.FREE)
    db.execute("UPDATE place SET owner=%s, last_word=75 WHERE id=%s", (p.wid, t["cell"]))
    turn(db, p, days=R.BREAK_AT + 25)
    assert db.execute("SELECT owner FROM place WHERE id=%s", (t["cell"],)).fetchone()["owner"] is None
    assert any("No word from you" in x for x in p.texts) and any("stopped waiting" in x for x in p.texts)


def test_war_and_the_fall_of_a_seat(db, monkeypatch):
    safe_roads(monkeypatch)
    a, b = Player(db, "FEN", "PRAGUE"), Player(db, "GUS", "PRAGUE")
    db.execute("UPDATE place SET pop=3000, arms=1500, wood=1100, food=90000 WHERE id=%s", (a.seat["id"],))
    a.order(slip(a, ("GO", b.seat["id"]), "TALK", text="YIELD OR BURN", men=6, carts=3, cargo=120),
            slip(a, ("GO", b.seat["id"]), "STORM", men=400, arms=400, carts=250, cargo=10000))
    turn(db, a, b, days=60)
    assert any('"YIELD OR BURN"' in x for x in b.texts)
    assert any("is yours. It cost" in x for x in a.texts), a.texts
    assert any("nowhere left to run" in x for x in b.texts)
    assert "refused" in b.order(slip(b, ("GO", a.seat["id"]), "RETURN"))


def test_replays_and_forgeries(db):
    p, q = Player(db, "HAL"), Player(db, "IKE")
    assert "orders 1: 1" in p.order(dict(op=W.WORK, origin=p.seat["h"], work=[6, 1, 1, 1, 1, 0]))
    assert "already had it" in q.mail("", p.last.encode())              # anyone may post it; it counts once
    env = cipher.seal(q.key, cipher.ORDERS, p.wid, W.pack_orders(9, []))
    assert "refused" in q.mail("", cipher.armour(env).encode())   # q cannot sign as p
    assert "refused" in p.mail("", p.last.replace(p.last.split("\n")[1][0:5], "ZZZZZ").encode())
    m = EmailMessage(); m["From"] = "x@y.z"; m["Auto-Submitted"] = "auto-replied"; m.set_content("JOIN BOT")
    assert "ignored" in mail.receive(db, m.as_bytes())
    m = EmailMessage(); m["From"] = "x@y.z"; m.set_content("hello there")
    assert "ignored" in mail.receive(db, m.as_bytes())


def test_long_road_ambition(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "JAN", "PRAGUE")
    t = db.execute("SELECT p.id FROM place p JOIN cell c USING (id) WHERE c.terrain=2").fetchall()
    t = min((r["id"] for r in t if g.days(r["id"], p.seat["id"]) > 7), key=lambda c: g.days(c, p.seat["id"]))
    name = db.execute("SELECT name FROM place WHERE id=%s", (t,)).fetchone()["name"]
    p.order(dict(op=W.AMBITION, kind=R.ROAD, name=name), slip(p, ("GO", t), "RETURN"), slip(p, ("GO", t), "RETURN"), slip(p, ("GO", t), "RETURN"))
    turn(db, p, days=60)
    assert p.seat["renown"] >= 35 and any("It is done" in x for x in p.texts), p.texts


def test_compound_order(db, monkeypatch):
    """Go to a town, head east, six days, return: and hear all of it."""
    safe_roads(monkeypatch)
    p = Player(db, "LEA", "PRAGUE")
    t = min((m for m in p.marks.values() if m["kind"] == W.FREE), key=lambda m: g.days(m["cell"], p.seat["id"]))
    p.order(slip(p, ("GO", t["cell"]), ("HEAD", "EAST", 6), "RETURN"))
    n = len(p.texts)
    for _ in range(70):
        turn(db, p)
        if any("6 days east" in x for x in p.texts):
            break
    print("\n".join(p.texts[n - 1:]))
    legs = [int(re.match(r"Day (\d+)", x)[1]) for x in p.texts if f"{t['name']} answers to" in x or "6 days east" in x]
    assert legs[1] - legs[0] == 6                               # six days means six days
    assert any(f"{t['name']} answers to" in x for x in p.texts) and any("6 days east" in x for x in p.texts)
    assert sum(m["kind"] == W.FREE and m["a"] > 0 for m in p.marks.values()) >= 2


def test_one_caravan_many_depots(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "MAX", "OMAHA")
    p.order(slip(p, ("HEAD", "WEST", 3), ("DROP", 60), ("HEAD", "WEST", 3), ("DROP", 60), "RETURN", men=10, carts=10, cargo=400))
    turn(db, p, days=30)
    assert sum(m["kind"] == W.DEPOT and m["a"] == 60 for m in p.marks.values()) == 2, p.texts


def test_no_position_ever_leaks(db, monkeypatch):
    """No coordinate, map reference or cell number may leave the server."""
    p = Player(db, "KIT", "PRAGUE")
    raw = []
    real = W.unpack_report
    monkeypatch.setattr(W, "unpack_report", lambda b: raw.append(b) or real(b))
    p.order(slip(p, ("HEAD", "NORTH", 6), "RETURN"), slip(p, ("HEAD", "EAST", 6), "DROP", men=12, carts=6, cargo=200),
            slip(p, ("HEAD", "SOUTH", 6), ("HOLD", 2), men=12), slip(p, ("HEAD", "WEST", 6), ("DIG", 2), men=12),
            slip(p, ("HEAD", "SOUTH-WEST", 6), "SETTLE", men=50, text="NEW HOPE"))
    turn(db, p, days=40)
    print("\n".join(p.texts))
    assert len(p.texts) > 8 and not any(re.search(r"\d{3}-\d{4}|\bmap\b", t) for t in p.texts)
    cells = {c["cell"] for c in db.execute("SELECT cell FROM known WHERE warlord=%s", (p.wid,)).fetchall()}
    assert len(cells) > 4
    for b in raw:
        for m in real(b)["marks"]:
            assert m["h"] < 300
        assert not any(c.to_bytes(3, "little") in b for c in cells)


def test_dead_reckoning_stops_at_the_sea(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "LOU", "LISBON")
    p.order(*[slip(p, ("HEAD", "WEST", 30), "RETURN")] * 4)      # four, because some starve
    turn(db, p, days=60)
    assert any("Water stopped us" in t and "Water to the" in t or "Nobody left" in t for t in p.texts), p.texts


def guns_of(p, make=None):
    return sum(v[0] for k, v in p.seat["gear"].items() if make is None or k == make)


def test_guns_follow_the_real_world(db):
    us, jp, de = Player(db, "SAM", "OMAHA"), Player(db, "KEN", "OSAKA"), Player(db, "UWE", "NURNBERG")
    assert 80 < guns_of(us) < 130 and guns_of(jp) <= 4 and 8 < guns_of(de) < 30
    assert list(us.seat["gear"]) == [1] and list(de.seat["gear"]) == [3]
    t = {r["country"]: r["n"] for r in db.execute(
        "SELECT make country, sum((SELECT sum((v.value->>0)::int) FROM jsonb_each(gear) v)) n FROM place GROUP BY make").fetchall()}
    assert t[1] > sum(n or 0 for k, n in t.items() if k != 1)          # half the world's guns are American


def test_rounds_fit_only_their_own_make():
    w = World.__new__(World)
    assert w.gunners({"1": [50, 0], "3": [0, 5000]}, 60) == 0          # American rifles, European cartridges
    assert w.gunners({"1": [50, 1000], "3": [10, 200]}, 60) == 60
    g1 = {"1": [50, 1000]}
    assert w.gunners(g1, 30, fire=True) == 30 and g1 == {"1": [50, 400]}
    assert w.gunners(g1, 30) == 20                                     # and next time only twenty can shoot
    bare = dict(arms=0, bows=0, shields=0, medium=0, heavy=0)
    assert w.force(bare, 100, 60, (100, 0, False))[0] > 3 * w.force(bare, 100, 0, (100, 0, False))[0]


def test_guns_weigh_and_bread_gives_way(db):
    p = Player(db, "ABE", "OMAHA")
    db.execute("""UPDATE place SET gear='{"1":[60,9000]}', carts=5 WHERE id=%s""", (p.seat["id"],))
    n = 60
    p.order(slip(p, ("HEAD", "WEST", 2), "RETURN", men=20, carts=5, cargo=9999, guns=20, rounds=5000))
    turn(db, p)
    b = db.execute("SELECT * FROM party WHERE owner=%s", (p.wid,)).fetchone()
    assert b["gear"]["1"][0] == 20 and b["gear"]["1"][1] == 5000
    assert b["food"] + 20 <= 5 * R.CART_HOLDS['food'] - (5000 - 800) / R.ROUNDS_PER_RATION + 20 * R.BACK_MAX
    assert guns_of(p) == n - 20


def test_ships_are_rare_and_cross_oceans(db, monkeypatch):
    safe_roads(monkeypatch)
    assert db.execute("SELECT count(*) n FROM ship").fetchone()["n"] == R.SHIPS
    p = Player(db, "ROB", "NORFOLK")
    w = World(db)
    port = db.execute("SELECT id FROM place WHERE make=1 AND name='NORFOLK' OR name='ATLANTIC CITY' OR name='SAVANNAH' LIMIT 1").fetchone()
    far = db.execute("SELECT p.id FROM place p JOIN cell c USING (id) WHERE make=3 AND lat BETWEEN 36 AND 50 AND lon < -1 ORDER BY lon LIMIT 1").fetchone()["id"]
    assert w.paths.find(p.seat["id"], far, 0) is None
    p.order(slip(p, ("GO", far), "STORM", men=100, flags=W.F_BOAT))
    turn(db, p)
    assert not db.execute("SELECT 1 FROM party WHERE owner=%s", (p.wid,)).fetchone(), "a raft must not cross the Atlantic"
    # launch her from the nearest shore town and move the player there
    shore = next(r["id"] for r in db.execute("SELECT p.id FROM place p JOIN cell c USING (id) WHERE make=1 AND lon > -82 AND lat BETWEEN 30 AND 45 "
                 "AND owner IS NULL ORDER BY lon DESC").fetchall() if w.paths.find(r["id"], far, 2, r["id"]))
    db.execute("UPDATE place SET owner=NULL WHERE id=%s", (p.seat["id"],))
    db.execute("UPDATE place SET owner=%s, belief=id, pop=600, food=40000, wood=900, carts=60, arms=200, gear='{\"1\":[140,20000]}' WHERE id=%s", (p.wid, shore))
    db.execute("UPDATE warlord SET seat=%s WHERE id=%s", (shore, p.wid))
    db.execute("DELETE FROM ship WHERE cell=%s AND id<>1", (shore,))
    db.execute("UPDATE ship SET cell=%s, crew=NULL WHERE id=1", (shore,))
    World(db).know(p.wid, "", [dict(kind=W.OWN, cell=shore, day=75, name="PORT", a=600, b=0)])
    turn(db, p)
    assert p.seat["ships"] == 1
    p.order(slip(p, ("GO", far), "STORM", men=140, arms=140, carts=60, cargo=1000, guns=140, rounds=20000, flags=W.F_SHIP | W.F_LEAD))
    for _ in range(120):
        turn(db, p)
        if p.seat["h"] and p.seat["id"] == far:
            break
    print("\n".join(p.texts[-6:]))
    assert p.seat["id"] == far, "the yanks took the mainland"
    assert p.seat["gear"][1][1] < 20000 and db.execute("SELECT cell FROM ship WHERE id=1").fetchone()["cell"] != shore


def test_the_warlord_moves_and_the_mail_follows(db, monkeypatch):
    safe_roads(monkeypatch)
    monkeypatch.setattr(R, "FORAGE", [1] * 12)
    p = Player(db, "IDA", "PRAGUE")
    old = p.seat["id"]
    near = sorted((m for m in p.marks.values() if m["kind"] == W.FREE), key=lambda m: g.days(m["cell"], old))
    new, third = near[0], near[1]
    for t in (new, third):
        db.execute("UPDATE place SET owner=%s, last_word=75, belief=%s, food=9000 WHERE id=%s", (p.wid, old, t["cell"]))
        World(db).know(p.wid, "", [dict(kind=W.OWN, cell=t["cell"], day=75, name=t["name"], a=1, b=0)])
    # someone is out when he leaves, and will come home to an empty chair
    p.order(slip(p, ("HEAD", "SOUTH", 4), "RETURN"), slip(p, ("GO", new["cell"]), men=20, carts=5, cargo=200, flags=W.F_LEAD))
    turn(db, p)
    assert p.seat["h"] == 0 and p.seat["pop"] == 20                       # on the road
    for _ in range(12):
        turn(db, p)
    assert p.seat["id"] == new["cell"]
    belief = lambda c: db.execute("SELECT belief FROM place WHERE id=%s", (c,)).fetchone()["belief"]
    assert belief(old) == new["cell"] and belief(third["cell"]) == old    # the third town has not heard
    turn(db, p, days=25)
    assert any("4 days south" in t for t in p.texts), p.texts             # sent on from the old seat
    World(db).send_news(p.wid, third["cell"], "STALE NEWS")
    turn(db, p, days=20)
    assert any("STALE NEWS" in t for t in p.texts)
    db.execute("UPDATE place SET last_word=130 WHERE id=%s", (third["cell"],))
    p.order(dict(op=W.SPREAD))
    turn(db, p, days=20)
    print("\n".join(p.texts))
    assert belief(third["cell"]) == new["cell"]


def test_he_can_command_from_the_road_and_die_there(db, monkeypatch):
    safe_roads(monkeypatch)
    monkeypatch.setattr(R, "FORAGE", [1] * 12)
    p = Player(db, "LIL", "PRAGUE")
    p.order(slip(p, ("HEAD", "EAST", 20), "RETURN", men=10, flags=W.F_LEAD))
    turn(db, p, days=3)
    num = db.execute("SELECT num FROM party WHERE owner=%s", (p.wid,)).fetchone()["num"]
    p.order(dict(op=W.RECALL, num=num, steps=[(R.HEAD, 5, 2), (R.WAIT, 0, 30)]))
    turn(db, p, days=3)
    assert any("2 days south" in t for t in p.texts)                      # he hears it at once: he is there
    p.order(slip(p, ("HEAD", "EAST", 2)))
    turn(db, p)
    assert any("Only a town" in t for t in p.texts)
    monkeypatch.setattr(R, "FORAGE", [0] * 12)
    db.execute("UPDATE party SET food=0 WHERE owner=%s", (p.wid,))
    turn(db, p, days=30)
    assert any("You died on the road" in t for t in p.texts)
    assert not db.execute("SELECT alive FROM warlord WHERE id=%s", (p.wid,)).fetchone()["alive"]


def two_neighbours(db, monkeypatch):
    safe_roads(monkeypatch)
    monkeypatch.setattr(R, "FORAGE", [1] * 12)
    a, b = Player(db, "ANN", "PRAGUE"), Player(db, "BOB", "PRAGUE")
    for p in (a, b):
        db.execute("UPDATE place SET wood=600, food=60000, pop=900 WHERE id=%s", (p.seat["id"],))
        p.gear = lambda p=p: db.execute("SELECT gear FROM place WHERE id=%s", (p.seat["id"],)).fetchone()["gear"].get("3", [0, 0])
    db.execute("""UPDATE place SET gear='{"3":[50,20000]}' WHERE id=%s""", (a.seat["id"],))
    db.execute("""UPDATE place SET gear='{"3":[50,0]}' WHERE id=%s""", (b.seat["id"],))
    return a, b


def test_letters_go_both_ways(db, monkeypatch):
    a, b = two_neighbours(db, monkeypatch)
    letter = "BROTHER, THE WINTER IS LONG AND YOUR WALLS ARE THIN. SEND ME WORD OF THE ROAD EAST, AND I WILL SEND YOU BREAD. " \
             "DO NOT TRUST THE MAN IN VIENNA. BURN THIS."
    assert len(letter) <= R.LETTER
    a.order(slip(a, ("GO", b.seat["id"]), "TALK", "RETURN", text=letter, cargo=6))
    for _ in range(60):
        turn(db, a, b)
    got = [t for t in b.texts if "A letter from ANN" in t]
    assert got and letter in got[0] and any("took your letter in" in t for t in a.texts)
    h = next(m["h"] for m in b.marks.values() if m.get("cell") == a.seat["id"])        # he can write back: he was told the road
    b.order(dict(op=W.SEND, origin=b.seat["h"], men=1, cargo=6, steps=[(R.GO, h, 0), (R.TALK, 0, 0)], text="NO."))
    turn(db, a, b, days=60)
    assert any('A letter from BOB' in t and '"NO."' in t for t in a.texts), b.texts


def offer(p, target, give, want, every=0, **kw):
    o = slip(p, ("GO", target), "RETURN", **kw)
    o["steps"][1:1] = [(R.OFFER, W.pack_good(*give[:2], every), give[2]), (R.FOR, W.pack_good(*want[:2]), want[2])]
    return o


def test_a_trade_route(db, monkeypatch):
    a, b = two_neighbours(db, monkeypatch)
    a.order(offer(a, b.seat["id"], (R.ROUNDS, 3, 1000), (R.FOOD, 0, 300), every=30, cargo=6))
    turn(db, a, b, days=40)
    said = next(t for t in b.texts if "offers a bargain" in t)
    assert "You give 300 rations for 1000 European rounds, every 30 days" in said
    assert a.gear()[1] == 20000                                            # nothing moves until he agrees
    b.order(dict(op=W.DEAL, id=99, what=W.ACCEPT), dict(op=W.DEAL, id=int(re.search(r"ACCEPT (\d+)", said)[1]), what=W.ACCEPT, flags=4 << W.PACK_SHIFT))
    turn(db, a, b, days=130)
    print("\n".join(t for p in (a, b) for t in p.texts if "argain" in t))
    trips = sum("a caravan brought 1000 European rounds" in t for t in b.texts)
    assert trips >= 2 and b.gear()[1] == 1000 * trips
    assert sum("are bringing 300 rations" in t for t in a.texts) >= 2
    assert any("no bargain 99" in t for t in b.texts)
    b.order(dict(op=W.DEAL, id=1, what=W.END))
    turn(db, a, b, days=80)
    assert any("would not trade with us" in t for t in a.texts), a.texts[-5:]
    n = b.gear()[1]
    turn(db, a, b, days=40)
    assert b.gear()[1] == n


def test_robbers_take_the_caravan(db, monkeypatch):
    a, b = two_neighbours(db, monkeypatch)
    a.order(offer(a, b.seat["id"], (R.GUNS, 3, 20), (R.FOOD, 0, 200), cargo=6))
    turn(db, a, b, days=40)
    b.order(dict(op=W.DEAL, id=int(re.search(r"ACCEPT (\d+)", " ".join(b.texts))[1]), what=W.ACCEPT))
    for _ in range(60):
        turn(db, a, b)
        c = db.execute("SELECT * FROM party WHERE route IS NOT NULL").fetchone()
        if c:
            break
    assert a.gear()[0] == 30
    w = World(db)
    w.moving = True
    thief = w.launch(b.wid, "band", c["path"][-1], a.seat["id"], men=80, arms=80, food=900.0, plan=[[R.HOLD, 0, 9]], belief=b.seat["id"])
    thief["cell"], thief["leg"] = c["cell"], "hold"
    w.save(thief)
    for _ in range(20):
        if w.meet(w.party(c["id"])):
            break
    assert w.guns(w.party(thief["id"])["gear"]) == 20                      # the thief has the guns
    turn(db, a, b, days=60)
    assert any("has not come back" in t for t in a.texts)                  # and all ANN knows is that nobody returned


def test_a_hostile_year(db):
    """Many warlords, random orders of every kind, a year of it. Nothing may
    break, go negative, or leak a satchel that will not decode."""
    rng = random.Random(9)
    ps = [Player(db, f"W{i}", rng.choice(["CAIRO", "LYON", "OSAKA", "PRAGUE", None])) for i in range(12)]
    for day in range(int(os.environ.get("LOGISTICA_TEST_DAYS", 360))):
        for p in ps:
            if rng.random() < .15 and db.execute("SELECT alive FROM warlord WHERE id=%s", (p.wid,)).fetchone()["alive"]:
                cells = [m["h"] for m in p.marks.values()] + [rng.randrange(60)]
                own = [m["h"] for m in p.marks.values() if m["kind"] == W.OWN and not m["num"]] or [p.seat["h"]]
                nums = [m["num"] for m in p.marks.values() if m["num"]] or [7]
                f, s = rng.randint(4, 9), rng.randint(0, 1)
                plan = [(rng.choice([1, 2]), 0, 0)] + [(rng.randint(1, 13), 0, 0) for _ in range(rng.randrange(6))]
                plan = [(v, rng.choice(cells) if v == R.GO else rng.randint(1, 8), rng.choice([0, 1, 5, 12, 65535]))
                        for v, _, _ in plan]
                os_ = [dict(op=W.SEND, flags=rng.choice([0, 0, 1, 2, 4, 8, 16, 24, 31, 100, 255]), guns=rng.choice([0, 0, 5, 300]), rounds=rng.choice([0, 200, 9000]),
                            make=rng.choice([0, 0, 3]), origin=rng.choice(own), men=rng.choice([1, 1, 5, 50, 900]),
                            arms=rng.choice([0, 40]), carts=rng.choice([0, 5]), cargo=rng.choice([0, 200, 65535]),
                            text="HELLO THERE"[:rng.randrange(12)], steps=plan),
                       dict(op=W.WORK, origin=rng.choice(own), work=[f, s, 10 - f - s, 0, 0, 0]),
                       dict(op=W.SPREAD), dict(op=W.DEAL, id=rng.randint(1, 30), what=rng.choice([1, 1, 2])),
                       offer(p, rng.choice([q.seat["id"] for q in ps if q is not p and q.seat["id"]] or [p.seat["id"]]),
                             (R.FOOD, 0, 50), (R.ROUNDS, 3, 60), rng.choice([0, 20]), men=2, cargo=16) if p.seat["h"] else dict(op=W.SPREAD),
                       dict(op=W.RECALL, num=rng.choice(nums), steps=plan),
                       dict(op=W.AMBITION, kind=rng.randrange(6), n=rng.randrange(2000), name=rng.choice(["LONDON", "VIENNA", "NARNIA", ""]))]
                p.order(*rng.sample(os_, 3))
        turn(db, *ps)
        assert not db.execute("SELECT 1 FROM warlord w LEFT JOIN party p ON p.id=w.party WHERE alive AND w.party IS NOT NULL AND p.id IS NULL").fetchone()
        bad = "(value->>0)::int < 0 OR (value->>1)::int < 0"
        assert not db.execute(f"SELECT 1 FROM place, jsonb_each(gear) WHERE {bad} UNION ALL SELECT 1 FROM party, jsonb_each(gear) WHERE {bad}").fetchone()
    r = db.execute("SELECT count(*) FILTER (WHERE kind='camp') camps, count(*) FILTER (WHERE owner IS NOT NULL) owned FROM place").fetchone()
    print(r, sum(len(p.texts) for p in ps), "reports")
    print("\n".join(rng.sample([t for p in ps for t in p.texts], 40)))


def on_disk(w, data):
    text = disks.from_petscii(d64.D64(data).read("INBOX"))
    return [W.unpack_report(p) for e in cipher.dearmour(text) if (p := cipher.unseal(bytes(w["key"]), e)) and e[0] == cipher.REPORT]


def test_players_and_their_disks(db, tmp_path):
    from logistica import players
    w = players.add(db, "Nell", None, "PRAGUE")                 # no email: nothing is posted
    assert not db.execute("SELECT 1 FROM outbox").fetchone()
    with pytest.raises(players.No):
        players.add(db, "OTTO", "not an address")
    o = players.add(db, "OTTO", "otto@example.org")
    with pytest.raises(players.No):
        players.add(db, "OTTO TWO", "OTTO@example.org")
    first = d64.D64(disks.make(db, w, *disks.due(db, w)))
    assert first.read("LOGISTICA") and first.read("CODEBOOK").decode().strip() == players.codebook(w)
    game = World(db)
    for _ in range(3):
        game.turn()
        for x in (w, o):
            mail.send_satchels(db, game, game.warlord(x["id"]))
        assert players.write_turn(db, tmp_path, game.day) == 2
    f = tmp_path / f"turn-{game.day:05d}" / "report-nell.d64"
    assert list(d64.D64(f.read_bytes()).files()) == ["INBOX", "NEW WORDS", "UPDATE 1", "UPDATE 2", "UPDATE 3"]     # not a word from his machine yet
    assert [r["serial"] for r in on_disk(w, f.read_bytes())] == [2, 3, 4]        # no orders yet: he may have missed some
    with pytest.raises(cipher.Garbled):
        on_disk(o, f.read_bytes())                              # nobody else can open it
    ids = {d64.D64(p.read_bytes()).sec(18, 0)[0xA2:0xA4].tobytes() for p in tmp_path.glob("*/*.d64")}
    assert len(ids) == 6                                        # or a 1541 would not notice the swap
    new = players.rekey(db, players.get(db, str(w["id"])))
    assert new["key"] != w["key"] and new["key"][:2] == w["key"][:2]
    again = disks.make(db, new, *players.disk(db, new, True))
    assert len(on_disk(new, again)) == 4 and d64.D64(again).read("LOGISTICA")    # a new start, sealed with the new book
    with pytest.raises(cipher.Garbled):
        on_disk(w, again)
    players.remove(db, new)
    assert not players.get(db, str(w["id"]))["alive"]
    assert not db.execute("SELECT 1 FROM place WHERE owner=%s", (w["id"],)).fetchone()


def test_petscii():
    code = cipher.armour(cipher.seal(bytes(16), 1, 5, bytes(range(60))))
    disk = disks.to_petscii(code)
    assert set(disk) <= {13, *range(0x20, 0x5B)} and cipher.dearmour(disks.from_petscii(disk)) == cipher.dearmour(code)
    shifted = bytes(c + 0x80 if 0x41 <= c <= 0x5A else 0xA0 if c == 32 else c for c in disk)      # saved in the other case
    for other in (shifted, code.lower().encode(), code.replace("\n", "\r\n").encode()):
        assert cipher.dearmour(disks.from_petscii(other)) == cipher.dearmour(code)


def test_crooked_disks_do_no_harm(db):
    p = Player(db, "VIC")
    env = cipher.seal(p.key, cipher.ORDERS, p.wid, W.pack_orders(1, [dict(op=W.WORK, origin=p.seat["h"], work=[6, 1, 1, 1, 1, 0])]))
    good, rng = order_disk(env), random.Random(4)
    assert "no OUTBOX" in p.mail("", bytes(d64.D64(name="EMPTY").d))
    assert "refused" in p.mail("", b"not a disk at all")
    loop = bytearray(good); at = sum(d64.SPT[:17]) * 256 + 256; loop[at:at + 2] = bytes([18, 1]); loop[at + 34:at + 64] = bytes(30)
    p.mail("", bytes(loop))                                     # a directory that chases its own tail
    for _ in range(150):
        bad = bytearray(good)
        for _ in range(rng.choice([1, 20, 2000])):
            bad[rng.randrange(sum(d64.SPT[:17]) * 256, sum(d64.SPT[:18]) * 256) if rng.random() < .7 else rng.randrange(len(bad))] = rng.randrange(256)
        p.mail("", bytes(bad))
    assert db.execute("SELECT count(*) n FROM orders WHERE warlord=%s", (p.wid,)).fetchone()["n"] == 1
    assert "already had it" in p.mail("", good)
    assert db.execute("SELECT 1 FROM outbox WHERE to_addr=%s AND body LIKE '%%already reached us%%'", (p.addr,)).fetchone()


def test_a_turn_by_hand(db, tmp_path, monkeypatch):
    from logistica import manual, players
    safe_roads(monkeypatch)
    ann, bob, cy = (players.add(db, n, None, "PRAGUE") for n in ("Ann Lee", "BOB", "CY"))
    assert manual.write_reports(db, tmp_path) == 3
    assert d64.D64((tmp_path / "report-ann-lee.d64").read_bytes()).read("LOGISTICA")
    disk = lambda w, seq, *o: order_disk(cipher.seal(bytes(w["key"]), cipher.ORDERS, w["id"], W.pack_orders(seq, o)))
    work = dict(op=W.WORK, origin=1, work=[5, 1, 1, 1, 2, 0])
    (tmp_path / "Order-BOB.D64").write_bytes(disk(bob, 1, work))
    (tmp_path / "order-ann-lee.d64").write_bytes(disk(ann, 1, work) + bytes(683))       # with error bytes
    (tmp_path / "order-cy.d64").write_bytes(bytes(disks.SIZES[0]))
    good, bad = manual.check(db, tmp_path)
    assert {w["name"] for _, w, *_ in good} == {"ANN LEE", "BOB"} and [p.name for p, _ in bad] == ["order-cy.d64"]
    day = World(db).day
    now, read = manual.run(db, tmp_path)
    assert now == day + 1 and not db.execute("SELECT 1 FROM outbox").fetchone()         # nothing is mailed
    done = tmp_path / "done" / f"turn-{now:05d}"
    assert manual.write_reports(db, tmp_path, done, read) == 3
    assert (done / "Order-BOB.D64").exists() and not (tmp_path / "Order-BOB.D64").exists() and (done / "report-cy.d64").exists()
    assert on_disk(bob, (tmp_path / "report-bob.d64").read_bytes())[-1]["lines"][0] == "fields 5 feed 1 wood 1 arms 1 walls 2. Making spears."
    (tmp_path / "order-bob.d64").write_bytes(disk(bob, 1, work))                        # he forgot to seal new ones
    assert manual.check(db, tmp_path)[0][0][3] is None
    manual.run(db, tmp_path)
    assert db.execute("SELECT count(*) n FROM orders WHERE warlord=%s", (bob["id"],)).fetchone()["n"] == 1


@pytest.mark.parametrize("town", ["PRAGUE", ""])
def test_playtesters_start_together(db, town):
    db.execute("INSERT INTO meta VALUES ('playtest', %s)", (town,))
    ps = [Player(db, f"T{i}", "OSAKA" if i else None) for i in range(10)]
    seats = [p.seat["id"] for p in ps]
    gaps = [min(g.days(a, b) for b in seats if b != a) for a in seats]
    print([World(db).name(s) for s in seats], [round(x, 1) for x in gaps], round(max(g.days(a, b) for a in seats for b in seats), 1))
    assert len(set(seats)) == 10 and all(2.99 <= x <= 6 for x in gaps)
    w = World(db)
    assert all(w.paths.mass[s] == w.paths.mass[seats[0]] for s in seats)
    print(ps[1].texts[0])
    for i, p in enumerate(ps[1:], 1):
        near = min(seats[:i], key=lambda s: g.days(s, p.seat["id"]))
        assert f"raised a banner at {w.name(near)}" in p.texts[0]
        assert any(m["cell"] == near for m in p.marks.values())     # so he can send someone today
    a, b = ps[1], min((q for q in ps if q is not ps[1]), key=lambda q: g.days(q.seat["id"], ps[1].seat["id"]))
    db.execute("DELETE FROM meta WHERE k='playtest'")
    assert min(g.days(Player(db, "LATE").seat["id"], s) for s in seats) >= 12


def test_the_wordlist_goes_until_it_is_known(db, tmp_path, monkeypatch):
    from logistica import book, manual, players
    ann = players.add(db, "ANN", None, "PRAGUE")
    n = lambda: players.get(db, str(ann["id"]))
    made = lambda: list(d64.D64(disks.make(db, n(), *disks.due(db, n()))).files())
    assert "WORDS" in made() and "NEW WORDS" not in made() and book.version(db) == 1

    def go(seq, b):
        env = cipher.seal(bytes(ann["key"]), cipher.ORDERS, ann["id"], W.pack_orders(seq, [dict(op=W.SPREAD)], b, disks.game()[0]))
        (tmp_path / "order-ann.d64").write_bytes(order_disk(env))
        manual.run(db, tmp_path)
        w = World(db)
        mail.send_satchels(db, w, w.warlord(ann["id"]))
    go(1, 0)
    assert "NEW WORDS" in made()                                # he wrote without it
    go(2, 1)
    assert made() == ["INBOX"]                                  # he has it, and the engine
    monkeypatch.setattr(R, "EXTRAS", [dict(name="medicine", weight=.2, start=5, dig=.05)])
    assert made() == ["INBOX", "NEW WORDS"] and book.version(db) == 2       # the words have changed, the engine has not
    assert book.version(db) == 2                                # and it stays put
    raw = d64.D64(disks.make(db, n(), *disks.due(db, n()))).read("NEW WORDS")
    b = cipher.signed(bytes(ann["key"]), raw)
    assert raw[0] == 5 and b[0] == W.VERSION and int.from_bytes(b[1:3], "little") == 2 and int.from_bytes(b[3:5], "little") == len(b)
    assert b[5 + 12 * 127 + 12:][0] in b"VICJMAKHD" and b[-1] == 0 and b"MEDICINE" in b
    at, seen = 5 + 128 * 12, 0
    while b[at]:                                                # as the C64 walks through it
        at, seen = at + 7 + b[at + 6], seen + 1
    assert at == len(b) - 1 and seen > len(book.records())
    monkeypatch.undo()
    assert book.version(db) == 3                                # never backwards, even to words it has had before


def test_one_line_adds_a_resource(db, monkeypatch):
    """Nothing but rules.EXTRAS says what medicine is."""
    from logistica import db as D
    monkeypatch.setattr(R, "EXTRAS", [dict(name="medicine", weight=.2, start=5, dig=.5), dict(name="salt", weight=1, start=0)])
    assert any(D.seed_stores(random.Random(1), 1000))
    a, b = two_neighbours(db, monkeypatch)
    have = lambda p: db.execute("SELECT stores FROM place WHERE id=%s", (p.seat["id"],)).fetchone()["stores"]
    db.execute("""UPDATE place SET stores='{"0":500}' WHERE id=%s""", (a.seat["id"],))
    db.execute("""UPDATE place SET stores='{}' WHERE id=%s""", (b.seat["id"],))
    a.order(slip(a, ("GO", b.seat["id"]), "TALK", "RETURN", men=2, carts=1, cargo=30, stores={"0": 100, "1": 5}))
    turn(db, a)
    assert have(a) == {"0": 400} and a.seat["shown"]["medicine"] == 400
    assert any("100 medicine" in t and "0 salt: it is all there was" in t for t in a.texts), a.texts
    turn(db, a, b, days=35)
    assert have(a) == {"0": 500}, a.texts                       # carried there and back
    a.order(offer(a, b.seat["id"], (R.FIRST_EXTRA, 0, 200), (R.FOOD, 0, 100), men=2, cargo=40))
    turn(db, a, b, days=25)
    r = db.execute("SELECT id FROM route").fetchone()
    assert r and any("200 medicine" in t for t in b.texts), b.texts
    b.order(dict(op=W.DEAL, id=r["id"], what=W.ACCEPT))
    turn(db, a, b, days=40)
    assert have(b) == {"0": 200} and have(a) == {"0": 300}, a.texts[-6:] + b.texts[-6:]
    w = World(db)                                               # digging, looting, handing over
    p = dict(men=20, carts=2, horses=0, wagons=0, feed=0, gear={}, stores={"0": 7}, food=0, wood=0, cell=b.seat["id"], owner=a.wid)
    kept = have(a)
    w.absorb(dict(p, lore=0, arms=0, bows=0, shields=0, medium=0, heavy=0, metal=0, goods=None, mounted=False), w.place(a.seat["id"]))
    assert have(a) == {"0": kept["0"] + 7}
    dug, glass = 0, db.execute("SELECT cell FROM ruin").fetchall()
    c = min(glass, key=lambda r: g.days(r["cell"], a.seat["id"]))["cell"]
    db.execute("UPDATE party SET stores='{}'")
    band = w.launch(a.wid, "band", a.seat["id"], c, men=60, carts=20, arms=0, food=6000.0, plan=[[R.GO, c, 0], [R.DIG, 0, 8], [R.RETURN, 0, 0]], belief=a.seat["id"])
    db.execute("UPDATE party SET cell=%s, path=%s, step=0 WHERE id=%s", (c, [c], band["id"]))
    for _ in range(12):
        turn(db, a)
        r = db.execute("SELECT stores FROM party WHERE id=%s", (band["id"],)).fetchone()
        dug = max(dug, (r and r["stores"].get("0", 0)) or 0)
    assert dug > 50, a.texts[-4:]


def test_two_makes_on_one_slip(db):
    p = Player(db, "MIX", "PRAGUE")
    b = bytes([W.VERSION, 9, 0, 1, 0, 0, 0, 1, 1]) + W.u16(p.seat["h"]) + bytes([5, 1, 20, 0, 21, 3, 0, 31, 90, 0, 22, 2, 0, 7, 9, 0, 0, 1, 2, 1, 0, 3, 0])
    (o,), = W.unpack_orders(b)[2:]
    assert o["men"] == 20 and o["iron"] == {"1": [3, 90], "2": [2, 0], "0": [0, 9]}
    gear, _ = World(db).issue(dict(gear={"1": [5, 500], "2": [1, 10]}, id=p.seat["id"], name="X"), o, 20, 0)
    assert gear == {"1": [3, 99], "2": [1, 0]}


def test_an_old_game_is_sent_the_new_one(db, tmp_path):
    from logistica import manual, players
    build, name, program = disks.game()
    p = Player(db, "OLD", "PRAGUE")
    w = lambda: World(db).warlord(p.wid)
    files = lambda: list(d64.D64(disks.make(db, w(), *disks.due(db, w()))).files())
    p.order(dict(op=W.SPREAD)); turn(db, p)
    assert w()["client"] == build and files() == ["INBOX"]      # he has it
    send = lambda b: p.mail("", order_disk(cipher.seal(p.key, cipher.ORDERS, p.wid, b)))
    send(W.pack_orders(2, [dict(op=W.SPREAD)], p.book, build - 1))
    assert w()["client"] == build - 1 and files() == ["INBOX", "UPDATE 1", "UPDATE 2", "UPDATE 3"]
    db.execute("UPDATE warlord SET client=%s", (build + 1,))
    assert files() == ["INBOX"]                                 # never backwards
    db.execute("UPDATE warlord SET client=%s", (build - 1,))
    # what the C64 does with them
    d = d64.D64(disks.make(db, w(), *disks.due(db, w())))
    got = b""
    for n in (1, 2, 3):
        raw = d.read(f"UPDATE {n}")
        b = cipher.signed(p.key, raw)
        assert len(raw) <= R.UPDATE_ROOM and int.from_bytes(b[:2], "little") == build and tuple(b[2:4]) == (n, 3)
        assert b[5:5 + b[4]].decode() == name
        got += b[5 + b[4]:]
        with pytest.raises(cipher.Garbled):
            cipher.signed(p.key, raw[:900] + bytes([raw[900] ^ 1]) + raw[901:])
        with pytest.raises(cipher.Garbled):
            cipher.signed(bytes(16), raw)
    assert got == program
    # orders in another format are refused, and we know what he plays with
    alien = bytes([W.VERSION + 1]) + W.u16(1) + b"\xff" * 40
    assert "not from this game" in send(alien) and w()["client"] == 1 and "UPDATE 1" in files()
    (tmp_path / "order-old.d64").write_bytes(order_disk(cipher.seal(p.key, cipher.ORDERS, p.wid, alien)))
    assert "not from this game" in str(manual.check(db, tmp_path)[1][0][1])


def test_nothing_from_another_version(db):
    from logistica import settings as S
    assert S.world(db) is True
    db.execute("UPDATE meta SET v='0' WHERE k='made_for'")
    assert S.world(db) is False
    db.execute("DROP TABLE meta")
    assert S.world(db) is None
    db.rollback()
    # and orders come on a disk or in a file, never in the letter
    p = Player(db, "PASTE", "PRAGUE")
    p.order(dict(op=W.SPREAD))
    assert "neither" in p.mail(p.last)
    assert "reports, not orders" in p.mail("", order_disk(cipher.seal(p.key, cipher.REPORT, p.wid, b"x" * 20)))


def test_raiders_take_simple_goods_too(db, monkeypatch):
    monkeypatch.setattr(R, "EXTRAS", [dict(name="medicine", weight=.2, start=5)])
    a, b = two_neighbours(db, monkeypatch)
    db.execute("""UPDATE place SET stores='{"0":100}', pop=60, arms=0, walls=0, guard=0, gear='{}' WHERE id=%s""", (b.seat["id"],))
    db.execute("""UPDATE place SET stores='{}', arms=500 WHERE id=%s""", (a.seat["id"],))
    a.order(slip(a, ("GO", b.seat["id"]), "RAID", "RETURN", men=300, arms=300, carts=30, cargo=1200))
    turn(db, a, b, days=55)
    have = lambda p: db.execute("SELECT stores FROM place WHERE id=%s", (p.seat["id"],)).fetchone()["stores"]
    assert have(b) == {"0": 50} and have(a) == {"0": 50}, a.texts
    assert any("50 medicine" in t for t in a.texts), a.texts


def test_a_real_c64_gets_plain_files(db, tmp_path):
    from logistica import manual, players
    w = players.add(db, "STEEL", "steel@example.org", "PRAGUE", files=True)
    assert not db.execute("SELECT 1 FROM outbox").fetchone()    # his floppy is made by hand
    image = d64.D64(disks.make(db, w, *disks.due(db, w)))
    assert image.read("POST FINEM") and image.read("INBOX")
    me = lambda: players.get(db, "STEEL")

    def post_of_the_day():
        game = World(db)
        game.turn()
        mail.send_satchels(db, game, me())
        rows = db.execute("DELETE FROM outbox WHERE to_addr='steel@example.org' RETURNING *").fetchall()
        (m,) = mail.letters(db, rows)
        return {a.get_filename(): a.get_payload(decode=True) for a in m.iter_attachments()}
    got = post_of_the_day()
    assert list(got) == ["INBOX", "NEW WORDS", "UPDATE 1", "UPDATE 2", "UPDATE 3"] and set(got["INBOX"]) <= {13, *range(0x20, 0x5B)}
    kinds = [e[0] for e in cipher.dearmour(disks.from_petscii(got["INBOX"]))]
    assert set(kinds) == {cipher.REPORT}

    def send(seq, how):
        env = cipher.seal(bytes(w["key"]), cipher.ORDERS, w["id"], W.pack_orders(seq, [dict(op=W.SPREAD)], 1, disks.game()[0]))
        m = EmailMessage()
        m["From"], m["Message-ID"] = "steel@example.org", f"<{seq}@x>"
        m.set_content("my turn")
        raw = cipher.armour(env, "\r").encode()
        m.add_attachment(order_disk(env) if how == "disk" else raw, maintype="application", subtype="x-c64", filename="A.D64" if how == "disk" else "OUTBOX")
        return mail.receive(db, m.as_bytes())
    assert "orders 1: 1" in send(1, "disk") and list(post_of_the_day()) == ["report-steel.d64"]     # we answer as he writes
    assert "orders 2: 1" in send(2, "file") and list(post_of_the_day()) == ["INBOX"]
    # by hand: a folder for him, and a bare OUTBOX back
    manual.write_reports(db, tmp_path)
    assert [f.name for f in (tmp_path / "report-steel").iterdir()] == ["INBOX"]
    env = cipher.seal(bytes(w["key"]), cipher.ORDERS, w["id"], W.pack_orders(3, [dict(op=W.SPREAD)], 1, 1))
    (tmp_path / "order-steel.seq").write_bytes(cipher.armour(env, "\r").encode())
    manual.run(db, tmp_path)
    assert me()["last_seq"] == 3 and me()["files"]
    manual.write_reports(db, tmp_path)
    assert len(list((tmp_path / "report-steel").iterdir())) == 4 and not list(tmp_path.glob("report-*.d64"))


def stock(db, p):
    return db.execute("SELECT * FROM place WHERE id=%s", (p.seat["id"],)).fetchone()


def test_wood_comes_from_forest(db):
    """And from nowhere else: not from hills, not from the best farmland on Earth."""
    towns = db.execute("SELECT p.*, c.terrain FROM place p JOIN cell c USING (id) WHERE kind='town'").fetchall()
    w = World(db)
    for t in towns[::20]:
        near = any(w.terrain(k) in R.WOODED for k, _ in g.neighbours(t["id"]))
        assert t["timber"] == (2 if t["terrain"] in R.WOODED else 1 if near else 0) and (t["timber"] or not t["work_wood"])
    by = {n: db.execute("SELECT timber, id FROM place WHERE name=%s", (n,)).fetchone() for n in ("PRAGUE", "ASWAN")}
    assert by["PRAGUE"]["timber"] and not by["ASWAN"]["timber"]
    db.execute("UPDATE place SET wood=0, work_farm=0, work_feed=0, work_wood=10, work_build=0 WHERE id = ANY(%s)", ([v["id"] for v in by.values()],))
    was = {r["id"]: r["pop"] for r in db.execute("SELECT id, pop FROM place").fetchall()}
    w.turn()
    got = {n: db.execute("SELECT wood FROM place WHERE id=%s", (v["id"],)).fetchone()["wood"] for n, v in by.items()}
    assert got["ASWAN"] == 0 and got["PRAGUE"] == pytest.approx(was[by["PRAGUE"]["id"]] * .6 * by["PRAGUE"]["timber"])


def test_carts_are_built_kept_and_one_to_a_person(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "CARTER", "PRAGUE")
    db.execute("UPDATE place SET wood=100, carts=2, food=20000, work_farm=10, work_feed=0, work_wood=0, work_build=0 WHERE id=%s", (p.seat["id"],))
    p.order(slip(p, ("HEAD", "EAST", 2), "RETURN", men=4, carts=9, cargo=100))
    turn(db, p)
    s = stock(db, p)
    assert (s["carts"], s["wood"]) == (0, 60), p.texts               # two from the yard, two built at 20 each
    assert any("Only 4 carts: a cart needs somebody to push it" in t for t in p.texts)
    turn(db, p, days=20)
    s = stock(db, p)
    assert (s["carts"], s["wood"]) == (4, 60)
    p.order(slip(p, ("HEAD", "EAST", 2), "RETURN", men=20, carts=20))
    turn(db, p)
    assert any("Only 7 carts: we have not the wood to build more" in t for t in p.texts), p.texts[-2:]
    db.execute("UPDATE place SET wood=90 WHERE id=%s", (p.seat["id"],))
    p.order(slip(p, ("HEAD", "EAST", 2), "RETURN", men=20, flags=W.F_BOAT))
    turn(db, p)
    assert any("Rafts for 20 take 100 wood" in t for t in p.texts), p.texts[-2:]


def test_cutting_and_carrying_wood(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "AXE", "PRAGUE")
    w = World(db)
    db.execute("UPDATE place SET wood=200, carts=10, food=20000, work_farm=10, work_feed=0, work_wood=0, work_build=0 WHERE id=%s", (p.seat["id"],))
    way = next(g.bearing(p.seat["id"], c) for c, _ in g.neighbours(p.seat["id"]) if w.terrain(c) in R.WOODED)
    p.order(slip(p, ("HEAD", g.COMPASS[way], 2), ("CUT", 6), "RETURN", men=10, carts=10, cargo=60),
            slip(p, ("HEAD", g.COMPASS[way], 1), ("DIG", 6), "RETURN", men=3))
    turn(db, p, days=18)
    assert stock(db, p)["wood"] == 200 + 6 * 10 * R.CUT_IN, p.texts
    assert any("We cut for 6 days" in t for t in p.texts) and any("nothing here to dig for" in t for t in p.texts), p.texts
    assert any("Forest" in t for t in p.texts)
    had = stock(db, p)["wood"]
    p.order(slip(p, ("HEAD", g.COMPASS[way], 1), "RETURN", men=5, carts=5, wood=500))
    turn(db, p)
    out = had - stock(db, p)["wood"]
    assert 150 <= out <= 5 * 40 + 5 * 3 and any(f"They took only {int(out)} wood" in t for t in p.texts), (out, p.texts[-1])


def summer(monkeypatch, on):
    monkeypatch.setattr(R, "GRASS_SEASON", 0 if on else 9)


def test_wagons_carry_more_at_a_walk(db, monkeypatch):
    safe_roads(monkeypatch)
    summer(monkeypatch, True)
    p = Player(db, "TEAM", "PRAGUE")
    db.execute("UPDATE place SET knows=63, wood=130, wagons=1, carts=0, horses=8.4, feed=900, food=20000, work_farm=10, work_feed=0, work_wood=0, work_build=0 WHERE id=%s", (p.seat["id"],))
    p.order(slip(p, ("HEAD", "EAST", 3), "RETURN", men=6, wagons=9, cargo=600, feed=100))
    turn(db, p)
    b = db.execute("SELECT * FROM party WHERE owner=%s", (p.wid,)).fetchone()
    s = stock(db, p)
    assert (b["wagons"], b["horses"], s["wagons"], s["wood"]) == (3, 6, 0, 10), p.texts      # one kept, two built; two horses each
    assert "we have not the wood to build more" in p.texts[-1] and "6 horses go with them" in p.texts[-1], p.texts[-1]
    w = World(db)
    b = w.party(b["id"])
    assert w.speed(b) == R.SPEED_WAGON == 10 > R.SPEED_CART and w.room(dict(wagons=b['wagons']), 'food') == 720
    assert b["food"] > 550 and b["feed"] >= 100
    turn(db, p, days=20)
    s = stock(db, p)
    assert s["wagons"] == 3 and 8.3 < s["horses"] < 8.6, dict(s)


def test_horses_eat_grass_or_feed_or_die(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "HAY", "PRAGUE")
    w = World(db)
    steppe = db.execute("SELECT id FROM cell WHERE terrain=%s AND lat BETWEEN 40 AND 50 LIMIT 1", (R.STEPPE,)).fetchone()["id"]
    forest = db.execute("SELECT id FROM cell WHERE terrain=%s AND lat BETWEEN 40 AND 50 LIMIT 1", (R.FOREST,)).fetchone()["id"]
    band = lambda cell, **k: dict(dict(men=4, bows=0, arms=0, shields=0, medium=0, heavy=0, metal=0, lore=0, carts=0, wagons=2, horses=4, feed=40.0, food=100.0, wood=0.0, thin=0, mounted=False, cell=cell, gear={},
                                       stores={}, goods=None, pack=2, ship=None, owner=p.wid, id=0, num=9, kind="band", route=None), **k)
    monkeypatch.setattr(w, "tell", lambda *a, **k: said.append(a[1]))
    said = []
    w.day = 180                                                 # high summer
    b = band(steppe); w.graze(b)
    assert b["feed"] == 40
    b = band(forest); w.graze(b)
    assert b["feed"] == 40 - 4 * R.HORSE_EATS
    w.day = 360 + 350                                           # the dead of winter
    b = band(steppe); w.graze(b)
    assert b["feed"] == 30                                      # winter grass is half a dinner
    for _ in range(30):
        w.graze(b)
    assert b["feed"] == 0 and b["horses"] == 4 and w.speed(b) == R.SPEED_WAGON / 2 and not said    # slow, but alive
    b = band(forest)
    for _ in range(2 + R.HORSE_LASTS):
        w.graze(b)
    assert b["thin"] == 3 and b["horses"] == 4 and w.speed(b) == R.SPEED_WAGON / 2
    w.graze(b)
    assert b["horses"] == 3 and b["wagons"] == 1 and "No grass and no feed" in said[0]       # half a team pulls nothing
    r = band(forest, wagons=0, mounted=True, feed=0.0, thin=9); w.graze(r)
    assert not r["mounted"] and w.speed(r) <= R.SPEED_FOOT


def test_farms_and_their_crews(db):
    """Rations and feed both; nothing from an empty farm; the last man of a crew is worth more than the first."""
    from logistica import db as D, engine as E
    p = Player(db, "FARMER", "PRAGUE")
    here = db.execute("SELECT terrain FROM cell WHERE id=%s", (p.seat["id"],)).fetchone()["terrain"]
    most = R.FARMS[R.TERRAIN[here][0]] * R.FARM_WORKERS

    def day(hands, farm=10, feed=0):
        db.execute("UPDATE place SET pop=%s, food=1e6, feed=0, horses=0, guard=0, work_farm=%s, work_feed=%s, work_wood=0, work_craft=0, work_build=%s WHERE id=%s",
                   (hands / .6, farm, feed, 10 - farm - feed, p.seat["id"]))
        db.execute(E.ECONOMY, dict(D.economy_numbers(170), kept=0))
        return db.execute("SELECT feed FROM place WHERE id=%s", (p.seat["id"],)).fetchone()["feed"]
    grown = lambda n: day(n, 0, 10)
    full = grown(R.FARM_WORKERS)
    assert grown(0) == 0 and grown(.9) == 0
    assert grown(1) == pytest.approx(full / R.FARM_WORKERS * R.FARM_FIRST)
    each = [grown(n) / n for n in range(1, R.FARM_WORKERS + 1)]
    assert each == sorted(each) and each[0] < each[-1]          # every extra worker helps the rest
    assert grown(R.FARM_WORKERS * 3) == pytest.approx(3 * full)
    assert grown(most) == pytest.approx(grown(most * 2))        # and then there is no more land
    assert day(100, 5, 5) == pytest.approx(grown(100) / 2)      # shared between bread and feed
    db.execute("UPDATE place SET owner=NULL WHERE id=%s", (p.seat["id"],))
    assert day(100, 5, 5) == 0                                  # only a warlord's farms grow feed


def test_horses_and_feed_can_be_traded_and_stolen(db, monkeypatch):
    summer(monkeypatch, True)
    a, b = two_neighbours(db, monkeypatch)
    db.execute("UPDATE place SET horses=20, feed=0 WHERE id=%s", (a.seat["id"],))
    db.execute("UPDATE place SET horses=0, feed=3000, work_feed=0, work_farm=8 WHERE id=%s", (b.seat["id"],))
    a.order(offer(a, b.seat["id"], (R.HERD, 0, 5), (R.FEED, 0, 400), men=2, cargo=40))
    turn(db, a, b, days=25)
    r = db.execute("SELECT id FROM route").fetchone()
    assert r and any("5 horses" in t and "400 animal feed" in t for t in b.texts), b.texts
    b.order(dict(op=W.DEAL, id=r["id"], what=W.ACCEPT))
    turn(db, a, b, days=60)
    assert 4.9 < stock(db, b)["horses"] < 6 and stock(db, a)["feed"] > 250, (a.texts[-4:], b.texts[-4:])


def test_each_game_has_its_own_settings(db):
    from logistica import book, config as C, settings as S
    rs = C.rows(db)
    assert [r["k"] for r in rs] == [r["k"] for r in S.catalogue()] and not C.changed(rs)
    assert C.apply(rs, [("wagon_wood", "300")]) == {"WAGON_WOOD": 300}
    for bad in (("WAGON_WOOD", "many"), ("WAGON_WOOD", 1.5), ("WAGON_WOOD", -1), ("WAGON_WOOD", "nan"), ("WAGONS", 1), ("BREAK_AT", 5)):
        with pytest.raises(C.Bad):
            C.apply(rs, [("HORSE_EATS", 9), bad])
    assert C.changed(rs) == {"WAGON_WOOD": 300}                 # all of them or none
    mine = D.connect(DSN)                                       # the config program commits
    try:
        C.save(mine, [("WAGON_WOOD", 300), ("FARMS.FARMLAND", 7), ("START.food", 1234), ("WAGON_HOLDS.food", 301)])
        R.WAGON_WOOD = 1
        S.load(mine)                                            # as the next command will
        assert (R.WAGON_WOOD, R.FARMS["FARMLAND"], R.START["food"]) == (300, 7, 1234) and isinstance(R.WAGON_WOOD, int)
        assert stock(db, Player(db, "CFG", "PRAGUE"))["food"] == 1234
        assert "holds 301" in book.help_pages()[1]              # the C64's help tells him so
        with pytest.raises(C.Bad):
            C.save(mine, [("WAGON_WOOD", 9)], dict(WAGON_WOOD=60))         # he was looking at an old page
        mine.rollback()
        names = list(C.sections(C.rows(mine)))
        at = lambda k: next((str(names.index(s) + 1), str([r["k"] for r in part].index(k) + 1))
                            for s, part in C.sections(C.rows(mine)).items() if k in [r["k"] for r in part])
        said, keys = [], iter([*at("WAGON_WOOD"), "77", "", "S"])
        C.menu(mine, lambda q: next(keys), said.append)
        assert C.changed(C.rows(mine))["WAGON_WOOD"] == 77 and "Saved" in said[-1]
        keys = iter([*at("WAGON_WOOD"), "5", "", "Q", "Y"])
        C.menu(mine, lambda q: next(keys), said.append)
        assert C.changed(C.rows(mine))["WAGON_WOOD"] == 77      # thrown away
    finally:
        mine.rollback()
        mine.execute("UPDATE setting SET v=standard")
        mine.commit()
        mine.close()
        S.lay()


def test_the_config_programs_know_nothing(db):
    """Not one setting is written into them: they show whatever the table holds."""
    import http.client, json, threading
    from logistica import config as C, settings as S
    here = Path(C.__file__).parent
    tree = C.tree(db)
    assert {t["k"]: t["column"] for t in tree if t["k"] in ("glass", "metal", "heavy", "wagon")} == dict(glass=0, metal=1, heavy=3, wagon=3)
    assert not [t["name"] for t in tree if f'"{t["k"]}"' in (here / "config.html").read_text() or f'"{t["name"]}"' in (here / "config.py").read_text()]
    for f in ("config.py", "config.html"):
        text = (here / f).read_text()
        assert not [r["k"] for r in S.catalogue() if r["k"] in text or r["section"] in text or r["about"] in text]
    mine = D.connect(DSN)
    try:
        mine.execute("INSERT INTO setting VALUES ('MADE_UP',999,'Nonsense','moons in the sky',true,0,9,1,1,false,null)")
        mine.commit()
        assert C.find(C.rows(mine), "made_up")["about"] == "moons in the sky"
        mine.execute("INSERT INTO tech VALUES ('moon',998,'Moon','far off'), ('cheese',999,'Cheese','')")
        mine.execute("INSERT INTO tech_link VALUES (998,'cheese','moon','MADE_UP','wedges')")
        mine.commit()
        cheese = C.tree(mine)[-1]
        assert (cheese["name"], cheese["column"], cheese["links"][0]["needs"]) == ("Cheese", 1, "moon")
        number = next(ln.split()[0] for ln in C.draw(C.tree(mine), C.rows(mine))[0] if "wedges" in ln)
        keys, said = iter(["T", number, "2", "", "Q", "Y"]), []
        C.menu(mine, lambda q: next(keys), said.append)         # the text menu draws it too
        drawn = [x for x in said if "wedges" in x]
        assert "1 wedges   <- Moon" in drawn[0] and "2 wedges   <- Moon" in drawn[1]
        s, address = C.server(mine)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        token = address.split("t=")[1]

        def call(method, path, body=None, token=token, host=None):
            c = http.client.HTTPConnection("127.0.0.1", s.server_port)
            c.request(method, path, body and json.dumps(body), {"X-Token": token, "Host": host or f"127.0.0.1:{s.server_port}"})
            r = c.getresponse()
            return r.status, r.read()
        code, got = call("GET", "/settings")
        assert code == 200 and json.loads(got)["settings"][-1]["section"] == "Nonsense"
        assert call("GET", "/")[0] == 403 and call("GET", "/?t=" + token)[0] == 200
        assert call("GET", "/settings", token="x")[0] == 403 and call("GET", "/settings", host="evil.example")[0] == 403
        assert call("POST", "/settings", dict(set=dict(MADE_UP=3), seen={}), token="x")[0] == 403
        code, got = call("POST", "/settings", dict(set=dict(MADE_UP=3), seen=dict(MADE_UP=1)))
        assert code == 200 and json.loads(got)["settings"][-1]["v"] == 3
        for bad in (dict(set=dict(MADE_UP=10), seen={}), dict(set=dict(MADE_UP=2), seen=dict(MADE_UP=1)), dict(set=dict(NOPE=1), seen={})):
            assert call("POST", "/settings", bad)[0] == 409
        assert call("POST", "/settings", [1])[0] == 400
        assert C.find(C.rows(mine), "MADE_UP")["v"] == 3
        s.shutdown(), s.server_close()
    finally:
        mine.rollback()
        mine.execute("DELETE FROM tech_link WHERE ord>900")
        mine.execute("DELETE FROM tech WHERE ord>900")
        mine.execute("DELETE FROM setting WHERE k='MADE_UP'")
        mine.commit()
        mine.close()


def test_a_driver_and_three_riders(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "CONVOY", "PRAGUE")
    db.execute("UPDATE place SET wood=500, wagons=9, carts=9, horses=30, feed=9000, food=20000 WHERE id=%s", (p.seat["id"],))

    def pace(**kw):
        p.order(slip(p, ("HEAD", "EAST", 4), "RETURN", **kw))
        turn(db, p)
        w = World(db)
        return w.party(db.execute("SELECT max(id) m FROM party WHERE owner=%s", (p.wid,)).fetchone()["m"]), w
    for want, horses, kw in ((R.SPEED_CONVOY, 5, dict(men=4, wagons=1, flags=W.F_HORSE)), (R.SPEED_CONVOY, 4, dict(men=2, wagons=2)),
                             (R.SPEED_WAGON, 2, dict(men=4, wagons=1)), (R.SPEED_HORSE, 4, dict(men=4, flags=W.F_HORSE)),
                             (R.SPEED_CART, 2, dict(men=4, wagons=1, carts=1, flags=W.F_HORSE))):
        b, w = pace(**kw)
        assert (w.speed(b), b["horses"]) == (want, horses), (kw, p.texts[-1])
    assert (R.SPEED_CONVOY, R.SPEED_WAGON, R.SPEED_HORSE, R.SPEED_CART) == (15, 10, 20, 7)
    b, w = pace(men=4, wagons=1, flags=W.F_HORSE)
    b["horses"] = 4
    w.unhitch(b)
    assert b["wagons"] == 1 and w.speed(b) == R.SPEED_WAGON     # one horse short: somebody walks


def test_a_few_horses_outlive_any_blunder(db):
    from logistica import db as D, engine as E
    p = Player(db, "FOOL", "PRAGUE")

    def winter(herd, pasture, feed=0, days=120):
        db.execute("UPDATE place SET horses=%s, feed=%s, pasture=%s, food=1e6, work_farm=9, work_feed=0, work_wood=0, work_craft=0, work_build=1 WHERE id=%s",
                   (herd, feed, pasture, p.seat["id"]))
        db.execute("DELETE FROM place WHERE id<>%s", (p.seat["id"],))
        for _ in range(days):
            db.execute(E.ECONOMY, D.economy_numbers(350))       # midwinter, for months
        return stock(db, p)
    assert winter(40, True)["horses"] == pytest.approx(R.HORSE_HARDY, rel=.06)
    assert winter(3, True)["horses"] >= 3                       # fewer than that, and none are lost
    assert winter(40, False)["horses"] < 1                      # with no grass at all, nothing saves them
    kept = winter(14, True, 9999, 10)                           # with feed in store, they all eat half of their need from it
    assert kept["horses"] >= 14
    left = 9999.0
    for _ in range(10):
        left = left * .995 - 14 * R.HORSE_EATS * (1 - R.WINTER_GRASS)
    assert kept["feed"] == pytest.approx(left, rel=.01)


def test_a_town_makes_what_it_is_told(db):
    from logistica import db as D, engine as E
    p = Player(db, "SMITH", "PRAGUE")
    db.execute("UPDATE place SET knows=63 WHERE id=%s", (p.seat["id"],))
    p.order(dict(op=W.MAKE, origin=p.seat["h"], what=R.MAKING.index("heavy")), dict(op=W.WORK, origin=p.seat["h"], work=[4, 0, 0, 6, 0, 0]))
    turn(db, p)
    s = stock(db, p)
    assert R.MAKING[s["making"]] == "heavy" and any("will make heavy armour. But we have no metal for it" in t for t in p.texts), p.texts
    assert "Making heavy armour." in p.lines[0]
    db.execute("DELETE FROM place WHERE id<>%s", (p.seat["id"],))

    def make(what, wood, metal, days=1):
        db.execute("UPDATE place SET pop=500, food=1e6, making=%s, wood=%s, metal=%s, arms=0, bows=0, shields=0, medium=0, heavy=0, timber=0 WHERE id=%s",
                   (R.MAKING.index(what), wood, metal, p.seat["id"]))
        for _ in range(days):
            db.execute(E.ECONOMY, D.economy_numbers(150))
        s = stock(db, p)
        assert all(s[k] == 0 for k in R.MAKING if k != what)
        return s[what], s["wood"], s["metal"]
    assert make("heavy", 1000, 0) == (0, 1000, 0)               # no metal, no armour
    n, wood, metal = make("heavy", 1000, 1000)
    assert n == pytest.approx(500 * .6 * .6 / R.LABOUR["heavy"]) and wood == 1000 and metal == pytest.approx(1000 - n * R.METAL_IN["heavy"])
    n, wood, metal = make("shields", 1000, 1000)
    assert wood == pytest.approx(1000 - 3 * n) and metal == 1000 and n > 0      # shields are wood
    assert make("medium", 0, 5, 20)[0] == pytest.approx(.5, abs=.01)            # half a suit's worth of metal
    assert make("bows", 4, 0, 5)[0] == pytest.approx(2, abs=.01)


def test_metal_comes_from_the_glass(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "RUST", "PRAGUE")
    w = World(db)
    c = min(db.execute("SELECT cell FROM ruin").fetchall(), key=lambda r: g.days(r["cell"], p.seat["id"]))["cell"]
    band = w.launch(p.wid, "band", p.seat["id"], c, men=30, carts=20, food=2000.0, plan=[[R.GO, c, 0], [R.DIG, 0, 6], [R.RETURN, 0, 0]], belief=p.seat["id"])
    db.execute("UPDATE party SET cell=%s, path=%s, step=0 WHERE id=%s", (c, [c], band["id"]))
    turn(db, p, days=8)
    m = db.execute("SELECT * FROM party WHERE id=%s", (band["id"],)).fetchone()
    assert 150 < m["metal"] < 6 * 30 * R.METAL_FIND * 1.5 and m["men"] < 30, dict(m)
    m = w.party(m["id"])
    w.absorb(m, w.place(p.seat["id"]))
    assert stock(db, p)["metal"] == pytest.approx(m["metal"])
    assert not db.execute("SELECT 1 FROM place WHERE metal>0 AND id<>%s", (p.seat["id"],)).fetchone()


def test_rounds_under_the_glass_run_out(db, monkeypatch):
    from logistica import db as D
    safe_roads(monkeypatch)
    # when the world is made
    monkeypatch.setattr(R, "CITY_LAND", dict(R.CITY_LAND, AMERICAN=2, EUROPEAN=.5, ASIAN=0))
    monkeypatch.setattr(R, "CITY_CHANCE", .5)
    lay = lambda make: [D.seed_rounds(random.Random(i), make) for i in range(2000)]
    assert all(lay(1)) and not any(lay(5)) and 400 < sum(map(bool, lay(3))) < 600
    n = [d["3"] for d in lay(3) if d]
    assert .5 * R.CITY_LEAST <= min(n) < 125 and 1425 < max(n) <= .5 * R.CITY_MOST
    n = [d["1"] for d in lay(1)]
    assert 2 * R.CITY_LEAST <= min(n) < 300 and 5900 < max(n) <= 2 * R.CITY_MOST
    has = [r["rounds"] for r in db.execute("SELECT rounds FROM ruin").fetchall()]
    assert any(has) and not all(has)
    # digging them up
    p, q = Player(db, "MOLE", "PRAGUE"), Player(db, "CROW", "PRAGUE")
    w = World(db)
    c = min(db.execute("SELECT cell FROM ruin").fetchall(), key=lambda r: g.days(r["cell"], p.seat["id"]))["cell"]
    left = lambda: db.execute("SELECT rounds FROM ruin WHERE cell=%s", (c,)).fetchone()["rounds"]
    ruin = lambda: db.execute("SELECT * FROM ruin WHERE cell=%s", (c,)).fetchone()
    def party(who, men=30, gear={}, **kw):
        b = w.launch(who.wid, "band", who.seat["id"], c, men=men, food=men * 60.0, plan=[[R.ARM, 0, 0], [R.RETURN, 0, 0]], belief=who.seat["id"], gear=gear, **kw)
        db.execute("UPDATE party SET cell=%s, path=%s, step=0 WHERE id=%s", (c, [c], b["id"]))
        return w.party(b["id"])
    db.execute("""UPDATE ruin SET rounds='{"3": 1010}', per100=0 WHERE cell=%s""", (c,))
    d = party(p)
    got = []
    for _ in range(400):
        had = sum(v[1] for v in d["gear"].values())
        w.dig_rounds(d, ruin())
        got.append(sum(v[1] for v in d["gear"].values()) - had)
        assert sum(left().values()) + sum(v[1] for v in d["gear"].values()) == 1010      # none made, none lost
    assert sum(got[:30]) > sum(got[30:60]) and 0 in got[:60] and got.index(0) < 390
    d["gear"], more = {}, 0
    monkeypatch.setattr(R, "ROUNDS_DIG", 1)
    w.dig_rounds(d, ruin())
    assert left() == {}                                         # the city is empty
    d["gear"] = {}
    for _ in range(20):
        w.scavenging(d)
    assert d["gear"] == {} and left() == {}                     # and stays empty
    # somebody else leaves some
    e = party(q, gear={"1": [5, 300]})
    w.do_arm(e, 0)
    assert left() == {"1": 300} and e["gear"] == {"1": [5, 0]}
    w.gone(party(q, gear={"3": [2, 80]}, goods=dict(kind=R.ROUNDS, make=1, n=50)), "died on the glass")
    assert left() == {"1": 350, "3": 80}
    f = party(q, men=2, gear={"3": [0, 10000]})
    w.trim(f)                                                   # more than two men can carry
    assert f["gear"]["3"][1] < 10000 and left()["3"] == 80 + 10000 - f["gear"]["3"][1]
    w.dig_rounds(d, ruin())
    assert d["gear"]["1"][1] == 350 and left() == {}            # and he finds them
    # away from the glass, lost is lost
    assert not w.bury(p.seat["id"], {"3": 50})


def test_what_a_man_wears_and_what_it_weighs(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "KNIGHT", "PRAGUE")
    db.execute("UPDATE place SET arms=9, bows=20, shields=9, medium=4, heavy=6, metal=50, carts=9, food=20000 WHERE id=%s", (p.seat["id"],))
    p.order(slip(p, ("HEAD", "EAST", 4), "RETURN", men=12, arms=12, bows=5, shields=12, medium=3, heavy=6, metal=20))
    turn(db, p)
    b = World(db).party(db.execute("SELECT max(id) m FROM party").fetchone()["m"])
    assert [b[k] for k in ("bows", "arms", "heavy", "medium", "shields", "metal")] == [5, 7, 6, 3, 3, 20], p.texts[-1]
    assert "there is no room for the rest" in p.texts[-1] and "6 heavy armour" in p.texts[-1]
    w = World(db)
    man = lambda carts=0, **k: w.speed(dict(dict(men=1, carts=carts, mounted=False, food=2, wood=0, gear={}), **k))
    assert man() == 10 > man(shields=1) > man(medium=1) > man(heavy=1)
    assert man(1, heavy=1) == man(1) == R.SPEED_CART             # on a cart it costs nothing
    s = stock(db, p)
    assert (s["arms"], s["bows"], s["shields"], s["medium"], s["heavy"], s["metal"]) == (2, 15, 6, 1, 0, 30)


def test_arms_decide_fights(db):
    w = World(db)
    side = lambda men=100, **k: dict(dict(men=men, arms=0, bows=0, shields=0, medium=0, heavy=0, mounted=False, gear={}, guard=0, walls=0), **k)
    guns = lambda n: {"1": [n, n * 100]}
    fight = lambda a, b, *t: w.battle(a, b, *t)
    bare, spears, bows = (fight(side(**k), side())[0] for k in ({}, dict(arms=100), dict(bows=100)))
    assert bare < spears < bows < fight(side(gear=guns(100)), side())[0]
    assert fight(side(arms=100), side(mounted=True))[0] > spears                # against riders
    assert fight(side(arms=100, mounted=True), side())[0] > spears
    assert fight(side(arms=100, mounted=True), side(walls=1), 100)[0] == spears         # a horse is no use at a wall
    assert fight(side(), side(bows=100, walls=1), 100)[1] / 1.2 == pytest.approx(100 * R.BOW_WALL)
    kept = [fight(side(arms=100, **{k: 100}), side(arms=100))[2] for k in ("shields", "medium", "heavy")]
    assert kept == [R.ARMOUR["shields"], R.ARMOUR["medium"], R.ARMOUR["heavy"]]
    assert fight(side(heavy=100), side(gear=guns(100)))[2] == pytest.approx(R.ARMOUR["heavy"] * (1 - R.ARMOUR_GUNS))      # little use against guns
    assert fight(side(shields=100, heavy=50), side())[2] == pytest.approx((R.ARMOUR["heavy"] + R.ARMOUR["shields"]) / 2)


def test_a_cart_holds_anything_as_much_as_it_is_told(db, monkeypatch):
    safe_roads(monkeypatch)
    w = World(db)
    load = lambda **k: dict(dict(men=1, carts=0, wagons=0, horses=0, food=0, wood=0, metal=0, feed=0, arms=0, bows=0, shields=0, medium=0, heavy=0,
                                 gear={}, stores={}, goods=None, mounted=False, pack=2, ship=None, cell=db.execute("SELECT id FROM place LIMIT 1").fetchone()["id"]), **k)
    for c, table in (("carts", R.CART_HOLDS), ("wagons", R.WAGON_HOLDS)):
        for what, full in table.items():
            free, _ = w.stow(load(**{c: 1}))
            assert w.room(free, what) == pytest.approx(full)        # any resource at all
    assert set(R.CART_HOLDS) == {"food", "feed", "guns", "rounds", "wood", "metal", *R.MAKING}
    free, left = w.stow(load(carts=1, metal=20))
    assert w.room(free, "wood") == 20 and not left["metal"]         # half full of metal, half free
    monkeypatch.setitem(R.CART_HOLDS, "metal", 100)
    free, _ = w.stow(load(carts=1, metal=50))
    assert w.room(free, "food") == 20 and w.haul_room(load(carts=2), "metal") == 203       # and a little on his back
    monkeypatch.setitem(R.CART_HOLDS, "metal", 0)
    assert w.haul_room(load(carts=2), "metal") == 3                 # cannot go on a cart at all
    monkeypatch.undo()
    p = load(carts=1, metal=30, wood=30, shields=1)
    w.trim(p)
    assert (p["metal"], p["shields"]) == (30, 1) and p["wood"] == pytest.approx((1 - 30 / 40 - 1 / 20) * 40 + 3)
    p = load(men=2, carts=1, arms=60, heavy=9)
    w.trim(p)                                                       # two in hand and two worn; the rest ride as far as they can
    assert p["arms"] == 42 and p["heavy"] == 2


def test_a_wagon_load_of_arms_for_another_town(db, monkeypatch):
    a, b = two_neighbours(db, monkeypatch)
    summer(monkeypatch, True)
    db.execute("UPDATE place SET owner=%s, last_word=%s WHERE id=%s", (a.wid, World(db).day, b.seat["id"]))
    World(db).learn(a.wid, [dict(kind=W.OWN, cell=b.seat["id"], name="X", a=1)])
    db.execute("UPDATE place SET arms=100, medium=20, metal=300, horses=8, wagons=2, feed=900 WHERE id=%s", (a.seat["id"],))
    db.execute("UPDATE place SET arms=0, medium=0, metal=0 WHERE id=%s", (b.seat["id"],))
    a.order(slip(a, ("GO", b.seat["id"]), "ARM", "RETURN", men=3, wagons=2, arms=63, medium=13, metal=150))
    turn(db, a, days=25)
    s = db.execute("SELECT * FROM place WHERE id=%s", (b.seat["id"],)).fetchone()
    assert (int(s["arms"]), s["medium"], s["metal"]) == (60, 10, 150), a.texts      # they kept what they stood in
    assert any("60 spears, 10 medium armour, 150 metal" in t for t in a.texts), a.texts


SUBJ = R.SUBJECTS.index


def test_free_towns_know_things(db):
    """One in a few, and of a sort that fits the place."""
    towns = db.execute("SELECT p.*, c.terrain FROM place p JOIN cell c USING (id) WHERE kind='town'").fetchall()
    who = {s: [x for x in towns if x["knows"] >> i & 1] for i, s in enumerate(R.SUBJECTS)}
    print({s: len(v) for s, v in who.items()}, sum(not x["knows"] for x in towns), len(towns))
    assert all(20 < len(v) < len(towns) / 3 for v in who.values())
    assert all(x["timber"] for x in who["bows"]) and all(x["knows"] >> SUBJ("medium") & 1 for x in who["heavy"])
    assert all(x["terrain"] == R.FARM for x in who["farming"])
    glass = [r["cell"] for r in db.execute("SELECT cell FROM ruin").fetchall()]
    assert all(min(g.days(x["id"], c) for c in glass) < R.LORE_NEAR * 1.6 for x in who["heavy"])


def test_pupils_go_and_come_home(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "PUPIL", "PRAGUE")
    t = min((m for m in p.marks.values() if m["kind"] == W.FREE), key=lambda m: g.days(m["cell"], p.seat["id"]))
    db.execute("UPDATE place SET knows=0, food=90000, wood=900 WHERE id=%s", (p.seat["id"],))
    db.execute("UPDATE place SET knows=%s, food=1000 WHERE id=%s", (R.bit("bows") | R.bit("heavy"), t["cell"]))
    bows = SUBJ("bows")
    p.order(dict(op=W.MAKE, origin=p.seat["h"], what=R.MAKING.index("bows")), slip(p, ("GO", t["cell"]), "TALK", "RETURN"))
    turn(db, p, days=16)
    assert any("Nobody at PRAGUE knows how to make bows" in x for x in p.texts) and any("They make good bows and make heavy armour here." in x for x in p.texts), p.texts
    db.execute("UPDATE place SET owner=NULL WHERE id=%s", (t["cell"],))
    fee = R.STUDY_DAYS["bows"] * R.LESSON_FEE
    p.order(dict(op=W.SEND, origin=p.seat["h"], men=5, cargo=20, steps=[(R.GO, t["h"], 0), (R.LEARN, bows, 0), (R.RETURN, 0, 0)]),
            dict(op=W.SEND, origin=p.seat["h"], men=10, carts=8, cargo=350, steps=[(R.GO, t["h"], 0), (R.LEARN, SUBJ("heavy"), 0), (R.LEARN, SUBJ("wagons"), 0), (R.LEARN, bows, 0), (R.RETURN, 0, 0)]))
    turn(db, p, days=3)
    assert not World(db).knows(stock(db, p), bows)
    turn(db, p, days=37)
    said = " ".join(p.texts)
    assert f"will teach us bows for {int(fee)} rations, and we have" in said, p.texts           # the first lot were too poor
    assert "First we must know medium armour" in said and "knows wagons" in said and "It took 10 days" in said, p.texts   # 100 days between ten
    assert "PRAGUE knows bows now. Our people brought it home." in said and stock(db, p)["knows"] == R.bit("bows")
    assert any("We know bows." in ln for ln in p.lines)
    p.order(dict(op=W.MAKE, origin=p.seat["h"], what=R.MAKING.index("bows")))
    turn(db, p)
    assert R.MAKING[stock(db, p)["making"]] == "bows"


def test_what_dies_on_the_road_is_lost_and_what_is_robbed_is_not_taught(db, monkeypatch):
    safe_roads(monkeypatch)
    p = Player(db, "LOST", "PRAGUE")
    w = World(db)
    t = min((m for m in p.marks.values() if m["kind"] == W.FREE), key=lambda m: g.days(m["cell"], p.seat["id"]))
    db.execute("UPDATE place SET knows=0 WHERE id=%s", (p.seat["id"],))
    b = w.launch(p.wid, "band", p.seat["id"], t["cell"], men=5, food=500.0, carts=5, lore=R.bit("bows"), plan=[[R.RETURN, 0, 0]], belief=p.seat["id"])
    w.gone(w.party(b["id"]), "died")
    assert stock(db, p)["knows"] == 0
    db.execute("UPDATE place SET knows=1, grudge=%s WHERE id=%s", ([p.wid], t["cell"]))
    said = []
    monkeypatch.setattr(w, "tell", lambda *a, **k: said.append(a[1]))
    pupil = dict(men=5, cell=t["cell"], owner=p.wid, origin=p.seat["id"], lore=0, food=500)
    assert w.lesson(pupil, R.LEARN, 0) is None and "remembers what we did here" in said[-1]


def test_teachers_and_the_price_of_a_secret(db, monkeypatch):
    a, b = two_neighbours(db, monkeypatch)
    summer(monkeypatch, True)
    db.execute("UPDATE place SET knows=%s WHERE id=%s", (R.bit("medium"), a.seat["id"]))
    db.execute("UPDATE place SET knows=0 WHERE id=%s", (b.seat["id"],))
    i = SUBJ("medium")
    b.order(dict(op=W.SEND, origin=b.seat["h"], men=5, carts=5, cargo=150, steps=[(R.GO, b.h(a.seat["id"]), 0), (R.LEARN, i, 0), (R.RETURN, 0, 0)]))
    turn(db, a, b, days=55)
    assert any("is not free to teach us" in t for t in b.texts), b.texts
    b.order(offer(b, a.seat["id"], (R.FOOD, 0, 300), (R.TEACHING + i, 0, 1), men=2, cargo=40))
    turn(db, a, b, days=20)
    r = db.execute("SELECT id FROM route").fetchone()
    assert r and any("the teaching of medium armour for 300 rations, once" in t for t in a.texts), a.texts
    a.order(dict(op=W.DEAL, id=r["id"], what=W.ACCEPT))
    turn(db, a, b, days=60)
    assert stock(db, b)["knows"] == R.bit("medium") and stock(db, a)["knows"] == R.bit("medium"), b.texts[-5:]      # he still has it too
    # and a present, to a town that never asked
    db.execute("UPDATE place SET knows=0 WHERE id=%s", (b.seat["id"],))
    a.order(dict(op=W.SEND, origin=a.seat["h"], men=20, carts=20, cargo=700, steps=[(R.GO, a.h(b.seat["id"]), 0), (R.TEACH, i, 0), (R.TEACH, SUBJ("bows"), 0), (R.RETURN, 0, 0)]))
    turn(db, a, b, days=45)
    assert stock(db, b)["knows"] == R.bit("medium") and any("ANN's people taught them" in t for t in b.texts), a.texts[-3:]
    assert any("Nobody at PRAGUE knows bows, so they have nothing to teach" in t for t in a.texts)


def test_a_town_can_work_it_out_alone(db, monkeypatch):
    monkeypatch.setitem(R.STUDY_DAYS, "medium", 300)
    p = Player(db, "MONK", "PRAGUE")
    db.execute("UPDATE place SET knows=0, pop=500, food=90000 WHERE id=%s", (p.seat["id"],))
    study = lambda s: dict(op=W.STUDY, origin=p.seat["h"], what=SUBJ(s))
    p.order(study("heavy"), dict(op=W.WORK, origin=p.seat["h"], work=[5, 0, 0, 0, 0, 5]), study("medium"))
    turn(db, p)
    assert any("cannot begin on heavy armour before it knows medium armour" in t for t in p.texts) and any("about 2 days" in t for t in p.texts), p.texts
    assert any("Studying medium armour: 50% done" in ln for ln in p.lines), p.lines
    turn(db, p)
    s = stock(db, p)
    assert s["knows"] == R.bit("medium") and s["study"] == -1 and any("worked it out by themselves" in t for t in p.texts)
    p.order(study("heavy"))
    turn(db, p)
    assert stock(db, p)["study"] == SUBJ("heavy")
    monkeypatch.setitem(R.KNOWN, "bows", 1)
    assert World(db).knows(stock(db, p), SUBJ("bows"))          # a game where everybody has always known


def test_better_farming_level_by_level(db, monkeypatch):
    a, b = two_neighbours(db, monkeypatch)
    f, up = SUBJ("farming"), lambda n: R.upto("farming", n)
    at = lambda p: R.level(stock(db, p)["knows"], "farming")
    put = lambda p, n, **kw: db.execute("UPDATE place SET knows=%s, food=90000, study=-1, studied='{0,0,0,0,0,0}' WHERE id=%s", (up(n), p.seat["id"]))
    assert R.level(up(7) | R.bit("heavy"), "farming") == 7 and R.level(up(3) | up(5), "farming") == 5 and up(20) == up(10) < 2 ** 31
    # some free towns are further on than others
    n = [R.level(r["knows"], "farming") for r in db.execute("SELECT knows FROM place").fetchall()]
    assert n.count(1) > n.count(2) > n.count(3) > n.count(4) > 0 and max(n) <= R.FARMING_LEVELS
    # two lessons, two levels, and the second is dearer
    t = db.execute("SELECT id FROM place WHERE owner IS NULL LIMIT 1").fetchone()["id"]
    db.execute("UPDATE place SET knows=%s, grudge='{}' WHERE id=%s", (up(3), t))
    put(a, 1)
    w = World(db)
    assert "They farm well (level 3) here." in w.skills(w.place(t))
    p = w.launch(a.wid, "band", a.seat["id"], t, men=10, food=5000.0, plan=[[R.LEARN, f, 0]] * 4 + [[R.RETURN, 0, 0]], belief=a.seat["id"])
    p["cell"] = t
    fees = []
    for want in (2, 3):
        had = p["food"]
        assert w.lesson(p, R.LEARN, f) == math.ceil(600 * 1.25 ** (want - 1) * R.LESSON_TIME / 10)
        fees.append(had - p["food"])
        w.hold_ends(p)
        assert R.level(p["lore"], "farming") == want
        p["leg"], p["pc"] = "out", want - 1
    assert fees == [math.ceil(600 * 1.25 * .2), math.ceil(600 * 1.25 ** 2 * .2)]
    assert w.lesson(p, R.LEARN, f) is None                      # they can teach us no more
    w.absorb(p, w.place(a.seat["id"]))
    assert at(a) == 3
    # study goes on from level to level
    put(b, 1)
    db.execute("UPDATE place SET pop=500, work_study=10, work_farm=0, work_feed=0, work_wood=0, work_craft=0, work_build=0 WHERE id=%s", (b.seat["id"],))
    b.order(dict(op=W.STUDY, origin=b.seat["h"], what=f))
    turn(db, a, b)
    assert any("will study level 2 of better farming" in x for x in b.texts) and any("Studying level 2 of better farming" in x for x in b.lines), b.lines
    turn(db, a, b, days=5)                                      # 300 days' work a day: 750, 937
    assert at(b) == 3 and stock(db, b)["study"] == f, b.texts
    assert any("knows level 3 of better farming now. They worked it out by themselves. They go on to level 4." in x for x in b.texts), b.texts
    monkeypatch.setattr(R, "FARMING_LEVELS", 4)
    turn(db, a, b, days=5)
    assert at(b) == 4 and stock(db, b)["study"] == -1
    monkeypatch.setattr(R, "FARMING_LEVELS", 10)
    # one bargain, one level: and it ends when there is no more to tell
    put(a, 3), put(b, 1)
    db.execute("UPDATE place SET work_study=0, work_farm=10 WHERE id=%s", (b.seat["id"],))
    a.order(offer(a, b.seat["id"], (R.TEACHING + f, 0, 1), (R.FOOD, 0, 100), every=10, men=2, cargo=40))
    turn(db, a, b, days=20)
    b.order(dict(op=W.DEAL, id=db.execute("SELECT id FROM route").fetchone()["id"], what=W.ACCEPT))
    seen = set()
    for _ in range(100):
        turn(db, a, b)
        seen.add(at(b))
    assert seen == {1, 2, 3} and at(a) == 3 and not db.execute("SELECT open FROM route").fetchone()["open"]
    assert any("has nothing more to learn from it" in x for x in a.texts) and any("has nothing more to learn from it" in x for x in b.texts), a.texts[-4:]
    # a present, and a game where everybody starts at level 2
    put(a, 5)
    a.order(dict(op=W.SEND, origin=a.seat["h"], men=20, carts=20, cargo=700, steps=[(R.GO, a.h(b.seat["id"]), 0), (R.TEACH, f, 0), (R.TEACH, f, 0), (R.RETURN, 0, 0)]))
    turn(db, a, b, days=40)
    assert at(b) == 5, a.texts[-3:]
    monkeypatch.setitem(R.KNOWN, "farming", 2)
    w = World(db)
    assert w.level(0, f) == 2 and w.special(up(2), R.SUBJECT) == [] and w.special(up(3), R.SUBJECT) == ["better farming (level 3)"]


def test_know_how_is_worth_having(db, monkeypatch):
    from logistica import db as D, engine as E
    p = Player(db, "WISE", "PRAGUE")
    db.execute("DELETE FROM place WHERE id<>%s", (p.seat["id"],))

    def day(knows):
        db.execute("UPDATE place SET knows=%s, pop=100, food=10000, horses=100, feed=9999, wagons=0, work_farm=10, work_feed=0, work_wood=0, work_craft=0, work_build=0 WHERE id=%s", (knows, p.seat["id"]))
        db.execute(E.ECONOMY, D.economy_numbers(170))
        s = stock(db, p)
        return s["food"], s["horses"] - 100
    (f0, h0), (f1, h1) = day(0), day(R.bit("farming") | R.bit("breeding"))
    assert f1 > f0 and h1 == pytest.approx(h0 * R.BREEDING_GAIN)
    farm = lambda n: day(R.upto("farming", n))[0]
    each = farm(1) - farm(0)
    assert each > 0 and [farm(n) - farm(0) for n in (2, 5, 10)] == pytest.approx([2 * each, 5 * each, 10 * each])      # they add up
    monkeypatch.setattr(R, "FARMING_LEVELS", 4)
    assert farm(10) - farm(0) == pytest.approx(4 * each)
    monkeypatch.setattr(R, "FARMING_GAIN", .2)
    assert farm(1) - farm(0) == pytest.approx(2 * each)
    db.execute("UPDATE place SET knows=0, wood=900, pop=400 WHERE id=%s", (p.seat["id"],))
    p.order(slip(p, ("HEAD", "EAST", 1), "RETURN", men=4, wagons=2))
    turn(db, p)
    assert any("Only 0 wagons: nobody here knows how to build one" in t for t in p.texts), p.texts
