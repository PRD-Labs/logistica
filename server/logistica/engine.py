# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""The world moves one day at a time, and nobody knows anything until
somebody walks home and says so."""
import json
import math
import random
import re
import secrets
from . import book, cipher, grid as g, rules as R, wire as W
from .db import HERE, economy_numbers, pasture, seed_guns, timber
from .path import Paths

ECONOMY = (HERE / "economy.sql").read_text()
_paths = {}


def number(n, word):
    n = int(n)
    return f"{n} {word if n != 1 else word.rstrip('s')}"


class World:
    def __init__(self, db):
        self.db = db
        self.day = int(self.meta("day"))
        self.seed = int(self.meta("seed"))
        if self.seed not in _paths:
            import numpy as np
            t = np.zeros(g.NCELLS, np.uint8)
            m = np.zeros(g.NCELLS, np.int32)
            rows = self.q("SELECT id, terrain, landmass FROM cell")
            ids = [r["id"] for r in rows]
            t[ids] = [r["terrain"] for r in rows]
            m[ids] = [r["landmass"] for r in rows]
            _paths[self.seed] = Paths(t, m)
        self.paths = _paths[self.seed]
        self.rng = random.Random(f"{self.seed}/{self.day}")
        self.moving = False                     # has the day's walking begun?
        self.pending_marks = []                 # what a steward's answer adds to the map

    # -- small tools -------------------------------------------------------
    def q(self, sql, *a):
        return self.db.execute(sql, a).fetchall()

    def one(self, sql, *a):
        return self.db.execute(sql, a).fetchone()

    def x(self, sql, *a):
        self.db.execute(sql, a)

    def meta(self, k):
        return self.one("SELECT v FROM meta WHERE k=%s", k)["v"]

    def place(self, cell):
        return self.one("SELECT * FROM place WHERE id=%s", cell)

    def warlord(self, wid):
        return self.one("SELECT * FROM warlord WHERE id=%s", wid)

    def name(self, cell):
        """For the umpire's chronicle only."""
        p = self.one("SELECT name FROM place WHERE id=%s", cell)
        return p["name"] if p else f"map {g.ref(cell)}"

    def way(self, a, b):
        """How b lies from a, in words: '3 marches north-east'."""
        n = max(1, round(g.days(a, b)))
        return f"{n} march{'es' if n > 1 else ''} {g.COMPASS[g.bearing(a, b)].lower()}"

    def where(self, cell, wid):
        """Name a spot the only way this warlord could follow."""
        ks = self.q("SELECT cell, name FROM known WHERE warlord=%s AND (seen OR cell=%s)", wid, cell)
        here = self.place(cell)
        if here:
            return here["name"]
        k = min(ks, key=lambda r: g.days(r["cell"], cell), default=None)
        if not k:
            return "a place with no name"
        return k["name"] if k["cell"] == cell else f"{self.way(k['cell'], cell)} of {k['name']}"

    def terrain(self, cell):
        return self.paths.t[cell]

    def log(self, text, wid=None):
        self.x("INSERT INTO chronicle (day, warlord, text) VALUES (%s,%s,%s)", self.day, wid, text)

    # -- knowledge ---------------------------------------------------------
    def know(self, wid, text, marks=(), carrier=None, at=None):
        """Write a report: in somebody's satchel, lying in a town waiting for the
        warlord, or, with neither, in his hands now."""
        text = re.sub(r"\bnear (\d+ march)", r"\1", " ".join(text.split()), flags=re.I)
        now = not carrier and at is None
        self.x("INSERT INTO report (warlord, seen, carrier, at, text, marks, delivered) VALUES (%s,%s,%s,%s,%s,%s,%s)",
               wid, self.day, carrier, at, text, json.dumps(list(marks)), self.day if now else None)
        if now:
            self.learn(wid, marks)

    def read_mail(self, wid, where, value):
        """The warlord opens a satchel (where='carrier') or a pile of letters (where='at')."""
        for r in self.q(f"UPDATE report SET delivered=%s, carrier=NULL, at=NULL WHERE warlord=%s AND {where}=%s "
                        "AND delivered IS NULL RETURNING marks", self.day, wid, value):
            self.learn(wid, r["marks"])

    def collect(self, wid, cell, pid):
        """Someone is leaving for wherever he is: take what has been waiting."""
        self.x("UPDATE report SET carrier=%s, at=NULL WHERE warlord=%s AND at=%s AND delivered IS NULL", pid, wid, cell)

    def learn(self, wid, marks):
        """News has arrived: give every new place a number of the warlord's own."""
        for m in marks:
            if m["kind"] in (W.OWN, W.FREE, W.RIVAL, W.DEPOT, W.RUIN):
                seen = m["kind"] in (W.OWN, W.DEPOT, W.RUIN) or m["a"] > 0 or bool(m.get("road"))
                self.x("INSERT INTO known SELECT %s, coalesce(max(h),0)+1, %s, %s, %s, %s FROM known WHERE warlord=%s "
                       "ON CONFLICT (warlord, cell) DO UPDATE SET name=excluded.name, seen=known.seen OR excluded.seen, "
                       "ours=known.ours OR excluded.ours", wid, m["cell"], m["name"], seen, m["kind"] == W.OWN, wid)

    def cell_of(self, wid, h):
        k = self.one("SELECT * FROM known WHERE warlord=%s AND h=%s", wid, h)
        return k and k["cell"]

    def mark_place(self, p, wid):
        m = dict(cell=p["id"], day=self.day, a=round(p["pop"]), name=p["name"])
        if p["owner"] == wid:
            m.update(kind=W.OWN, b=round(p["food"] / 10))
        elif p["owner"]:
            m.update(kind=W.RIVAL, b=p["owner"])
        else:
            m.update(kind=W.FREE, b=self.defenders(p))
        return m

    def glimpse(self, p, wid):
        """What can be told of a town from the hills around it."""
        m = self.mark_place(p, wid)
        return dict(m, a=int(round(m["a"], -1)) or 10, b=m["b"] if m["kind"] == W.RIVAL else 0)

    # -- old world iron ----------------------------------------------------
    @staticmethod
    def guns(gear):
        return sum(v[0] for v in gear.values())

    @staticmethod
    def pool(a, b):
        """Put gear b in with gear a. Makes never mix."""
        for k, (n, m) in b.items():
            v = a.setdefault(k, [0, 0])
            v[0] += int(n)
            v[1] += int(m)
        for k in [k for k, v in a.items() if v == [0, 0]]:
            del a[k]
        return a

    @staticmethod
    def gunners(gear, men, fire=False):
        """How many can fight with a loaded gun of the right make. fire: and do."""
        n = 0
        for k, v in sorted(gear.items(), key=lambda t: -min(t[1][0], t[1][1])):
            use = min(int(men) - n, v[0], v[1] // R.ROUNDS_A_FIGHT)
            if use > 0:
                n += use
                if fire:
                    v[1] -= use * R.ROUNDS_A_FIGHT
        return n

    # -- what goes where -----------------------------------------------------
    @staticmethod
    def spares(p):
        """Weapons and armour beyond one each: {kind: how many}. The best is worn."""
        out = {}
        for kinds in (("bows", "arms"), ("heavy", "medium", "shields")):
            left = max(0, p["men"])
            for k in kinds:
                n = p.get(k, 0)
                worn = min(n, left)
                left -= worn
                out[k] = n - worn
        return out

    def cargo(self, p, food):
        """[(name, resource, amount)]: all that would rather ride, most precious first."""
        men, gear, goods, spare = max(1, p["men"]), (p.get("gear") or {}).values(), p.get("goods"), self.spares(p)
        guns, rounds = sum(v[0] for v in gear), sum(v[1] for v in gear)
        out = [("guns", "guns", max(0, guns - men)), ("rounds", "rounds", max(0, rounds - R.POUCH * min(guns, men)))]
        if goods and not R.walks(goods["kind"]):
            out.append(("goods", R.resource(goods["kind"]), goods["n"]))
        out += [(f"store {i}", R.EXTRAS[int(i)]["name"], n) for i, n in (p.get("stores") or {}).items()]
        out += [("feed", "feed", max(0, p.get("feed", 0) - self.nosebags(p))), ("food", "food", food)]
        out += [(f"spare {k}", k, n) for k, n in spare.items()]
        out += [(f"worn {k}", k, p.get(k, 0) - spare[k]) for k in ("heavy", "medium", "shields")]
        return out + [("metal", "metal", p.get("metal", 0)), ("wood", "wood", p.get("wood", 0))]

    def stow(self, p, food=0):
        """Load the wagons and the carts. Returns (how many are still empty, {name: what is left over})."""
        free, left = {c: p.get(c, 0) for c in ("wagons", "carts")}, {}
        for name, what, n in self.cargo(p, food):
            for c in free:
                full = R.holds(c, what)
                if n > 0 and full:
                    t = min(n, free[c] * full)
                    free[c] -= t / full
                    n -= t
            left[name] = n if n > 1e-6 else 0
        return free, left

    @staticmethod
    def room(free, what):
        return sum(n * R.holds(c, what) for c, n in free.items())

    @staticmethod
    def aboard(p):
        """Food that would rather ride: what is past two days' worth on each back."""
        return max(0, p.get("food", 0) - p["men"] * R.BACK_LOAD)

    def haul_room(self, p, what):
        """Room for more wood or metal: on wheels, and a little on backs."""
        free, left = self.stow(p, self.aboard(p))
        return self.room(free, what) + max(0, p["men"] * 3 - left["wood"] - left["metal"])

    def trim(self, p):
        """Leave behind what neither wheels nor backs will take."""
        if p["men"] <= 0 or self.terrain(p["cell"]) == R.SEA:
            return
        men, (_, left) = p["men"], self.stow(p, self.aboard(p))
        over = left["guns"] * R.GUN_WEIGHT + left["rounds"] / R.ROUNDS_PER_RATION - men * R.BACK_LOAD
        if over > 0:
            rounds = min(left["rounds"], math.ceil(over * R.ROUNDS_PER_RATION))
            guns = min(left["guns"], math.ceil((over - rounds / R.ROUNDS_PER_RATION) / R.GUN_WEIGHT))
            had = {k: v[1] for k, v in p["gear"].items()}
            for i, n in ((1, rounds), (0, guns)):
                for k in sorted(p["gear"], key=lambda k: p["gear"][k][0]):      # from the makes they have fewest of
                    t = min(p["gear"][k][i], math.ceil(n))
                    p["gear"][k][i] -= t
                    n -= t
            if rounds:
                self.bury(p["cell"], {k: n - p["gear"][k][1] for k, n in had.items()})
            self.pool(p["gear"], {})
        backs = men * (R.BACK_MAX - R.BACK_LOAD)
        for i in list(p.get("stores") or {}):
            w = R.EXTRAS[int(i)]["weight"]
            lost = max(0, left[f"store {i}"] - backs / w)
            backs -= min(backs, left[f"store {i}"] * w)
            self.mix(p["stores"], {i: math.ceil(lost)}, -1)
        if left["feed"]:
            p["feed"] -= left["feed"]
        for k in ("bows", "arms", "heavy", "medium", "shields"):
            if left[f"spare {k}"]:
                p[k] -= math.ceil(left[f"spare {k}"])
        over = left["wood"] + left["metal"] - men * 3
        for k in ("wood", "metal"):
            if over > 1e-6:
                t = min(over, left[k])
                p[k] -= t
                over -= t
        if "pack" in p:
            p["food"] = min(p["food"], self.capacity(p))

    @staticmethod
    def nosebags(p):
        """Feed the horses carry for themselves."""
        return p.get("horses", 0) * R.HORSE_EATS * R.HORSE_BAG

    @staticmethod
    def mix(a, b, sign=1):
        """Add simple stores b to a. Nothing is ever left at zero."""
        for k, n in b.items():
            a[k] = a.get(k, 0) + int(n) * sign
            if a[k] <= 0:
                del a[k]
        return a

    @staticmethod
    def list_guns(gear):
        return ", ".join((f"{v[0]} {R.MAKES[int(k)].capitalize()} guns with {v[1]} rounds" if v[0] else f"{v[1]} {R.MAKES[int(k)].capitalize()} rounds") for k, v in sorted(gear.items()) if v != [0, 0])

    @staticmethod
    def list_stores(stores):
        return ", ".join(f"{n} {R.EXTRAS[int(k)]['name']}" for k, n in sorted(stores.items()))

    def list_all(self, p):
        kit = [f"{int(p[k])} {R.GOODS[i]}" for i, k in R.COLUMN.items() if k in R.KIT and p.get(k, 0) >= 1]
        return ", ".join(t for t in (self.list_guns(p["gear"]), *kit, self.list_stores(p["stores"])) if t)

    def ships_at(self, cell):
        return self.q("SELECT s.* FROM ship s LEFT JOIN party p ON p.id=s.crew AND p.ship=s.id WHERE s.cell=%s AND p.id IS NULL "
                      "ORDER BY s.id", cell)

    def way_to(self, p, target):
        """The road for this party, by whatever it has to cross water with."""
        if p["ship"]:
            return self.paths.find(p["cell"], target, 2, self.one("SELECT cell FROM ship WHERE id=%s", p["ship"])["cell"])
        return self.paths.find(p["cell"], target, 0) or (self.paths.find(p["cell"], target, 1) if p["boat"] else None)

    def leads(self, p):
        """Does the warlord himself ride with this party?"""
        return bool(p["owner"]) and self.warlord(p["owner"])["party"] == p["id"]

    def defenders(self, p):
        return p["guard"] + int(p["pop"] * .2)

    def describe(self, p, wid):
        need = max(1, p["pop"] + p["guard"])
        if p["owner"] == wid:
            t = (f"{p['name']} holds. {number(p['pop'], 'souls')}, {number(p['food'], 'rations')} "
                 f"({int(p['food'] / need)} days), {int(p['wood'])} wood, {p['carts']} carts, {int(p['arms'])} spears, "
                 f"{int(p['horses'])} horses, {int(p['feed'])} feed, {p['wagons']} wagons, {p['guard']} guards, walls {p['walls']}.")
            if self.list_all(p):
                t += f" {self.list_all(p)}."
            for sh in self.ships_at(p["id"]):
                t += f" The {sh['name']} lies in the harbour, and she floats."
            return t + self.skills(p).replace("They", "We") + (f" They have been hungry {number(p['hungry'], 'days')}." if p["hungry"] else "")
        d = p["food"] / need
        larder = "starving" if d < 5 else "hungry" if d < 20 else "fed" if d < 60 else "fat"
        who = "answers to no one"
        if p["owner"]:
            who = f"answers to {self.warlord(p['owner'])['name']}"
        about = lambda n: int(round(n, -1)) or 10
        share = self.guns(p["gear"]) / max(1, self.defenders(p))
        iron = "Everyone has a gun." if share > .9 else "Half of them have guns." if share > .4 else \
            "A few guns." if share > .05 else "No guns to speak of."
        iron += "".join(f" A ship lies here, the {sh['name']}, and she floats." for sh in self.ships_at(p["id"]))
        return (f"{p['name']} {who}. About {about(p['pop'])} souls, {larder}. "
                f"{about(self.defenders(p))} could fight. Walls {p['walls']}, {int(p['horses'])} horses. {iron}{self.skills(p)}")

    # -- the road ----------------------------------------------------------
    def speed(self, p):
        """Tenths of a march a day. Food rides on carts first and backs after."""
        wagons = p.get("wagons", 0)
        base = R.SPEED_CART if p["carts"] else \
            (R.SPEED_CONVOY if p["mounted"] or p["men"] <= wagons else R.SPEED_WAGON) if wagons else \
            R.SPEED_HORSE if p["mounted"] else R.SPEED_FOOT
        if p.get("thin") and (p["mounted"] or p.get("wagons")):
            base /= 2
        men = max(1, p["men"])
        _, left = self.stow(p, p["food"])
        backs = left["food"] + left["metal"] + left["wood"] + sum(left[f"worn {k}"] * w for k, w in R.ARMOUR_WEIGHT.items())
        extra = backs / men - (R.HORSE_FREE if p["mounted"] else R.BACK_LOAD)
        return base * (1 - R.BACK_DRAG * min(max(0, extra), R.BACK_MAX - R.BACK_LOAD))

    def capacity(self, p):
        """Rations they can carry with everything else they have."""
        cap = p["men"] * p["pack"] + self.room(self.stow(p)[0], "food")
        if self.terrain(p["cell"]) == R.SEA:
            cap = max(cap, 0) + p["men"] * (R.SHIP_LOAD if p["ship"] else R.RAFT_LOAD)
        return max(0, cap)

    def estimate(self, path, speed, days_food, boat=0):
        """An honest clerk's guess at days one way: food carried, then foraging."""
        t = self.paths.cost(path, boat) / speed
        return math.ceil(t + max(0, t - days_food) * .9)

    def free_num(self, wid):
        used = {r["num"] for r in self.q("SELECT num FROM party WHERE owner=%s UNION "
                                         "SELECT num FROM expected WHERE warlord=%s", wid, wid)}
        last = self.one("SELECT max(id) m FROM party")["m"] or 0
        for i in range(255):
            n = (last + i) % 255 + 1
            if n not in used:
                return n
        return 0

    def launch(self, wid, kind, origin, target, via=None, boat=0, path=None, **kw):
        path = path or self.paths.find(origin, target, boat)
        if not path:
            return None
        p = dict(owner=wid, num=self.free_num(wid) if wid else 0, kind=kind, plan=[], pc=0, men=1, arms=0, bows=0, shields=0, medium=0, heavy=0, metal=0.0,
                 carts=0, food=0.0, wood=0.0, mounted=False, horses=0, wagons=0, feed=0.0, lore=0, target_party=None, orders=None, letter=None,
                 pack=R.BACK_LOAD, gear={}, stores={}, ship=None, belief=None, hops=0, route=None, goods=None,
                 halted=None, leg="out", until_day=0, due=None)
        p.update(kw)
        p.update(boat=boat, origin=origin, cell=origin, target=target, path=path, sent=self.day)
        p["leg_from"] = self.day - (not self.moving)            # sent at dawn, they walk today
        if p["due"] is None:
            one = self.estimate(path, self.speed(p), p["food"] / max(1, p["men"]), boat)
            p["due"] = self.day + (one if p["leg"] == "back" else 2 * one)
        plan, gear, stores = p["plan"], p["gear"], p["stores"]
        p["plan"], p["gear"], p["stores"] = json.dumps(plan), json.dumps(gear), json.dumps(stores)
        if p["orders"] is not None:
            p["orders"] = json.dumps(p["orders"])
        goods = p["goods"]
        p["goods"] = json.dumps(goods) if goods else None
        cols = list(p)
        p["id"] = self.one(f"INSERT INTO party ({','.join(cols)}) VALUES ({','.join(['%s'] * len(cols))}) "
                           "RETURNING id", *p.values())["id"]
        p.update(step=0, progress=0.0, hunger=0, thin=0, plan=plan, gear=gear, stores=stores, goods=goods)
        return p

    def courier(self, wid, origin, target, rider=False, pack=R.BACK_LOAD, **kw):
        """One man, two days' food unless told otherwise, off the books of the place that sends him."""
        pl = self.place(origin)
        if pl["pop"] < 2:
            return None
        kw.setdefault("belief", pl["belief"] or self.warlord(wid)["seat"])
        mounted = bool(rider and pl["horses"] >= 1)
        food = min(pack, pl["food"])
        kw["pack"] = pack
        if mounted:
            kw.update(horses=1, feed=min(R.HORSE_EATS * R.HORSE_BAG, pl["feed"]))
        p = self.launch(wid, "courier", origin, target, mounted=mounted, food=food, **kw) or \
            self.launch(wid, "courier", origin, target, boat=1, mounted=mounted, food=food, **kw)
        if p:
            self.x("UPDATE place SET pop=pop-1, food=food-%s, horses=horses-%s, feed=feed-%s WHERE id=%s",
                   food, p["horses"], p["feed"], origin)
        return p

    def runner(self, b, target, pack=R.BACK_LOAD, **kw):
        """The same, but he leaves from a band in the field."""
        if b["men"] < 2:
            return None
        food = min(pack, b["food"])
        kw = dict(dict(belief=b["belief"], pack=pack), **kw)
        c = self.launch(b["owner"], "courier", b["cell"], target, food=food, **kw) or \
            self.launch(b["owner"], "courier", b["cell"], target, food=food, boat=1, **kw)
        if c:
            b["men"] -= 1
            b["food"] -= food
        return c

    def send_news(self, wid, origin, text, marks=()):
        """A steward writes to the warlord. A man must carry it, to where the
        steward thinks he is. If that is here, or nobody can go, it waits."""
        w, pl = self.warlord(wid), self.place(origin)
        if not w["alive"]:
            return
        if origin == w["seat"] and not w["party"]:
            return self.know(wid, text, marks)
        to = (pl["belief"] if pl["owner"] == wid else None) or w["seat"]
        c = self.courier(wid, origin, to, leg="back", belief=to) if to != origin else None
        if c:
            self.collect(wid, origin, c["id"])
            return self.know(wid, text, marks, c["id"])
        if pl["owner"] == wid:
            self.know(wid, text, marks, at=origin)

    def save(self, p):
        self.x("UPDATE party SET men=%s,arms=%s,carts=%s,food=%s,wood=%s,mounted=%s,cell=%s,target=%s,path=%s,"
               "step=%s,progress=%s,leg=%s,hunger=%s,until_day=%s,plan=%s,pc=%s,leg_from=%s,boat=%s,ship=%s,gear=%s,stores=%s,belief=%s,hops=%s,due=%s,halted=%s,goods=%s,orders=%s,horses=%s,wagons=%s,feed=%s,thin=%s,lore=%s,bows=%s,shields=%s,medium=%s,heavy=%s,metal=%s WHERE id=%s",
               p["men"], p["arms"], p["carts"], p["food"], p["wood"], p["mounted"], p["cell"], p["target"],
               p["path"], p["step"], p["progress"], p["leg"], p["hunger"], p["until_day"],
               json.dumps(p["plan"]), p["pc"], p["leg_from"], p["boat"], p["ship"], json.dumps(p["gear"]), json.dumps(p["stores"]),
               p["belief"], p["hops"], p["due"], p["halted"], json.dumps(p["goods"]) if p["goods"] else None,
               json.dumps(p["orders"]) if isinstance(p["orders"], (list, dict)) else p["orders"],
               p["horses"], p["wagons"], p["feed"], p["thin"], p["lore"], *(p[k] for k in R.KIT), p["id"])

    def gone(self, p, why=""):
        """They will not be coming back, and nobody is told."""
        if why:
            self.log(f"{p['kind']} {p['num']} at {self.name(p['cell'])}: {why}", p["owner"])
        self.bury(p["cell"], self.rounds_on(p))
        self.x("DELETE FROM report WHERE carrier=%s", p["id"])
        self.x("DELETE FROM party WHERE id=%s", p["id"])
        p["men"] = 0
        if self.leads(p):
            self.finish(p["owner"], f"Day {self.day}. You died on the road, {self.where(p['cell'], p['owner'])}. "
                                    f"Nobody will know for weeks.")

    def finish(self, wid, text, marks=()):
        """The end of a warlord."""
        w = self.warlord(wid)
        self.know(wid, f"{text} You ruled {self.day - w['joined']} days and your renown was {w['renown']}. "
                       f"Write JOIN to begin again.", marks)
        self.x("UPDATE warlord SET alive=false, party=NULL WHERE id=%s", wid)
        self.log(f"{w['name']} is finished", wid)
        self.x("DELETE FROM report WHERE warlord=%s AND delivered IS NULL", wid)
        for p in self.q("SELECT p.* FROM party p JOIN ruin r USING (cell) WHERE p.owner=%s", wid):
            self.bury(p["cell"], self.rounds_on(p))
        self.x("DELETE FROM party WHERE owner=%s", wid)
        self.x("DELETE FROM depot WHERE owner=%s", wid)
        self.x("UPDATE route SET open=false, willing=false WHERE a=%s OR b=%s", wid, wid)

    def reroute(self, p, target, leg):
        path = self.way_to(p, target) or self.paths.find(p["cell"], target, 1)
        if not path:                                    # marooned: walk nowhere, live off the land
            path = [p["cell"]]
        p.update(path=path, step=0, progress=0.0, target=target, leg=leg, leg_from=self.day, halted=None)

    def nearest_own(self, wid, cell, but=None):
        ps = [r for r in self.q("SELECT id FROM place WHERE owner=%s", wid) if r["id"] != but]
        return min((r["id"] for r in ps), key=lambda c: g.days(c, cell), default=None)

    def go_home(self, p):
        """Bands go back where they came from. Messengers, and men alone, go to
        where they were told the warlord would be."""
        w = self.warlord(p["owner"])
        lead = w["party"] == p["id"]
        home = w["seat"] if lead else p["belief"] if p["kind"] == "courier" or p["men"] == 1 else p["origin"]
        for h in (home, p["belief"], w["seat"] if lead else None):
            o = h and self.place(h)
            if o and o["owner"] == p["owner"]:
                return self.reroute(p, h, "back")
        # nowhere he knows of is still ours: he will only find that out by going there
        self.reroute(p, self.nearest_own(p["owner"], p["cell"]) or p["cell"] if lead or p["cell"] == home else home or p["cell"], "back")

    def tell(self, p, text, marks=(), urgent=False):
        """Something for the warlord. If he is with them he sees it himself. If
        not it goes in the party's own satchel, to be read when they are home,
        unless it is urgent and a man can be spared."""
        wid = p["owner"]
        w = self.warlord(wid)
        if not w["alive"]:
            return
        if w["party"] == p["id"]:
            return self.know(wid, text, marks)
        if urgent and p["men"] > 1 and not (p["leg"] == "back" and p["target"] == p["belief"]):
            here = self.place(p["cell"])
            if here and here["owner"] == wid:
                return self.send_news(wid, p["cell"], text, marks)
            c = self.runner(p, p["belief"], leg="back")
            if c:
                return self.know(wid, text, marks, c["id"])
        self.know(wid, text, marks, p["id"])

    # -- a day on the road -------------------------------------------------
    @staticmethod
    def ahead(p, *verbs):
        """Is any of these still to be done on the slip?"""
        return p["leg"] != "back" and any(st[0] in verbs for st in (p["plan"] or [])[p["pc"]:])

    # -- know-how ----------------------------------------------------------
    @staticmethod
    def knows(pl, i):
        return bool((pl["knows"] | R.known_to_all()) >> i & 1)

    @staticmethod
    def level(knows, i):
        """How far along they are with a subject, counting what everybody knows."""
        return R.level(knows | R.known_to_all(), R.SUBJECTS[i])

    def special(self, knows, words):
        """What they know beyond what everybody does, in the words of a table."""
        return [words[s] + (f" (level {self.level(knows, i)})" if R.steps(s) > 1 else "") for i, s in enumerate(R.SUBJECTS)
                if self.level(knows, i) > self.level(0, i)]

    def skills(self, pl):
        """What a visitor would notice they can do."""
        can = self.special(pl["knows"], R.SKILL)
        return f" They {', '.join(can[:-1]) + ' and ' + can[-1] if len(can) > 1 else can[0]} here." if can else ""

    def gain(self, pl, bits, how):
        """A town learns something. Its warlord hears of it."""
        now = pl["knows"] | bits
        new = [i for i in range(len(R.SUBJECTS)) if self.level(now, i) > self.level(pl["knows"], i)]
        if not new:
            return
        done = pl["study"] in new and self.level(now, pl["study"]) >= R.steps(R.SUBJECTS[pl["study"]])
        self.x("UPDATE place SET knows=%s, study=%s WHERE id=%s", now, -1 if done else pl["study"], pl["id"])
        if pl["owner"]:
            what = " and ".join(R.called(R.SUBJECTS[i], self.level(now, i)) for i in new)
            t, w = f"Day {self.day}. {pl['name']} knows {what} now. {how}", self.warlord(pl["owner"])
            if pl["id"] == w["seat"] and not w["party"]:
                self.know(w["id"], t)
            else:
                self.send_news(w["id"], pl["id"], t)

    def scholars(self):
        """Those who have found it out for themselves."""
        for pl in self.q("SELECT * FROM place WHERE owner IS NOT NULL AND study>=0 AND work_study>0"):
            i, s = pl["study"], R.SUBJECTS[pl["study"]]
            n = self.level(pl["knows"], i) + 1
            if n > R.steps(s):                          # somebody has changed the settings
                self.x("UPDATE place SET study=-1 WHERE id=%s", pl["id"])
            elif pl["studied"][i] >= R.study_days(s, n):
                self.x("UPDATE place SET studied[%s]=studied[%s]-%s WHERE id=%s", i + 1, i + 1, R.study_days(s, n), pl["id"])
                self.gain(pl, R.upto(s, n), "They worked it out by themselves. " + (f"They go on to level {n + 1}." if n < R.steps(s) else "Set those hands to something else."))

    @staticmethod
    def lesson_days(i, men, n=1):
        return max(1, math.ceil(R.study_days(R.SUBJECTS[i], n) * R.LESSON_TIME / max(1, men)))

    def lesson(self, p, verb, i):
        """Sit down to learn or to teach. Returns the days it will take, or None if it will not happen."""
        pl, what, wid = self.place(p["cell"]), R.SUBJECT[R.SUBJECTS[i]], p["owner"]
        many = R.steps(R.SUBJECTS[i]) > 1
        no = lambda t: self.tell(p, f"Day {self.day}. {t}")
        if not pl:
            return no(f"There is nobody here to {'teach' if verb == R.TEACH else 'learn from'}.")
        if verb == R.TEACH:
            ours, theirs = self.level(p["lore"], i), self.level(pl["knows"], i)
            if not ours:
                return no(f"None of us knows {what} well enough to teach it.")
            if theirs >= ours:
                return no(f"{pl['name']} knows " + (f"as much about {what} as we do." if many else f"all about {what} already."))
            return self.lesson_days(i, p["men"], theirs + 1)
        have, theirs = self.level(p["lore"] | self.home_lore(p), i), self.level(pl["knows"], i)
        if not theirs:
            return no(f"Nobody at {pl['name']} knows {what}.")
        if have >= theirs:
            return no(f"{pl['name']} knows no more about {what} than we do." if many else f"We know {what} already.")
        what = R.called(R.SUBJECTS[i], have + 1)
        before = R.BEFORE.get(R.SUBJECTS[i])
        if before and not (p["lore"] | self.home_lore(p)) & R.bit(before):
            return no(f"We could not follow it. First we must know {R.SUBJECT[before]}.")
        if pl["owner"] and pl["owner"] != wid:
            return no(f"{pl['name']} is not free to teach us. Its warlord may sell the teaching of {what}, if you make him an offer.")
        if not pl["owner"]:
            if wid in pl["grudge"]:
                return no(f"{pl['name']} remembers what we did here. They will teach us nothing.")
            fee = math.ceil(R.study_days(R.SUBJECTS[i], have + 1) * R.LESSON_FEE)
            if p["food"] < fee:
                return no(f"{pl['name']} will teach us {what} for {fee} rations, and we have {int(p['food'])}.")
            p["food"] -= fee
            self.x("UPDATE place SET food=food+%s WHERE id=%s", fee, pl["id"])
        return self.lesson_days(i, p["men"], have + 1)

    def home_lore(self, p):
        home = self.place(p["origin"])
        return (home["knows"] if home and home["owner"] == p["owner"] else 0) | R.known_to_all()

    # -- horses ------------------------------------------------------------
    def grass(self, cell):
        """How much of its dinner a horse finds here today: all, some or none."""
        lat = g.latlon(cell)[0]
        season = 1 + min(.85, abs(lat) / 60) * (lat > 0 or -1) * math.sin(2 * math.pi * (self.day - 80) / 360)
        return 0 if self.terrain(cell) not in R.GRASSLAND else 1 if season >= R.GRASS_SEASON else R.WINTER_GRASS

    def graze(self, p):
        """The horses' dinner: grass, or feed, or nothing."""
        if not p["horses"]:
            p["thin"] = 0
            return
        found = self.grass(p["cell"])
        need = p["horses"] * R.HORSE_EATS * (1 - found)
        if p["feed"] >= need:
            p["feed"] -= need
            p["thin"] = 0
        else:
            p["feed"] = 0.0
            p["thin"] = min(p["thin"] + 1, R.HORSE_LASTS) if found else p["thin"] + 1      # half a dinner: half the pace, but alive
            if p["thin"] > R.HORSE_LASTS:
                dead = min(p["horses"], math.ceil(p["horses"] * .2))
                self.tell(p, f"Day {self.day}. No grass and no feed. {number(dead, 'horses')} died, and we ate them.")
                self.butcher(p, dead)

    def butcher(self, p, n):
        p["horses"] -= n
        p["food"] += n * R.HORSE_MEAT
        self.unhitch(p)

    @staticmethod
    def to_ride(men, wagons):
        """Horses it takes for nobody to be on foot: the teams, and one for each who is not driving."""
        return wagons * R.WAGON_TEAM + men - wagons

    def unhitch(self, p):
        """No more riders or wagons than there are horses for. The rest stays by the road."""
        p["wagons"] = min(p["wagons"], p["horses"] // R.WAGON_TEAM, p["men"])
        p["mounted"] = bool(p["mounted"] and p["horses"] >= self.to_ride(p["men"], p["wagons"]))
        self.trim(p)

    def resupply(self, p):
        """Fill the packs wherever a friend keeps a larder."""
        if p["horses"] and p["feed"] < self.nosebags(p):
            pl = self.place(p["cell"])
            if pl and pl["owner"] and pl["owner"] == p["owner"]:
                t = min(self.nosebags(p) - p["feed"], pl["feed"])
                self.x("UPDATE place SET feed=feed-%s WHERE id=%s", t, pl["id"])
                p["feed"] += t
        want = self.capacity(p) - p["food"] if p["kind"] != "raiders" else 0
        if self.ahead(p, R.DROP, R.TALK):
            want = min(want, p["men"])                          # do not strip a friend to fill the wagons
        if self.terrain(p["cell"]) != R.SEA and p["leg"] == "back":
            want = min(want, p["men"] * max(p["pack"], R.BACK_LOAD * 2) - p["food"])
        if want <= 0:
            return
        pl = self.place(p["cell"])
        if pl and pl["owner"] == p["owner"]:
            t = min(want, pl["food"])
            self.x("UPDATE place SET food=food-%s WHERE id=%s", t, pl["id"])
            p["food"] += t
            want -= t
        elif pl and p["men"] <= 2 and want >= 1 and self.rng.random() < .6:
            t = min(want, pl["food"], 2 * p["men"])             # strangers are fed, more often than not
            self.x("UPDATE place SET food=food-%s WHERE id=%s", t, pl["id"])
            p["food"] += t
            want -= t
        for d in self.q("SELECT * FROM depot WHERE cell=%s AND food>0", p["cell"]):
            if want > 0 and (d["owner"] == p["owner"] or self.rng.random() < .3):
                t = min(want, d["food"])
                self.x("UPDATE depot SET food=food-%s WHERE cell=%s AND owner=%s", t, d["cell"], d["owner"])
                p["food"] += t
                want -= t

    def travel(self, p):
        """One party, one day. May end in p['men'] == 0."""
        rng, here = self.rng, self.terrain(p["cell"])
        if p["men"] == 1 and rng.random() < R.HAZARD[here]:
            return self.gone(p, "never seen again")
        if here == R.GLASS and p["men"] > 1:
            sick = sum(rng.random() < .02 for _ in range(p["men"]))
            p["men"] -= sick
            if p["men"] <= 0:
                return self.gone(p, "died on the glass")
        self.resupply(p)
        points = 10 if here == R.SEA else self.speed(p)         # water carries carts, packs and horses alike
        self.trim(p)
        if p["food"] >= p["men"]:
            p["food"] -= p["men"]
            p["hunger"] = 0
        else:
            found = min(R.FORAGE_CAP, sum(2 for _ in range(min(p["men"], 60)) if rng.random() < R.FORAGE[here]))
            if p["men"] > 60:
                found = min(R.FORAGE_CAP, p["men"] * 2 * R.FORAGE[here])
            p["food"] += found
            if p["food"] >= p["men"]:
                p["food"] -= p["men"]
                p["hunger"] = 0
                points = 0                                      # the day went on finding dinner
            else:
                short = 1 - p["food"] / p["men"]
                p["food"] = 0
                p["hunger"] += 1
                points /= 2
                if p["horses"] and p["hunger"] >= 2:            # so be it
                    p["hunger"] = 0
                    self.butcher(p, min(p["horses"], math.ceil(p["men"] * 8 / R.HORSE_MEAT)))
                elif p["men"] == 1:
                    if p["hunger"] > 3:
                        return self.gone(p, "starved")
                else:
                    lost = sum(rng.random() < .05 * p["hunger"] * short for _ in range(p["men"]))
                    p["men"] -= lost
                    p["carts"] = min(p["carts"], p["men"])
                    self.trim(p)
                    if p["men"] <= 0:
                        return self.gone(p, "starved to the last man")
        self.graze(p)
        p["wagons"] = min(p["wagons"], p["men"])
        p["food"] = min(p["food"], self.capacity(p))
        if p["leg"] == "hold":
            return
        p["progress"] += points
        while p["step"] + 1 < len(p["path"]):
            nxt = p["path"][p["step"] + 1]
            boat = 2 if p["ship"] else 1
            c = self.paths.step_cost(p["cell"], nxt, boat)
            wet = self.terrain(nxt) == R.SEA
            port = None
            if wet and here != R.SEA:
                sh = p["ship"] and self.one("SELECT * FROM ship WHERE id=%s", p["ship"])
                if sh and (sh["cell"] != p["cell"] or sh["crew"] != p["id"]):
                    p["ship"], p["boat"], p["progress"] = None, 1, 0
                    self.tell(p, f"Day {self.day}. The {sh['name']} was gone when we came to the shore.")
                    return self.go_home(p) if p["leg"] == "out" else self.reroute(p, p["target"], "back")
                port = self.place(p["cell"])
                if not port or port["owner"] != p["owner"]:
                    port = None
                elif boat == 1:
                    c -= R.RAFT_BUILD                           # there are boats enough for a coasting trip at home
            if p["progress"] < c:
                break
            p["progress"] -= c
            if p["ship"] and (wet or here == R.SEA):            # she stays where they step ashore
                self.x("UPDATE ship SET cell=%s WHERE id=%s", nxt, p["ship"])
            if port:                                            # your own port stocks the hold
                t = min(p["men"] * (R.SHIP_LOAD if p["ship"] else R.RAFT_LOAD), port["food"])
                self.x("UPDATE place SET food=food-%s WHERE id=%s", t, port["id"])
                p["food"] += t
                if p["horses"]:
                    t = min(max(0, p["horses"] * R.HORSE_EATS * (R.SHIP_LOAD if p["ship"] else R.RAFT_LOAD) - p["feed"]), port["feed"])
                    self.x("UPDATE place SET feed=feed-%s WHERE id=%s", t, port["id"])
                    p["feed"] += t
            ashore = here == R.SEA and not wet
            p["cell"], here = nxt, self.terrain(nxt)
            p["step"] += 1
            if ashore:
                self.unhitch(p)
            p["food"] = min(p["food"], self.capacity(p))
            if p["kind"] != "raiders" and p["step"] + 1 < len(p["path"]):
                self.resupply(p)
            if self.meet(p):
                return
        heading = p["leg"] == "out" and p["kind"] == "band" and p["plan"][p["pc"]]
        if p["step"] + 1 >= len(p["path"]) or \
                heading and heading[0] == R.HEAD and self.day - p["leg_from"] >= max(1, heading[2]):
            self.arrive(p)

    def meet(self, p):
        """Strangers on the same day's walk. True if p is no more. Only raiders and
        bands sent to fight or to hold the road pick quarrels; the rest walk by."""
        def hostile(b):
            return b["kind"] == "raiders" or self.ahead(b, R.STORM, R.RAID, R.HOLD)
        for o in self.q("SELECT * FROM party WHERE cell=%s AND id<>%s AND owner IS DISTINCT FROM %s AND men>0",
                        p["cell"], p["id"], p["owner"]):
            if not (hostile(p) or hostile(o)) or self.rng.random() > .5:
                continue
            big, small = (p, o) if p["men"] >= o["men"] else (o, p)
            if hostile(big) and big["men"] >= 4 and small["men"] <= 2:
                if big["owner"]:
                    who = self.warlord(small["owner"])["name"] if small["owner"] else "nobody"
                    said = f' He carried a letter: "{small["letter"]}"' if small["letter"] else ""
                    if small["orders"]:
                        said = " His satchel was in code."
                    self.tell(big, f"Day {self.day}. Near {self.where(big['cell'], big['owner'])} we took a messenger "
                                                f"of {who}, heading {g.COMPASS[g.bearing(big['cell'], small['target'])].lower()}.{said}")
                    if big is not p:
                        self.save(big)
                self.gone(small, "taken on the road")
                if small is p:
                    return True
            elif big["men"] >= 4 and small["men"] >= 4 and "band" in (big["kind"], small["kind"]):
                a, b, tough, soft = self.battle(big, small)
                r = a * self.rng.uniform(.8, 1.25) / (b * self.rng.uniform(.8, 1.25))
                win, lose = (big, small) if r > 1 else (small, big)
                r = max(r, 1 / r)
                win["men"] -= int(win["men"] * .35 / r * (1 - (tough if win is big else soft)))
                win["food"] += lose["food"]
                win["wood"] += lose["wood"]
                win["carts"] = min(win["men"], win["carts"] + lose["carts"])
                win["lore"] |= lose["lore"]                 # prisoners talk
                for k in ("horses", "wagons", "feed"):
                    win[k] += lose[k]
                for k in ("arms", *R.KIT):
                    win[k] += lose[k] if k == "metal" else lose[k] // 2
                self.pool(win["gear"], lose["gear"])
                lose["gear"] = {}
                self.mix(win["stores"], lose["stores"])
                if lose["goods"]:
                    self.unload(win, lose["goods"])
                    lose["goods"] = None
                self.unhitch(win)
                if win["owner"]:
                    foe = self.warlord(lose["owner"])["name"] if lose["owner"] else "raiders"
                    self.tell(win, f"Day {self.day}. We met {number(lose['men'], 'men')} of {foe} near "
                                                f"{self.where(win['cell'], win['owner'])} and broke them. {win['men']} of us stand."
                                   + (f" We have {self.list_guns(win['gear'])}." if win["gear"] else ""))
                if win is not p:
                    self.save(win)
                self.gone(lose, "destroyed in the field")
                if lose is p:
                    return True
        return False

    @staticmethod
    def force(p, men, gunners, foe, walls=False, sheltered=False):
        """What a side is worth in a fight. foe: (his men, his gunners, is he mounted).
        Returns (strength, the share of blows its armour stops)."""
        rest = max(0, men - gunners)
        bows = min(p["bows"], rest)
        spears = min(p["arms"], rest - bows)
        mounted = foe[2] and not walls
        s = gunners * R.GUN_POWER + bows * (R.BOW_WALL if sheltered else R.BOW_POWER) + \
            spears * (R.SPEAR_POWER + (R.SPEAR_HORSE if mounted else 0)) + (rest - bows - spears) * R.BARE_POWER
        if p.get("mounted") and not walls:
            s *= R.HORSE_POWER
        stops, left = 0, max(1, men)
        for k in ("heavy", "medium", "shields"):
            n = min(p[k], left)
            stops += n * R.ARMOUR[k] / max(1, men)
            left -= n
        stops = min(.95, stops * (1 - R.ARMOUR_GUNS * min(1, foe[1] / max(1, foe[0]))))
        return max(.1, s * (1 + stops)), stops

    def battle(self, a, b, militia=None):
        """Two bands in the open, or a band and a town (militia: who will stand
        on its walls). Both sides burn cartridges. Returns their strengths, and
        the share of blows each one's armour stops."""
        town = militia is not None
        men = b["men"] if not town else militia + b["guard"] * .5
        ga = self.gunners(a["gear"], a["men"], fire=True)
        gb = self.gunners(b["gear"], militia if town else men, fire=True)
        sa, ta = self.force(a, a["men"], ga, (men, gb, bool(b.get("mounted"))), town)
        sb, tb = self.force(b, men, gb, (a["men"], ga, a["mounted"]), town, town and b["walls"] > 0)
        return sa, sb * (1 + .2 * b["walls"] if town else 1), ta, tb

    # -- arrivals ----------------------------------------------------------
    def arrive(self, p):
        if p["kind"] == "raiders":
            return self.raid(p)
        if p["leg"] == "back":
            return self.homecoming(p)
        if p["kind"] == "courier":
            return self.deliver(p)
        self.leg_report(p)
        p["pc"] += 1
        self.next_step(p)

    def next_step(self, p):
        """Work down the slip until something takes time, or they are gone."""
        while p["men"] > 0:
            if p["pc"] >= len(p["plan"]):
                here = self.place(p["cell"])
                if self.leads(p) and here and here["owner"] == p["owner"]:
                    return self.garrison(p, here, guard=False)      # journey's end: this is the seat now
                return self.go_home(p)
            verb, a, n = p["plan"][p["pc"]]
            if verb == R.RETURN:
                return self.go_home(p)
            if verb in (R.GO, R.HEAD):
                path, why, halted = self.plot(p["owner"], p["cell"], verb, a, n, p["boat"], p["ship"])
                if not path:
                    self.tell(p, f"Day {self.day}. {why}")
                    if verb == R.GO:                    # lost; no sense going on
                        return self.go_home(p)
                elif len(path) > 1:
                    p.update(path=path, step=0, progress=0.0, target=path[-1], leg="out",
                             leg_from=self.day - (not self.moving), halted=halted)
                    return
            elif verb == R.CUT and not timber(self.terrain, p["cell"]):
                self.tell(p, f"Day {self.day}. There is no forest within a march of here. We cut nothing.")
            elif verb == R.DIG and not self.one("SELECT 1 FROM ruin WHERE cell=%s", p["cell"]):
                self.tell(p, f"Day {self.day}. There is nothing here to dig for.")
            elif verb in (R.LEARN, R.TEACH):
                days = self.lesson(p, verb, a)
                if days:
                    p.update(leg="hold", leg_from=self.day, until_day=self.day + days)
                    return
            elif verb in (R.WAIT, R.HOLD, R.DIG, R.CUT):
                here = self.place(p["cell"])
                if verb == R.HOLD and here and here["owner"] == p["owner"]:
                    return self.garrison(p, here)
                p.update(leg="hold", leg_from=self.day, until_day=self.day + max(1, min(n, 120)))
                return
            else:
                {R.DROP: self.do_drop, R.TALK: self.do_talk, R.STORM: self.do_storm,
                 R.RAID: self.do_raid, R.SETTLE: self.do_settle, R.BOARD: self.do_board, R.ARM: self.do_arm, R.OFFER: self.do_offer,
                 R.FOR: lambda p, n: None, R.TRADE: self.do_trade}[verb](p, n)
            p["pc"] += 1

    def plot(self, wid, at, verb, a, n, boat, ship=None):
        """Choose the ground for one leg. Returns (path, why not, what will stop them)."""
        dock = self.one("SELECT cell FROM ship WHERE id=%s", ship)["cell"] if ship else None
        if verb == R.HEAD:
            path, halted = [at], None
            for c in g.march(at, a - 1, min(n or 1, 120) * (5 if ship else 2) + 1):
                if self.terrain(c) == R.SEA and not (
                        ship and (path[-1] == dock or self.terrain(path[-1]) == R.SEA) or not ship and boat and self.paths.shore[c]):
                    halted = "Open water stopped us." if boat else "Water stopped us."
                    break
                path.append(c)
            if len(path) == 1:
                return None, f"Water lies {g.COMPASS[a - 1].lower()} of us. We could not go that way.", None
            return path, "", halted
        k = self.one("SELECT * FROM known WHERE warlord=%s AND h=%s", wid, a)
        if not k:
            return None, "The slip names a place we have never heard of.", None
        if k["cell"] == at:
            return [at], "", None
        if not k["seen"] and g.days(at, k["cell"]) > R.HEARSAY:
            return None, f"Nobody here knows the road to {k['name']}. Someone will have to find it.", None
        path = self.paths.find(at, k["cell"], 2, dock) if ship else \
            self.paths.find(at, k["cell"], 0) or (self.paths.find(at, k["cell"], 1) if boat else None)
        return path, f"There is no way to {k['name']} " + ("from where she lies." if ship else "without a ship." if boat else
                                                         "by land. It would need a boat, or a ship."), None

    def hold_ends(self, p):
        verb = p["plan"][p["pc"]][0]
        t, m = self.survey(p["cell"], p["owner"])
        if verb == R.DIG:
            t = f"We dug for {self.day - p['leg_from']} days and have {self.haul(p)}."
        elif verb in (R.LEARN, R.TEACH):
            i, pl = p["plan"][p["pc"]][1], self.place(p["cell"])
            s = R.SUBJECTS[i]
            if verb == R.LEARN:
                n = min(self.level(p["lore"] | self.home_lore(p), i) + 1, R.steps(s))
                what = R.called(s, n)
                p["lore"] |= R.upto(s, n)
                t = f"We know {what} now. It took {self.day - p['leg_from']} days. Now it has to get home."
            elif pl:
                n = min(self.level(pl["knows"], i) + 1, self.level(p["lore"], i))
                what = R.called(s, n)
                self.gain(pl, R.upto(s, n), f"{self.warlord(p['owner'])['name']}'s people taught them.")
                t = f"We taught {pl['name']} {what}."
        elif verb == R.CUT:
            t = f"We cut for {self.day - p['leg_from']} days and have {int(p['wood'])} wood."
        elif verb == R.HOLD:
            t = f"We held the road {self.day - p['leg_from']} days. {number(p['men'], 'men')} fit. {t}"
        self.tell(p, f"Day {self.day}. {t}", m)
        p["pc"] += 1
        p["leg"] = "out"
        self.next_step(p)

    def leg_report(self, p):
        """Everything seen on the leg just walked."""
        if p["route"]:
            return                                              # the same road, the same as last time
        wid = p["owner"]
        self.visited(p)
        verb, a, n = p["plan"][p["pc"]]
        here = self.place(p["cell"])
        if here and here["owner"] == wid:               # any friend from the seat counts as word from it
            self.x("UPDATE place SET last_word=greatest(last_word,%s) WHERE id=%s", p["sent"], here["id"])
            if not self.leads(p):
                self.collect(wid, here["id"], p["id"])
        old = {k["cell"] for k in self.q("SELECT cell FROM known WHERE warlord=%s AND seen", wid)}
        t, m2 = self.survey(p["cell"], wid)
        in_sight = {m["cell"] for m in m2}
        road, m = self.journey(p, (old if verb == R.GO and p["cell"] in old else set()) | in_sight, p["cell"] in old)
        if verb == R.HEAD:
            walked = self.day - p["leg_from"]
            road = f"{number(walked, 'days')} {g.COMPASS[a - 1].lower()}. {road}" + \
                (f" {p['halted']}" if p["halted"] and p["step"] + 1 >= len(p["path"]) else "")
        self.tell(p, f"Day {self.day}. {road} {t}", m + m2)

    def homecoming(self, p):
        pl, w = self.place(p["cell"]), self.warlord(p["owner"])
        if p["route"] and pl and pl["owner"] == p["owner"]:
            self.x("UPDATE route SET party=NULL, lost=0 WHERE id=%s AND party=%s", p["route"], p["id"])
        if p["kind"] == "band" and not p["route"] and len(p["path"]) > 2:          # the way back may have been a new one
            old = {k["cell"] for k in self.q("SELECT cell FROM known WHERE warlord=%s AND seen", p["owner"])}
            old |= {m["cell"] for r in self.q("SELECT marks FROM report WHERE carrier=%s", p["id"])
                    for m in r["marks"] if m.get("a")}
            _, m = self.journey(p, old)
            if m:
                start = pl["name"] if pl else "home"
                self.tell(p, f"Day {self.day}. Coming home we passed " + ", ".join(
                    f"{q['name']} ({self.way(p['cell'], q['cell'])} of {start})" for q in m) + ".", m)
        wid, lead = p["owner"], w["party"] == p["id"]
        if not pl or pl["owner"] != wid:
            to = self.nearest_own(wid, p["cell"])
            if to is None:
                if lead:
                    return                                      # a warlord with nothing but the people round him
                return self.gone(p, "had nobody left to come home to")
            p["belief"] = to if p["belief"] == p["cell"] or lead else p["belief"]
            return self.reroute(p, to if p["target"] == p["cell"] else p["target"], "back")
        if lead:
            return self.garrison(p, pl, guard=False)
        home = pl["id"] == w["seat"] and not w["party"]
        seeking = p["kind"] == "courier" or p["target"] == p["belief"]
        if not home and seeking and pl["belief"] and pl["belief"] != pl["id"] and p["hops"] < R.MAX_HOPS:
            p["belief"], p["hops"] = pl["belief"], p["hops"] + 1    # "He's not here. Try there."
            self.collect(wid, pl["id"], p["id"])
            self.resupply(p)
            return self.reroute(p, pl["belief"], "back")
        self.absorb(p, pl)
        if home:
            self.read_mail(wid, "carrier", p["id"])
            self.know(wid, "", [dict(kind=W.GONE, num=p["num"])])
        else:                                                   # leave the satchel with the steward
            self.x("UPDATE place SET last_word=greatest(last_word, %s) WHERE id=%s", p["sent"], pl["id"])
            self.x("UPDATE report SET at=%s, carrier=NULL WHERE carrier=%s", pl["id"], p["id"])
            back = f"Day {self.day}. Band {p['num']} is home at {pl['name']}, {number(p['men'], 'men')}." if p["kind"] == "band" else ""
            mark = [dict(kind=W.GONE, num=p["num"])]
            if seeking or p["route"]:                           # trade news can wait for the next man going
                self.know(wid, "" if p["route"] else back, mark, at=pl["id"])
            else:
                self.send_news(wid, pl["id"], back, mark)
        self.x("DELETE FROM party WHERE id=%s", p["id"])
        p["men"] = 0

    def absorb(self, p, pl, guard=False):
        """The party becomes townsfolk again, or guards."""
        if p["lore"]:
            self.gain(self.place(pl["id"]), p["lore"], "Our people brought it home.")
        if p["goods"]:
            self.stock_add(pl["id"], p["goods"], 1)
        now = self.place(pl["id"])
        gear, stores = self.pool(now["gear"], p["gear"]), self.mix(now["stores"], p["stores"])
        self.x(f"UPDATE place SET {'guard=guard' if guard else 'pop=pop'}+%s, arms=arms+%s, food=food+%s, wood=wood+%s, carts=carts+%s, "
               "bows=bows+%s, shields=shields+%s, medium=medium+%s, heavy=heavy+%s, metal=metal+%s, "
               "horses=horses+%s, wagons=wagons+%s, feed=feed+%s, gear=%s, stores=%s WHERE id=%s", p["men"], p["arms"], p["food"],
               p["wood"], p["carts"], *(p[k] for k in R.KIT), p["horses"], p["wagons"], p["feed"], json.dumps(gear), json.dumps(stores), pl["id"])

    def take_seat(self, wid, cell):
        """The warlord is under this roof from today. Only this roof knows it."""
        was = self.warlord(wid)["seat"]
        self.x("UPDATE warlord SET seat=%s, party=NULL, rally=NULL WHERE id=%s", cell, wid)
        self.x("UPDATE place SET belief=%s, last_word=%s WHERE id=%s", cell, self.day, cell)
        self.read_mail(wid, "at", cell)
        if was != cell:
            self.know(wid, f"{self.place(cell)['name']} is your seat now. Your other towns do not know it. Tell them.")

    def deliver(self, p):
        """A courier reaches whoever he was sent to."""
        wid, orders = p["owner"], p["orders"] or []
        if p["target_party"]:
            b = self.one("SELECT * FROM party WHERE id=%s", p["target_party"])
            if not b:
                self.know(wid, f"Day {self.day}. I looked for the band where they should have been. "
                               f"I found nobody.", carrier=p["id"])
                return self.go_home(p)
            if b["cell"] != p["cell"]:
                return self.reroute(p, b["cell"], "out")
            b["belief"] = p["belief"]
            if orders:
                self.redirect(b, orders[-1])
            if b["men"] > 0:
                self.save(b)
            self.know(wid, f"Day {self.day}. I found band {b['num']} near {self.where(b['cell'], wid)}: {number(b['men'], 'men')}, "
                           f"{number(b['food'], 'rations')}. They have your {'order' if orders else 'word'}.",
                      [self.mark_party(b, b["origin"])] if b["men"] > 0 else [], p["id"])
            return self.go_home(p)
        pl = self.place(p["cell"])
        if orders and orders[0]["op"] == W.DEAL and orders[0]["what"] == W.ACCEPT:
            return self.shake(p, pl, orders[0]["id"])
        if not pl or pl["owner"] != wid:
            m = [self.mark_place(pl, wid)] if pl else []
            self.know(wid, f"Day {self.day}. {self.where(p['cell'], wid)} is no longer ours. "
                           f"I got away with your letter unread.", m, p["id"])
            return self.go_home(p)
        self.x("UPDATE place SET last_word=%s, belief=%s WHERE id=%s", self.day, p["belief"], pl["id"])
        self.collect(wid, pl["id"], p["id"])
        said, self.pending_marks = [], []
        for o in orders:
            said.append(self.execute(wid, o))
        pl = self.place(p["cell"])
        self.know(wid, f"Day {self.day}. " + self.describe(pl, wid) + " " + " ".join(s for s in said if s),
                  [self.mark_place(pl, wid)] + self.pending_marks, p["id"])
        self.go_home(p)
        self.resupply(p)

    def mark_party(self, b, target=None):
        return dict(kind=W.BAND if b["kind"] == "band" else W.COURIER, num=b["num"], cell=target or b["target"],
                    day=self.day, a=b["men"], b=b["due"],
                    name=self.errand(b))

    @staticmethod
    def errand(b):
        """One word for the clerk's list."""
        if b["kind"] == "courier":
            return "MESSENGER"
        done = {st[0] for st in b["plan"]}
        for v in (R.STORM, R.RAID, R.SETTLE, R.DIG, R.CUT, R.LEARN, R.TEACH, R.HOLD, R.OFFER, R.TRADE, R.TALK, R.DROP):
            if v in done:
                return {R.OFFER: "ENVOY", R.TRADE: "TRADERS", R.TALK: "ENVOY", R.DROP: "CARAVAN", R.DIG: "DIGGERS", R.CUT: "WOODCUTTERS", R.LEARN: "PUPILS", R.TEACH: "TEACHERS", R.HOLD: "GUARD", R.SETTLE: "SETTLERS",
                        R.STORM: "WARBAND", R.RAID: "RAIDERS"}[v]
        return "SCOUT"

    def survey(self, cell, wid):
        """What a pair of eyes sees from one spot. This and the journey below
        are all the geography a warlord ever gets."""
        ring1 = [c for c, _ in g.neighbours(cell)]
        ring2 = {c for k in ring1 for c, _ in g.neighbours(k)}
        near = list({cell, *ring1, *ring2})
        ps = self.q("SELECT * FROM place WHERE id = ANY(%s) ORDER BY id=%s DESC, pop DESC LIMIT 5", near, cell)
        t = self.terrain(cell)
        bits = []
        marks = [self.mark_place(p, wid) if p["id"] == cell else self.glimpse(p, wid)
                 for p in ps if p["id"] == cell or p["owner"] != wid]
        ruin = self.one("SELECT name FROM ruin WHERE cell=%s", cell)
        if ruin:
            bits.append(f"This was {ruin['name']}. It is glass now, and it hums. Some go in for the guns, and the metal.")
        elif not ps or ps[0]["id"] != cell:
            bits.append(f"We stand in {R.TERRAIN[t][0].lower()}. Nobody lives here.")
        for p in ps:
            if p["id"] == cell:
                bits.append(self.describe(p, wid))
            else:
                bits.append(f"{self.way(cell, p['id']).capitalize()}: {p['name']}, " + (
                    "one of ours." if p["owner"] == wid else f"smoke of about {int(round(p['pop'], -1)) or 10} souls."))
        for q in self.q("SELECT * FROM ruin WHERE cell = ANY(%s)", near):
            marks.append(dict(kind=W.RUIN, cell=q["cell"], day=self.day, a=0, b=0, name=q["name"]))
            if q["cell"] != cell:
                bits.append(f"{self.way(cell, q['cell']).capitalize()} the night sky glows. They say it was {q['name']}.")
        for word, kind in (("Water", (R.SEA,)), ("Mountains", (R.MOUNT,)), ("Forest", R.WOODED)):
            dirs = sorted({g.bearing(cell, c) for c in ring1 if self.terrain(c) in kind})
            if t not in kind and dirs:
                bits.append(f"{word} {'on every side' if len(dirs) > 6 else 'to the ' + ', '.join(g.COMPASS[d].lower() for d in dirs)}.")
        for b in self.q("SELECT * FROM party WHERE cell = ANY(%s) AND men>3 AND owner IS DISTINCT FROM %s LIMIT 3", near, wid):
            who = self.warlord(b["owner"])["name"] if b["owner"] else "no banner"
            bits.append(f"{int(round(b['men'], -1)) or 5} men camped nearby under {who}.")
        return " ".join(bits), marks

    def journey(self, p, old=(), known_road=False):
        """The walk, told as a man would tell it: bearings, marches, ground, and
        the towns he passed. `old` is what the warlord already knows; a road
        everybody knows is not described again."""
        path, wid = p["path"][:p["step"] + 1], p["owner"]
        if len(path) < 2:
            return "", []
        ll = [g.latlon(c) for c in path]

        def bend(i, j):             # the point furthest off the straight line, in cells
            (a, b), k = ll[i], math.cos(math.radians(ll[i][0]))
            f = lambda n: (((ll[n][1] - b + 180) % 360 - 180) * k, ll[n][0] - a)
            ex, ey = f(j)
            size = math.hypot(ex, ey) or 1
            off = [(abs(f(n)[0] * ey - f(n)[1] * ex) / size * g.ROWS / 180, n) for n in range(i + 1, j)]
            return max(off, default=(0, 0))
        cuts = [0, len(path) - 1]
        while len(cuts) < 7:
            worst = max(((*bend(a, b),) for a, b in zip(cuts, cuts[1:])), default=(0, 0))
            if worst[0] < 1.2:
                break
            cuts = sorted(cuts + [worst[1]])
        legs = []
        for a, b in zip(cuts, cuts[1:]):
            seen = [self.terrain(c) for c in path[a + 1:b + 1]]
            top = sorted(set(seen), key=lambda t: -seen.count(t))[:2]
            ground = " and ".join(R.TERRAIN[t][0].lower() for t in top if seen.count(t) * 4 >= len(seen))
            legs.append(f"{self.way(path[a], path[b])} over {ground}")
        start = self.where(path[0], wid)
        out = "" if known_road else f"From {start}: " + ", then ".join(legs) + "."
        mark = start if self.place(path[0]) else "where we set out"
        beside = {}
        for i, c in enumerate(path):
            for k in (c, *(n for n, _ in g.neighbours(c))):
                beside.setdefault(k, i)
        ps = [q for q in self.q("SELECT * FROM place WHERE id = ANY(%s)", list(beside)) if q["id"] not in (path[0], path[-1], *old)]
        ps = sorted(ps, key=lambda q: beside[q["id"]])[:8]
        if ps:
            out += " On the way: " + ", ".join(f"{q['name']} ({self.way(path[0], q['id'])} of {mark})" for q in ps) + "."
        return out, [self.glimpse(q, wid) for q in ps if q["owner"] != wid]

    def visited(self, p):
        """The Long Road counts only if the word gets home."""
        w = self.warlord(p["owner"])
        if w["amb_kind"] == R.ROAD and p["cell"] == w["amb_cell"] and p["sent"] >= w["amb_day"]:
            self.tell(p, "", [dict(kind=99)])

    def do_drop(self, p, n):
        """Unload n rations, or everything beyond two days' worth each."""
        wid, pl = p["owner"], self.place(p["cell"])
        spare = int(max(0, p["food"] - p["men"] * R.BACK_LOAD))
        drop = min(n or spare, spare)
        if pl and pl["owner"] == wid:
            self.x("UPDATE place SET food=food+%s WHERE id=%s", drop, pl["id"])
            p["food"] -= drop
            t, m = f"{number(drop, 'rations')} delivered to {pl['name']}.", [self.mark_place(self.place(pl["id"]), wid)]
        elif pl:
            t, m = f"{pl['name']} is not ours. We kept the food.", [self.mark_place(pl, wid)]
        elif drop < 1 or self.terrain(p["cell"]) == R.SEA:
            t, m = "We had nothing left to bury.", []
        else:
            p["food"] -= drop
            self.x("INSERT INTO depot VALUES (%s,%s,%s) ON CONFLICT (cell, owner) DO UPDATE SET food=depot.food+%s",
                   p["cell"], wid, drop, drop)
            d = self.one("SELECT food FROM depot WHERE cell=%s AND owner=%s", p["cell"], wid)
            known = self.one("SELECT name FROM known WHERE warlord=%s AND cell=%s", wid, p["cell"])
            name = known["name"] if known else \
                f"DEPOT {p['num']}" + "ABCDEFGHIJKL"[sum(st[0] == R.DROP for st in p["plan"][:p["pc"]])]
            m = [dict(kind=W.DEPOT, cell=p["cell"], day=self.day, a=round(d["food"]), name=name)]
            t = f"We buried {number(drop, 'rations')} {self.where(p['cell'], wid)}. We call it {name}. It holds {int(d['food'])}."
        self.tell(p, f"Day {self.day}. {t}", m)

    def do_talk(self, p, n):
        wid, pl = p["owner"], self.place(p["cell"])
        w = self.warlord(wid)
        if not pl:
            t, m = "There is no one here to talk to.", []
        elif pl["owner"] == wid:
            t, m = f"{pl['name']} is already yours.", [self.mark_place(pl, wid)]
        elif pl["owner"]:
            o = self.warlord(pl["owner"])
            words = p["letter"] or "(nothing but a mark)"
            seat = self.place(w["seat"])
            # he can tell them the road he came by, so they can write back
            self.send_news(pl["owner"], pl["id"], f"Day {self.day}. A letter from {w['name']}, brought to {pl['name']} from "
                                                  f"{seat['name']}, {self.way(pl['id'], seat['id'])}: \"{words}\"",
                           [dict(self.mark_place(seat, pl["owner"]), a=0, b=0, road=True)])
            t, m = f"{pl['name']} answers to {o['name']}. They took your letter in.", [self.mark_place(pl, wid)]
        else:
            gift = int(min(n, max(0, p["food"] - p["men"])))
            self.x("UPDATE place SET food=food+%s WHERE id=%s", gift, pl["id"])
            p["food"] -= gift
            fame = self.one("SELECT sum(pop) s FROM place WHERE owner=%s", wid)["s"] or 0
            chance = min(.6, gift / max(1, pl["pop"]) * .12) + min(.25, fame / pl["pop"] * .04) \
                - g.days(w["seat"], pl["id"]) * .015
            if pl["food"] < pl["pop"] * 15:
                chance += .25
            if self.rng.random() < chance:
                self.x("UPDATE place SET owner=%s, last_word=%s, belief=%s WHERE id=%s", wid, self.day, p["belief"], pl["id"])
                pl = self.place(pl["id"])
                self.log(f"{pl['name']} joins {w['name']}", wid)
                t = f"{pl['name']} will take your orders. " + self.describe(pl, wid)
            elif chance < .1:
                t = f"{pl['name']} laughed at us."
            else:
                t = f"{pl['name']} {'took the food and ' if gift else ''}said not yet. More bread might do it."
            m = [self.mark_place(pl, wid)]
        self.tell(p, f"Day {self.day}. {t}", m, urgent=bool(pl and pl["owner"] == wid))

    def fight(self, p, pl):
        """Storm a place. Returns True if the attackers carry it. Both sides burn
        cartridges, and the dead leave their guns where they fell: in the town."""
        militia = int(pl["pop"] * .2) + pl["guard"]
        a, d, tough, soft = self.battle(p, pl, militia)
        r = a * self.rng.uniform(.8, 1.25) / (d * self.rng.uniform(.8, 1.25))
        won = r > 1
        dead = int(p["men"] * min(.8, .4 / r if won else .3 / r) * (1 - tough))
        fallen = {k: [v[0] * dead // max(1, p["men"]), v[1] * dead // max(1, p["men"])] for k, v in p["gear"].items()}
        for k, v in fallen.items():
            p["gear"][k] = [p["gear"][k][0] - v[0], p["gear"][k][1] - v[1]]
        self.pool(pl["gear"], fallen)
        kept = .5 if won else .9
        for k in ("arms", *R.KIT[:-1]):                 # and the rest of what they had on them
            left = p[k] * dead // max(1, p["men"])
            p[k] -= left
            self.x(f"UPDATE place SET {k}={k}*%s+%s WHERE id=%s", kept, left, pl["id"])
        p["men"] -= dead
        p["carts"] = min(p["carts"], p["men"])
        self.trim(p)
        self.x("UPDATE place SET pop=pop*%s, guard=%s, gear=%s WHERE id=%s",
               1 - (.12 if won else .08 * min(1, r)) * (1 - soft), 0 if won else int(pl["guard"] * (1 - .5 * min(1, r) * (1 - soft))),
               json.dumps(self.pool(pl["gear"], {})), pl["id"])
        return won

    def do_storm(self, p, n):
        """Win, and the band becomes the garrison: the slip ends there."""
        wid, pl = p["owner"], self.place(p["cell"])
        if not pl:
            return self.tell(p, f"Day {self.day}. There was nothing here to storm.")
        if pl["owner"] == wid:
            return self.garrison(p, pl)
        w, old, before = self.warlord(wid), pl["owner"], p["men"]
        if self.fight(p, pl):
            self.log(f"{w['name']} takes {pl['name']}", wid)
            self.x("UPDATE place SET owner=%s, last_word=%s, belief=%s WHERE id=%s", wid, self.day, p["belief"], pl["id"])
            self.x("DELETE FROM report WHERE at=%s AND warlord<>%s", pl["id"], wid)
            self.absorb(p, pl, guard=True)
            pl = self.place(pl["id"])
            self.hand_over(p, pl, f"Day {self.day}. {pl['name']} is yours. It cost {before - p['men']} men of {before}. "
                           + self.describe(pl, wid))
            if old:
                self.lost_place(old, pl, w["name"])
        else:
            if old:
                self.send_news(old, pl["id"], f"Day {self.day}. {number(before, 'men')} of {w['name']} stormed "
                                              f"{pl['name']}. We threw them back.")
            if p["men"] <= 0:
                return self.gone(p, "died on the walls")
            self.tell(p, f"Day {self.day}. {pl['name']} threw us back. {p['men']} of {before} left. We are coming home.",
                      [self.mark_place(self.place(pl["id"]), wid)], urgent=True)
            p["pc"] = len(p["plan"])                        # nobody finishes a slip after that

    def lost_place(self, wid, pl, to):
        """A place has fallen. If it was the seat, the warlord runs."""
        w = self.warlord(wid)
        self.x("DELETE FROM party WHERE owner=%s AND kind='courier' AND cell=%s AND leg='back'", wid, pl["id"])
        if pl["id"] != w["seat"] or w["party"]:
            near = self.nearest_own(wid, pl["id"])
            if near and g.days(near, pl["id"]) < 6:
                self.send_news(wid, near, f"Day {self.day}. Smoke over {pl['name']}. They say {to} has it.",
                               [self.mark_place(pl, wid)])
            return
        new = self.nearest_own(wid, pl["id"])
        if new:
            self.x("UPDATE warlord SET renown=greatest(0, renown-25) WHERE id=%s", wid)
            self.know(wid, f"Day {self.day}. {pl['name']} fell to {to}. You ran in the night.",
                      [self.mark_place(pl, wid), self.mark_place(self.place(new), wid)])
            self.take_seat(wid, new)
        else:
            self.finish(wid, f"Day {self.day}. {pl['name']} fell to {to}. There is nowhere left to run.",
                        [self.mark_place(pl, wid)])

    def do_raid(self, p, n):
        wid, pl = p["owner"], self.place(p["cell"])
        if not pl or pl["owner"] == wid:
            return self.tell(p, f"Day {self.day}. There was nothing to raid.")
        before = p["men"]
        self.x("UPDATE place SET grudge=grudge||%s WHERE id=%s", wid, pl["id"])
        won = self.fight(p, dict(pl, walls=pl["walls"] / 2, pop=pl["pop"] * .7))
        if p["men"] <= 0:
            return self.gone(p, "died raiding")
        loot = 0
        if won:
            carts = min(pl["carts"] // 2, p["men"] - p["carts"])     # wheel off what you can, and fill it
            p["carts"] += carts
            stolen = min(int(pl["horses"]) // 2, p["men"])
            p["horses"] += stolen
            loot = max(0, min(pl["food"] * .6, self.capacity(p) - p["food"]))
            p["food"] += loot
            sc = min(pl["wood"] * .5, self.haul_room(p, "wood"))
            p["wood"] += sc
            for k in ("arms", *R.KIT):                          # each man takes the best he finds
                was = p[k]
                p[k] += min(pl[k] * .5, self.haul_room(p, k)) if k == "metal" else int(pl[k] // 2)
                self.trim(p)
                self.x(f"UPDATE place SET {k}=greatest(0, {k}-%s) WHERE id=%s", max(0, p[k] - was), pl["id"])
            left = self.place(pl["id"])["gear"]                 # half the guns they can find
            took = {k: [v[0] // 2, v[1] // 2] for k, v in left.items()}
            self.pool(p["gear"], took)
            bags = pl["stores"]                                 # and half of anything else worth having
            for k in sorted(bags):
                n = int(min(bags[k] // 2, self.store_room(p, k)))
                self.mix(p["stores"], {k: n}), self.mix(bags, {k: n}, -1)
            self.x("UPDATE place SET stores=%s WHERE id=%s", json.dumps(bags), pl["id"])
            self.trim(p)
            self.x("UPDATE place SET food=food-%s, wood=wood-%s, carts=carts-%s, horses=horses-%s, gear=%s WHERE id=%s", loot, sc, carts, stolen,
                   json.dumps(self.pool(left, {k: [-v[0], -v[1]] for k, v in took.items()})), pl["id"])
        if pl["owner"]:
            self.send_news(pl["owner"], pl["id"], f"Day {self.day}. Men of {self.warlord(wid)['name']} hit {pl['name']}. "
                                                  f"{int(loot)} rations gone.")
        self.tell(p, f"Day {self.day}. {pl['name']}: " + (
            f"we have {int(loot)} rations and {int(p['wood'])} wood, on {p['carts']} carts, and {number(stolen, 'horses')} of theirs" + (f", {self.list_all(p)}" if self.list_all(p) else "") if won else "they were ready for us")
            + f". {p['men']} of {before} still walking.", [self.mark_place(self.place(pl["id"]), wid)])

    def garrison(self, p, pl, guard=True):
        self.absorb(p, pl, guard)
        self.x("UPDATE place SET last_word=greatest(last_word,%s) WHERE id=%s", p["sent"], pl["id"])
        pl = self.place(pl["id"])
        did = "stand guard at" if guard else "came with you to"
        self.hand_over(p, pl, f"Day {self.day}. {number(p['men'], 'men')} {did} {pl['name']}. " + self.describe(pl, p["owner"]))

    def hand_over(self, p, pl, text):
        """The party ends here. Their satchel goes on to the warlord, if he is
        not the one who just walked in."""
        wid = p["owner"]
        marks = [self.mark_place(pl, wid), dict(kind=W.GONE, num=p["num"])]
        w = self.warlord(wid)
        if w["party"] == p["id"]:
            self.know(wid, text, marks)
            self.take_seat(wid, pl["id"])
        elif pl["id"] == w["seat"] and not w["party"]:
            self.read_mail(wid, "carrier", p["id"])
            self.know(wid, text, marks)
        else:
            self.x("UPDATE report SET at=%s, carrier=NULL WHERE carrier=%s", pl["id"], p["id"])
            self.send_news(wid, pl["id"], text, marks)
        self.x("DELETE FROM party WHERE id=%s", p["id"])
        p["men"] = 0

    def do_board(self, p, n):
        """Take over a ship lying here."""
        here = self.place(p["cell"])
        free = self.ships_at(p["cell"]) if not here or here["owner"] == p["owner"] else []
        if not free:
            return self.tell(p, f"Day {self.day}. There is no ship here for us to take.")
        if p["men"] > R.SHIP_MEN or p["carts"] > R.SHIP_CARTS:
            return self.tell(p, f"Day {self.day}. She will not hold us all: {R.SHIP_MEN} people and {R.SHIP_CARTS} carts at most.")
        p["ship"], p["boat"] = free[0]["id"], 2
        self.x("UPDATE ship SET crew=%s WHERE id=%s", p["id"], p["ship"])
        self.x("UPDATE party SET ship=%s WHERE id=%s", p["ship"], p["id"])
        self.tell(p, f"Day {self.day}. We have the {free[0]['name']}.")

    def do_arm(self, p, n):
        """Hand over everything a town of yours can use, but what they eat, wear and hold.
        On the glass: bury the rounds, for whoever digs next."""
        pl = self.place(p["cell"])
        rounds = {k: v[1] for k, v in p["gear"].items()}
        if not pl and self.bury(p["cell"], rounds):
            for v in p["gear"].values():
                v[1] = 0
            self.pool(p["gear"], {})
            return self.tell(p, f"Day {self.day}. We buried " + ", ".join(f"{n} {R.MAKES[int(k)].capitalize()} rounds" for k, n in sorted(rounds.items()) if n) +
                             f" {self.where(p['cell'], p['owner'])}. Whoever digs there may find them.")
        if not pl or pl["owner"] != p["owner"]:
            return self.tell(p, f"Day {self.day}. This is no place to leave guns. We kept them.")
        what = self.haul(p)
        self.x("UPDATE place SET gear=%s, stores=%s, wood=wood+%s, metal=metal+%s WHERE id=%s", json.dumps(self.pool(pl["gear"], p["gear"])),
               json.dumps(self.mix(pl["stores"], p["stores"])), p["wood"], p["metal"], pl["id"])
        p["gear"], p["stores"], p["wood"], p["metal"] = {}, {}, 0.0, 0.0
        for k, n in self.spares(p).items():
            self.x(f"UPDATE place SET {k}={k}+%s WHERE id=%s", n, pl["id"])
            p[k] -= n
        self.tell(p, f"Day {self.day}. We left {what} at {pl['name']}.")

    def haul(self, p):
        """What they carry, but do not wear or eat."""
        spare = {k: int(n) for k, n in self.spares(p).items()}
        return ", ".join(t for t in (self.list_guns(p["gear"]), *(f"{spare[k]} {m}" for k, m in zip(R.MAKING, R.MADE) if spare[k]), *(f"{int(p[k])} {k}" for k in ("wood", "metal") if p[k] >= 1),
                                     self.list_stores(p["stores"])) if t) or "nothing"

    def scavenging(self, p):
        ruin = self.one("SELECT * FROM ruin WHERE cell=%s", p["cell"])
        if ruin:                                        # the more there were, the more there are to find
            n = p["men"] * R.GUN_FIND * ruin["per100"] / 100
            n = int(n) + (self.rng.random() < n % 1)
            self.pool(p["gear"], {str(ruin["make"]): [n, 0]})
            self.dig_rounds(p, ruin)
            for i, e in enumerate(R.EXTRAS):
                n = p["men"] * e.get("dig", 0)
                self.mix(p["stores"], {str(i): min(int(n) + (self.rng.random() < n % 1), int(self.store_room(p, str(i))))})
            self.trim(p)
            p["metal"] += min(self.haul_room(p, "metal"), p["men"] * R.METAL_FIND * self.rng.uniform(.5, 1.5))

    def dig_rounds(self, p, ruin):
        """Each box left may be found today, by any of them. So a full city
        gives something most days, and the last few boxes take luck."""
        chance, left, found = 1 - (1 - R.ROUNDS_DIG) ** p["men"], ruin["rounds"], {}
        for k, n in left.items():
            boxes = sum(self.rng.random() < chance for _ in range(math.ceil(n / R.ROUNDS_BOX)))
            found[k] = min(n, boxes * R.ROUNDS_BOX)
        if any(found.values()):
            self.pool(p["gear"], {k: [0, n] for k, n in found.items()})
            self.x("UPDATE ruin SET rounds=%s WHERE cell=%s", json.dumps(self.mix(left, found, -1)), ruin["cell"])
            if not left:
                self.log(f"the last rounds under {ruin['name']} are dug up", p["owner"])

    def bury(self, cell, rounds):
        """{make: rounds} left behind. On the glass they lie there until somebody digs them up; anywhere else they are lost."""
        rounds = {k: n for k, n in rounds.items() if n > 0}
        ruin = rounds and self.one("SELECT * FROM ruin WHERE cell=%s", cell)
        if ruin:
            self.x("UPDATE ruin SET rounds=%s WHERE cell=%s", json.dumps(self.mix(ruin["rounds"], rounds)), cell)
        return bool(ruin)

    @staticmethod
    def rounds_on(p):
        """All they have, their merchandise too."""
        out = {k: v[1] for k, v in p["gear"].items()}
        if p["goods"] and p["goods"]["kind"] == R.ROUNDS:
            k = str(p["goods"]["make"])
            out[k] = out.get(k, 0) + int(p["goods"]["n"])
        return out

    def store_room(self, p, i):
        """Room for more of one of the simple resources."""
        free, left = self.stow(p, self.aboard(p))
        w = [(left[f"store {k}"], R.EXTRAS[int(k)]["weight"]) for k in p["stores"]]
        return self.room(free, R.EXTRAS[int(i)]["name"]) + max(0, p["men"] * 3 - sum(n * m for n, m in w)) / R.EXTRAS[int(i)]["weight"]

    def cutting(self, p):
        p["wood"] += min(self.haul_room(p, "wood"), p["men"] * timber(self.terrain, p["cell"]))

    def do_settle(self, p, n):
        wid = p["owner"]
        if self.place(p["cell"]) or p["men"] < R.SETTLE_MIN or self.terrain(p["cell"]) in (R.GLASS, R.SEA):
            return self.tell(p, f"Day {self.day}. We could not settle {self.where(p['cell'], wid)}. "
                                f"It takes {R.SETTLE_MIN} people and empty ground.")
        name = "".join(ch for ch in (p["letter"] or "").upper() if ch.isalnum() or ch in " -")[:14].strip()
        name = name or f"CAMP {p['num']}"
        self.x("INSERT INTO place (id,name,kind,owner,pop,food,wood,arms,horses,last_word,belief,gear,stores,carts,timber,pasture,wagons,feed,bows,shields,medium,heavy,metal) "
               "VALUES (%s,%s,'camp',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", p["cell"], name, wid, p["men"], p["food"],
               p["wood"], p["arms"], p["horses"], self.day, p["belief"],
               json.dumps(p["gear"]), json.dumps(p["stores"]), p["carts"], timber(self.terrain, p["cell"]),
               pasture(self.terrain, p["cell"]), p["wagons"], p["feed"], *(p[k] for k in R.KIT))
        pl = self.place(p["cell"])
        if not pl["timber"]:
            self.x("UPDATE place SET work_farm=8, work_wood=0 WHERE id=%s", pl["id"])
        self.log(f"{name} founded", wid)
        self.hand_over(p, pl, f"Day {self.day}. We raised {name}. " + self.describe(pl, wid))

    # -- trade -------------------------------------------------------------
    @staticmethod
    def say_goods(kind, make, n):
        if kind >= R.TEACHING:
            return R.goods_name(kind) if n else "nothing"
        return f"{int(n)} {R.MAKES[make].capitalize() + ' ' if make else ''}{R.goods_name(kind)}"

    def bargain(self, r, giver):
        """The terms, said to one side or the other."""
        mine = self.say_goods(r["give"], r["give_make"], r["give_n"])
        theirs = self.say_goods(r["want"], r["want_make"], r["want_n"])
        if not giver:
            mine, theirs = theirs, mine
        return f"{mine} for {theirs}, " + (f"every {r['every']} days" if r["every"] else "once")

    def stock(self, pl, kind, make):
        """How much of something a steward would let go."""
        if kind == R.FOOD:
            return int(max(0, pl["food"] - (pl["pop"] + pl["guard"]) * R.KEEP_DAYS))
        if kind >= R.TEACHING:
            return int(self.knows(pl, kind - R.TEACHING))
        if kind in R.COLUMN:
            return int(pl[R.COLUMN[kind]])
        if kind >= R.FIRST_EXTRA:
            return pl["stores"].get(str(kind - R.FIRST_EXTRA), 0)
        return pl["gear"].get(str(make), [0, 0])[kind - R.GUNS]

    def stock_add(self, cell, goods, sign):
        k, n = goods["kind"], int(goods["n"]) * sign
        if k >= R.TEACHING:                             # to teach it is not to forget it
            if n > 0:
                pl = self.place(cell)
                self.gain(pl, self.taught(goods, pl["knows"]), "It came with the caravan.")
            return
        if k in (R.GUNS, R.ROUNDS):
            gear = self.pool(self.place(cell)["gear"], {str(goods["make"]): [n, 0] if k == R.GUNS else [0, n]})
            self.x("UPDATE place SET gear=%s WHERE id=%s", json.dumps(gear), cell)
        elif k >= R.FIRST_EXTRA:
            self.x("UPDATE place SET stores=%s WHERE id=%s", json.dumps(self.mix(self.place(cell)["stores"], {str(k - R.FIRST_EXTRA): n})), cell)
        else:
            self.x(f"UPDATE place SET {R.COLUMN[k]}={R.COLUMN[k]}+%s WHERE id=%s", n, cell)

    def taught(self, goods, knows):
        """One bargain teaches one level, if the teacher has got that far. His own level is the `make` of his teaching."""
        i = goods["kind"] - R.TEACHING
        return R.upto(R.SUBJECTS[i], min(self.level(knows, i) + 1, goods["make"]))

    def wares(self, pl, kind, make, n):
        return dict(kind=kind, make=self.level(pl["knows"], kind - R.TEACHING) if kind >= R.TEACHING else make, n=n)

    def unload(self, p, goods):
        """Stolen goods go in with a band's own things."""
        k, n = goods["kind"], int(goods["n"])
        if k >= R.TEACHING:
            p["lore"] |= self.taught(goods, p["lore"])
            return
        if k in (R.GUNS, R.ROUNDS):
            self.pool(p["gear"], {str(goods["make"]): [n, 0] if k == R.GUNS else [0, n]})
        elif k >= R.FIRST_EXTRA:
            self.mix(p["stores"], {str(k - R.FIRST_EXTRA): n})
        else:
            p[R.COLUMN[k]] += n

    def do_offer(self, p, n):
        """Put a bargain to whoever rules here."""
        wid, pl, home = p["owner"], self.place(p["cell"]), self.place(p["origin"])
        (_, a, give_n), (_, b, want_n) = p["plan"][p["pc"]:p["pc"] + 2]
        if not pl or not pl["owner"] or pl["owner"] == wid:
            return self.tell(p, f"Day {self.day}. There is no other warlord here to bargain with.")
        if not home or home["owner"] != wid:
            return self.tell(p, f"Day {self.day}. We had no town of ours left to trade from.")
        r = self.one("INSERT INTO route (a,a_town,b,b_town,give,give_make,give_n,want,want_make,want_n,every) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *", wid, home["id"], pl["owner"], pl["id"],
                     *W.good(a), give_n, *W.good(b), want_n, a >> 8)
        w = self.warlord(wid)
        said = f' He writes: "{p["letter"]}"' if p["letter"] else ""
        self.send_news(pl["owner"], pl["id"], f"Day {self.day}. {w['name']} offers a bargain. You give {self.bargain(r, False)}. "
                                              f"His caravans would come to {pl['name']} from {home['name']}, "
                                              f"{self.way(pl['id'], home['id'])}.{said} To agree, ACCEPT {r['id']}.",
                       [dict(self.mark_place(home, pl["owner"]), a=0, b=0, road=True), dict(kind=98, route=r["id"])])
        self.tell(p, f"Day {self.day}. We put bargain {r['id']} to {self.warlord(pl['owner'])['name']} at {pl['name']}: "
                     f"{self.bargain(r, True)}. Now we wait for his answer.", [self.mark_place(pl, wid)])

    def deal(self, w, o, away):
        """ACCEPT or END, from the warlord's own hand."""
        wid = w["id"]
        r = self.one("SELECT * FROM route WHERE id=%s AND (a=%s OR b=%s)", o["id"], wid, wid)
        heard = r and (r["a"] == wid or self.one("SELECT 1 FROM report WHERE warlord=%s AND delivered IS NOT NULL AND marks @> %s",
                                                 wid, json.dumps([dict(kind=98, route=r["id"])])))
        if not heard:
            return self.know(wid, f"The clerk knows of no bargain {o['id']}.")
        if o["what"] == W.ACCEPT:
            if r["b"] != wid:
                return self.know(wid, "That was your own offer. It is for him to accept.")
            self.x("UPDATE route SET willing=true WHERE id=%s", r["id"])
            away[("place", None, r["a_town"], r["id"])] = [o]           # his answer has to walk there
            return
        town = r["a_town"] if r["a"] == wid else r["b_town"]
        o["origin"] = town
        if town == w["seat"] and not w["party"]:
            self.know(wid, self.execute(wid, o))
        else:
            away.setdefault(("place", None, town), []).append(o)

    def shake(self, p, pl, rid):
        """The answer reaches the town that made the offer. Now it is a bargain."""
        wid, r = p["owner"], self.one("SELECT * FROM route WHERE id=%s", rid)
        if not pl or pl["owner"] != r["a"]:
            self.know(wid, f"Day {self.day}. {pl['name'] if pl else 'The place'} no longer answers to the man who made that offer.",
                      carrier=p["id"])
        else:
            self.x("UPDATE route SET open=true, next_day=%s WHERE id=%s", self.day + 1, rid)
            self.send_news(r["a"], pl["id"], f"Day {self.day}. {self.warlord(wid)['name']} accepts bargain {rid}. We give "
                                             f"{self.bargain(r, True)}. The first caravan leaves tomorrow.")
            self.know(wid, f"Day {self.day}. They shook hands on bargain {rid} at {pl['name']}. The caravans will come to you.",
                      carrier=p["id"])
        self.go_home(p)

    def caravans(self):
        """Stewards send out what has been agreed."""
        for r in self.q("SELECT * FROM route WHERE open AND next_day<=%s ORDER BY id", self.day):
            pl = self.place(r["a_town"])
            if pl["owner"] != r["a"]:
                self.x("UPDATE route SET open=false WHERE id=%s", r["id"])
                continue
            if r["party"]:
                if self.day <= r["due"] + 5:
                    continue                                    # still out, as far as anyone knows
                lost = r["lost"] + 1
                over = lost >= R.GIVE_UP or not r["every"]
                self.x("UPDATE route SET party=NULL, lost=%s, open=%s WHERE id=%s", lost, not over, r["id"])
                self.send_news(r["a"], pl["id"], f"Day {self.day}. The caravan on bargain {r['id']} has not come back to {pl['name']}. "
                               + ("We will send no more." if over else "We are sending another."))
                if over:
                    continue
            self.send_caravan(r, pl)

    @staticmethod
    def cart_wood(pl, carts):
        """Wood to build what is wanted beyond the carts in the yard."""
        return max(0, carts - pl["carts"]) * R.CART_WOOD

    def send_caravan(self, r, pl):
        n = min(r["give_n"], self.stock(pl, r["give"], r["give_make"]))
        h = self.one("SELECT h FROM known WHERE warlord=%s AND cell=%s", r["a"], r["b_town"])
        path = self.paths.find(pl["id"], r["b_town"], 0) or self.paths.find(pl["id"], r["b_town"], 1)
        fills = lambda kind, n: 0 if R.walks(kind) else n / R.holds("carts", R.resource(kind)) if R.holds("carts", R.resource(kind)) else 1e9
        full = max(fills(r["give"], n), fills(r["want"], r["want_n"] * n / r["give_n"]))         # carts, there or back
        bread = max(1, R.holds("carts", "food"))
        days = self.paths.cost(path, 1) / R.SPEED_CART if path else 0
        # each cart needs a man, and the men must eat out and back
        carts = max(1, math.ceil(min(1e6, (full + 4 * days / bread) / max(.125, 1 - 2 * days / bread))))
        men = carts + 2
        why = "there is no road" if not path or not h else \
            "we have too little to send" if n * 2 < r["give_n"] else \
            "we cannot spare the people" if men > pl["pop"] * .3 else \
            "we have not the wood for carts" if self.cart_wood(pl, carts) > pl["wood"] + (0 if r["give"] != R.WOOD else -n) else ""
        if carts > 200:
            why = "it is more than people can haul"
        if why:
            self.x("UPDATE route SET next_day=%s, open=%s WHERE id=%s", self.day + max(5, r["every"]), bool(r["every"]), r["id"])
            return self.send_news(r["a"], pl["id"], f"Day {self.day}. No caravan left {pl['name']} on bargain {r['id']}: {why}.")
        goods = self.wares(pl, r["give"], r["give_make"], n)
        self.stock_add(pl["id"], goods, -1)
        pl = self.place(pl["id"])
        food = min(pl["food"], men * min(2 * days + 2, R.BACK_LOAD + carts * bread / men))
        p = self.launch(r["a"], "band", pl["id"], r["b_town"], path=path, boat=1, men=men, carts=carts, food=food, route=r["id"],
                        goods=goods, plan=[[R.GO, h["h"], 0], [R.TRADE, 0, 0], [R.RETURN, 0, 0]], belief=pl["belief"] or pl["id"],
                        due=self.day + math.ceil(2.6 * days) + 3)
        self.x("UPDATE place SET pop=pop-%s, food=food-%s, wood=wood-%s, carts=carts-%s WHERE id=%s", men, food, self.cart_wood(pl, carts), min(carts, pl["carts"]), pl["id"])
        self.x("UPDATE route SET party=%s, due=%s, next_day=%s WHERE id=%s", p["id"], p["due"], self.day + max(1, r["every"]), r["id"])
        w = self.warlord(r["a"])
        if pl["id"] == w["seat"] and not w["party"]:
            self.know(r["a"], "", [self.mark_party(p)])

    def do_trade(self, p, n):
        """The caravan is at the other man's gate."""
        r, pl = self.one("SELECT * FROM route WHERE id=%s", p["route"]), self.place(p["cell"])
        if not pl or pl["owner"] != r["b"] or not r["willing"]:
            self.x("UPDATE route SET open=false WHERE id=%s", r["id"])
            return self.tell(p, f"Day {self.day}. {pl['name'] if pl else 'The place'} would not trade with us. Bargain {r['id']} is over.")
        gave, home = p["goods"], self.place(r["a_town"])
        for kind, best, pupil in ((r["give"], gave["make"], pl), (r["want"], self.level(pl["knows"], r["want"] - R.TEACHING) if r["want"] >= R.TEACHING else 0, home)):
            if kind >= R.TEACHING and best and self.level(pupil["knows"], kind - R.TEACHING) >= best:
                self.x("UPDATE route SET open=false WHERE id=%s", r["id"])
                over = f"Day {self.day}. Bargain {r['id']} is over. {pupil['name']} has nothing more to learn from it about {R.SUBJECT[R.SUBJECTS[kind - R.TEACHING]]}, and nothing changed hands."
                self.send_news(r["b"], pl["id"], over)
                return self.tell(p, over)
        got = min(self.stock(pl, r["want"], r["want_make"]), int(r["want_n"] * gave["n"] / r["give_n"]))
        self.stock_add(pl["id"], gave, 1)
        p["goods"] = self.wares(pl, r["want"], r["want_make"], got) if got else None
        if got:
            self.stock_add(pl["id"], p["goods"], -1)
        if not r["every"]:
            self.x("UPDATE route SET open=false WHERE id=%s", r["id"])
        a, b = self.say_goods(**gave), self.say_goods(r["want"], r["want_make"], got)
        short = " It is less than was agreed." if got < int(r["want_n"] * gave["n"] / r["give_n"]) else ""
        self.tell(p, f"Day {self.day}. Bargain {r['id']}: we left {a} at {pl['name']} and are bringing {b}.{short}")
        w = self.warlord(r["b"])
        here = pl["id"] == w["seat"] and not w["party"]
        self.know(r["b"], f"Day {self.day}. Bargain {r['id']}: a caravan brought {a} to {pl['name']} and took {b}.{short}",
                  at=None if here else pl["id"])

    # -- raiders -----------------------------------------------------------
    def raiders(self):
        for pl in self.q("SELECT * FROM place WHERE owner IS NOT NULL"):
            if self.rng.random() > .012:
                continue
            c = pl["id"]
            for _ in range(self.rng.randint(4, 9)):
                c = self.rng.choice([k for k, _ in g.neighbours(c) if self.terrain(k) not in (R.SEA, R.GLASS)] or [c])
            if c != pl["id"] and not self.place(c):
                men = self.rng.randint(8, 45)
                self.launch(None, "raiders", c, pl["id"], men=men, arms=men // 2, food=men * 12.0,
                            gear=seed_guns(self.rng, men, pl["per100"], pl["make"]))

    def raid(self, p):
        pl = self.place(p["cell"])
        if not pl:
            return self.gone(p)
        before = p["men"]
        won = self.fight(p, dict(pl, pop=pl["pop"] * .6))
        loot = int(min(pl["food"] * .3, before * 15)) if won else 0
        self.x("UPDATE place SET food=greatest(0, food-%s) WHERE id=%s", loot, pl["id"])
        if pl["owner"]:
            now = self.place(pl["id"])
            self.send_news(pl["owner"], pl["id"], f"Day {self.day}. {before} raiders came to {pl['name']}. " + (
                f"They took {loot} rations and burned the rest of the day. " if won else "We beat them off. ")
                + self.describe(now, pl["owner"]), [self.mark_place(now, pl["owner"])])
        self.gone(p)

    # -- orders ------------------------------------------------------------
    def execute(self, wid, o):
        """Carry out one order at the place it was addressed to. Returns the
        steward's answer, in words."""
        w, pl = self.warlord(wid), self.place(o["origin"])
        if o["op"] == W.WORK:
            f, h, s, c, b, r = o["work"]
            self.x("UPDATE place SET work_farm=%s, work_feed=%s, work_wood=%s, work_craft=%s, work_build=%s, work_study=%s WHERE id=%s",
                   f, h, s, c, b, r, pl["id"])
            idle = int(pl["pop"] * .06 * (f + h) - R.FARMS.get(R.TERRAIN[self.terrain(pl["id"])][0], 0) * R.FARM_WORKERS)
            return f"{pl['name']} now sets {f} in ten to the fields, {h} to feed, {s} to wood, {c} to arms, {b} to walls, {r} to study." + (
                " But nobody has told them what to study." if r and pl["study"] < 0 else "") + (
                f" There are more hands than the farms can use: {idle} stand idle." if idle > 0 else "") + (
                " But there is no forest within a march of us. They will cut nothing." if s and not pl["timber"] else "")
        if o["op"] == W.STUDY:
            i, before = o["what"], R.BEFORE.get(R.SUBJECTS[o["what"]])
            what = R.SUBJECT[R.SUBJECTS[i]]
            n = self.level(pl["knows"], i) + 1
            if n > R.steps(R.SUBJECTS[i]):
                return f"{pl['name']} knows " + (f"all there is to know about {what}." if n > 2 else f"{what} already.")
            if before and not self.knows(pl, R.SUBJECTS.index(before)):
                return f"{pl['name']} cannot begin on {what} before it knows {R.SUBJECT[before]}."
            self.x("UPDATE place SET study=%s WHERE id=%s", i, pl["id"])
            what = R.called(R.SUBJECTS[i], n)
            left, hands = R.study_days(R.SUBJECTS[i], n) - pl["studied"][i], pl["pop"] * .06 * pl["work_study"]
            return f"{pl['name']} will study {what}. " + (f"It should take them about {math.ceil(left / hands)} days." if hands >= 1 else
                                                          "But nobody is set to study.")
        if o["op"] == W.MAKE:
            what = R.MAKING[o["what"]]
            if what in R.SUBJECTS and not self.knows(pl, R.SUBJECTS.index(what)):
                return f"Nobody at {pl['name']} knows how to make {R.MADE[o['what']]}. They carry on with {R.MADE[pl['making']]}."
            self.x("UPDATE place SET making=%s WHERE id=%s", o["what"], pl["id"])
            want = "wood" if R.WOOD_IN.get(what, 0) > pl["wood"] else "metal" if R.METAL_IN.get(what, 0) > pl["metal"] else ""
            return f"{pl['name']} will make {R.MADE[o['what']]}." + (f" But we have no {want} for it." if want else "") + (
                "" if pl["work_craft"] else " But nobody is set to work at arms.")
        if o["op"] == W.DEAL:
            r = self.one("SELECT * FROM route WHERE id=%s", o["id"])
            side = "open" if r["a"] == wid and pl["id"] == r["a_town"] else "willing"
            self.x(f"UPDATE route SET {side}=false WHERE id=%s", r["id"])
            return f"{pl['name']} will trade no more on bargain {r['id']}."
        plan, men, boat = o["steps"], max(1, o["men"]), int(bool(o["flags"] & W.F_BOAT))
        fighters = any(st[0] in (R.STORM, R.RAID, R.HOLD) for st in plan)
        from_guard = min(pl["guard"], men) if fighters else 0
        if men - from_guard > pl["pop"] * .5:
            return f"{pl['name']} cannot spare {men} people."
        lead, ship = bool(o["flags"] & W.F_LEAD), None
        if lead and (pl["id"] != w["seat"] or w["party"]):
            return "You can only ride out from where you are."
        if o["flags"] & W.F_SHIP:
            free = self.ships_at(pl["id"])
            if not free:
                return f"There is no ship at {pl['name']}."
            if men > R.SHIP_MEN or o["carts"] + 3 * o["wagons"] > R.SHIP_CARTS:
                return f"The {free[0]['name']} holds {R.SHIP_MEN} people and {R.SHIP_CARTS} carts, and a wagon is three carts. Nobody moved."
            ship, boat = free[0]["id"], 2
        verb, a, n = plan[0]
        if verb not in (R.GO, R.HEAD):
            return "The slip must begin with GO or HEAD. Nobody moved."
        path, why, halted = self.plot(wid, pl["id"], verb, a, n, boat, ship)
        if path and len(path) < 2:                      # GO to where they already stand
            if len(plan) < 2 or plan[1][0] not in (R.GO, R.HEAD):
                return "They are already there. Nobody moved."
            plan = plan[1:]
            path, why, halted = self.plot(wid, pl["id"], *plan[0], boat, ship)
        if not path:
            return why + " Nobody left."
        rafts = men * R.RAFT_WOOD if boat == 1 else 0
        if rafts > pl["wood"]:
            return f"Rafts for {men} take {rafts} wood, and {pl['name']} has {int(pl['wood'])}. Nobody left."
        wagons = min(o["wagons"], men, int(pl["horses"]) // R.WAGON_TEAM, pl["wagons"] + (int((pl["wood"] - rafts) // R.WAGON_WOOD) if self.knows(pl, R.SUBJECTS.index("wagons")) else 0))
        spent = rafts + max(0, wagons - pl["wagons"]) * R.WAGON_WOOD
        carts = min(o["carts"], men - wagons, pl["carts"] + int((pl["wood"] - spent) // R.CART_WOOD))
        spent += self.cart_wood(pl, carts)
        kit = dict(men=men, **{k: min(o[k], int(pl[k])) for k in ("arms", *R.KIT[:-1])})
        kit.pop("men")
        mounted = bool(o["flags"] & W.F_HORSE and pl["horses"] >= self.to_ride(men, wagons) and not carts)
        horses = self.to_ride(men, wagons) if mounted else wagons * R.WAGON_TEAM
        fed = min(horses * R.HORSE_EATS * R.HORSE_BAG, pl["feed"])
        gear, note = self.issue(pl, o, men, carts, wagons)
        q = dict(kit, men=men, carts=carts, wagons=wagons, horses=horses, gear=gear, stores={}, feed=fed, food=0, wood=0, metal=0, cell=pl["id"])
        self.trim(q)                                    # q: the party as it is loaded, in the yard
        kit = {k: q[k] for k in kit}
        for k, name in zip(R.MAKING, R.MADE):
            if kit[k] < o[k]:
                note += f" Only {kit[k]} {name}: " + ("there are no more." if kit[k] == int(pl[k]) else
                                                      "a man holds one weapon and wears one suit of armour, and there is no room for the rest.")
        if wagons < o["wagons"]:
            note += f" Only {wagons} wagons: " + (
                "each needs somebody to drive it." if wagons == men else f"each needs {R.WAGON_TEAM} horses." if wagons == int(pl["horses"]) // R.WAGON_TEAM
                else "we have not the wood to build more." if self.knows(pl, R.SUBJECTS.index("wagons")) else "nobody here knows how to build one.")
        if carts < o["carts"]:
            note += f" Only {carts} carts: " + ("a cart needs somebody to push it." if carts == men - wagons else "we have not the wood to build more.")
        bags = q["stores"]
        for i, n in sorted(o["stores"].items()):
            e, have = R.EXTRAS[int(i)], pl["stores"].get(i, 0)
            got = int(min(n, have, self.store_room(q, i)))
            self.mix(bags, {i: got})
            if got < n:
                note += f" They took only {got} {e['name']}: " + ("it is all there was." if got == have else "it is all they could carry.")
        wheels = self.room(self.stow(q)[0], "food")
        extra = min(o["cargo"], wheels + men * (R.BACK_MAX - R.BACK_LOAD))      # wheels first, then backs
        food = q["food"] = min(pl["food"], men * R.BACK_LOAD + extra)
        pack = R.BACK_LOAD + math.ceil(max(0, extra - wheels) / men)
        feed = min(o["feed"], pl["feed"] - fed, self.room(self.stow(q, self.aboard(q))[0], "feed"))
        q["feed"] += feed
        if feed < o["feed"]:
            note += f" They took only {int(feed)} spare feed: " + ("it is all there was." if feed == pl["feed"] - fed else "it is all the wheels would hold.")
        metal = q["metal"] = min(o["metal"], pl["metal"], self.haul_room(q, "metal"))
        if metal < o["metal"]:
            note += f" They took only {int(metal)} metal: " + ("it is all there was." if metal == pl["metal"] else "it is all they could carry.")
        wood = min(o["wood"], pl["wood"] - spent, self.haul_room(q, "wood"))
        if wood < o["wood"]:
            note += f" They took only {int(wood)} wood: " + ("it is all there was." if wood == pl["wood"] - spent else "it is all they could carry.")
        lore = 0
        for v, a, _ in plan:
            if v == R.TEACH and self.knows(pl, a):
                lore |= R.upto(R.SUBJECTS[a], self.level(pl["knows"], a))
            elif v == R.TEACH:
                note += f" Nobody at {pl['name']} knows {R.SUBJECT[R.SUBJECTS[a]]}, so they have nothing to teach."
        belief = pl["belief"] or w["seat"]
        if lead:                                        # he tells his steward where he may be found
            belief = pl["id"]
            goes = [self.cell_of(wid, st[1]) for st in plan if st[0] == R.GO]
            if goes and plan[-1][0] != R.RETURN:
                own = self.one("SELECT 1 FROM known WHERE warlord=%s AND cell=%s AND ours", wid, goes[-1])
                belief = goes[-1] if own else belief
        due = self.guess(wid, pl["id"], plan, dict(men=men, carts=carts, mounted=mounted, food=food, ship=ship, gear=gear, stores=bags, wood=wood, horses=horses, wagons=wagons, feed=fed + feed, metal=metal, **kit))
        p = self.launch(wid, "band", pl["id"], path[-1], path=path, halted=halted, boat=boat, plan=plan, men=men,
                        carts=carts, food=food, wood=wood, mounted=mounted, horses=horses, wagons=wagons, feed=fed + feed, metal=metal, lore=lore, **kit, letter=o["text"] or None, due=due,
                        gear=gear, stores=bags, ship=ship, belief=belief, pack=pack)
        self.x("UPDATE place SET pop=pop-%s, guard=guard-%s, arms=arms-%s, food=food-%s, wood=wood-%s, carts=carts-%s, wagons=wagons-%s, feed=feed-%s, horses=horses-%s "
               "WHERE id=%s", men - from_guard, from_guard, kit["arms"], food, spent + wood, min(carts, pl["carts"]),
               min(wagons, pl["wagons"]), fed + feed, horses, pl["id"])
        self.x("UPDATE place SET bows=bows-%s, shields=shields-%s, medium=medium-%s, heavy=heavy-%s, metal=metal-%s WHERE id=%s",
               *(kit[k] for k in R.KIT[:-1]), metal, pl["id"])
        self.x("UPDATE place SET gear=%s, stores=%s WHERE id=%s",
               json.dumps(self.pool(pl["gear"], {k: [-v[0], -v[1]] for k, v in gear.items()})), json.dumps(self.mix(pl["stores"], bags, -1)), pl["id"])
        if ship:
            self.x("UPDATE ship SET crew=%s WHERE id=%s", p["id"], ship)
            note += f" They have the {free[0]['name']}."
        if gear or bags:
            note += f" They carry {self.list_all(dict(gear=gear, stores=bags))}."
        if any(kit.values()):
            note += " They have " + ", ".join(f"{kit[k]} {m}" for k, m in zip(R.MAKING, R.MADE) if kit[k]) + "."
        if metal >= 1:
            note += f" They carry {int(metal)} metal."
        if wood >= 1:
            note += f" They carry {int(wood)} wood."
        if lead:
            self.x("UPDATE warlord SET party=%s, rally=%s WHERE id=%s", p["id"], belief, wid)
            self.x("UPDATE place SET belief=%s WHERE id=%s", belief, pl["id"])
            note += f" You ride with them. BAND {p['num']} is how you give orders on the road."
        if o["flags"] & W.F_HORSE and not mounted:
            note += " They walk: nobody rides and pushes a cart." if carts else \
                f" That takes {self.to_ride(men, wagons)} horses and we have {int(pl['horses'])}, so they walk" + (" beside the wagons." if wagons else ".")
        if horses:
            note += f" {number(horses, 'horses')} {'goes' if horses == 1 else 'go'} with them, and feed for {int((fed + feed) / horses / R.HORSE_EATS)} days."
        if pack > R.BACK_LOAD:
            note += f" {'Each' if men > 1 else 'He'} has {pack} days' food on {'the' if men > 1 else 'his'} back and will be slow until it is eaten."
        if food < men * R.BACK_LOAD + o["cargo"]:
            note += f" They could take only {int(food)} rations: " + \
                ("the store is bare." if food == pl["food"] else f"{R.BACK_MAX} days' food is all a back will bear.")
        ends = plan[-1][0]
        word = "word" if ends in (R.STORM, R.SETTLE, R.HOLD) else "them" if men > 1 else "him"
        text = (f"{self.errand(p).capitalize()} {p['num']} left {pl['name']}, {number(men, 'men') if men > 1 else 'one man'} with "
                f"{number(food, 'rations')}. Look for {word} about day {due}.{note}")
        m = dict(self.mark_party(p), cell=self.cell_of(wid, plan[0][1]) if plan[0][0] == R.GO else pl["id"])
        if pl["id"] == w["seat"] and not w["party"]:
            self.know(wid, "", [m])
        else:
            self.pending_marks.append(m)
        return text

    def issue(self, pl, o, men, carts, wagons=0):
        """Hand out guns and cartridges. Returns (gear, what to say)."""
        want = {k: list(v) for k, v in o["iron"].items() if v != [0, 0]}
        if not want:
            return {}, ""
        have = pl["gear"]
        if "0" in want:                                 # he does not mind which make: the one we can best use
            g_, r = want.pop("0")
            k = max(have, key=lambda k: (min(have[k][0], have[k][1] // R.ROUNDS_A_FIGHT), have[k][0]), default="1")
            v = want.setdefault(k, [0, 0])
            want[k] = [v[0] + g_, v[1] + r]
        could = {k: [min(n, m) for n, m in zip(v, have.get(k, [0, 0]))] for k, v in want.items()}
        self.trim(crew := dict(men=men, carts=carts, wagons=wagons, gear={k: list(v) for k, v in could.items()}, cell=pl["id"]))
        got, note = crew["gear"], ""
        if any(got.get(k, [0, 0]) != v for k, v in want.items()):
            note = " That is fewer guns or rounds than you asked for: " + (
                "it is all they could carry." if any(got.get(k, [0, 0]) != v for k, v in could.items())
                else f"there were no more of that make at {pl['name']}.")
        return got, note

    def guess(self, wid, at, plan, p):
        """When the clerk expects them, worked out from the slip alone. It must
        not lean on what only the server knows about unwalked ground."""
        home, pace, road, idle = at, 3 / 10 if p.get("ship") else 10 / self.speed(p), 0.0, 0
        ours = (self.place(home) or dict(knows=0))["knows"]                  # his own town's know-how he may count on
        for verb, a, n in plan:
            if verb == R.RETURN:
                break
            if verb == R.GO:
                c = self.cell_of(wid, a)
                if c:
                    road += g.days(at, c) * 1.3 * pace
                    at = c
            elif verb == R.HEAD:
                n = max(1, min(n, 120))
                road += n
                at = (g.march(at, a - 1, math.ceil(n / pace)) or [at])[-1]
            elif verb in (R.LEARN, R.TEACH):
                n = min(R.steps(R.SUBJECTS[a]), self.level(ours, a) + (verb == R.LEARN)) or 1
                idle += self.lesson_days(a, p["men"], n)
                ours |= R.upto(R.SUBJECTS[a], n) if verb == R.LEARN else 0
            elif verb in (R.WAIT, R.HOLD, R.DIG, R.CUT):
                idle += max(1, min(n, 120))
        road += g.days(at, home) * 1.3 * pace
        fed = p["food"] / p["men"]
        return self.day + math.ceil(road + idle + max(0, road + idle - fed) * .7) + 1

    def redirect(self, b, o):
        """A band in the field gets a new slip."""
        b.update(plan=o["steps"], pc=0, leg="out")
        if self.leads(b):                               # tell the messengers he sends where to look for him next
            goes = [self.cell_of(b["owner"], st[1]) for st in b["plan"] if st[0] == R.GO]
            if goes and b["plan"][-1][0] != R.RETURN and \
                    self.one("SELECT 1 FROM known WHERE warlord=%s AND cell=%s AND ours", b["owner"], goes[-1]):
                b["belief"] = goes[-1]
                self.x("UPDATE warlord SET rally=%s WHERE id=%s", goes[-1], b["owner"])
        b["due"] = self.guess(b["owner"], b["cell"], b["plan"], b)
        self.next_step(b)

    def ambition(self, w, o):
        wid, k, n, t = w["id"], o["kind"], o["n"], None
        if k in (R.ROAD, R.THRONE):                 # any name out of the old world will do
            hits = self.q("SELECT id cell, name FROM place WHERE name=%s UNION SELECT cell, name FROM ruin WHERE name=%s",
                          *[o["name"].upper().strip()] * 2)
            if not hits:
                return self.know(wid, f"Nobody here has ever heard of {o['name'] or 'such a place'}.")
            hit = min(hits, key=lambda h: g.days(w["seat"], h["cell"]))
            t = hit["cell"]
        have = self.one("SELECT count(*) c, coalesce(sum(pop),0) s FROM place WHERE owner=%s", wid)
        prize = 0
        if k == R.BREAD and n >= have["s"] * 1.25:
            prize = int((n - have["s"]) / 10)
            say = f"to feed {n} souls, with twenty days in store"
        elif k == R.CROWN and n > have["c"]:
            prize = min(5000, 15 * sum(range(have["c"], min(n, 3000))))
            say = f"to hold {n} places"
        elif t:
            d = g.days(w["seat"], t)
            if d >= 5 and (k == R.ROAD or self.place(t)):
                prize = int(d * (5 if k == R.ROAD else 12))
                say = f"to send a man to {hit['name']} and have him come home" if k == R.ROAD \
                    else f"to rule {hit['name']}"
        if not prize:
            return self.know(wid, "That is no ambition. Reach further.")
        lost = 20 if w["amb_kind"] else 0
        self.x("UPDATE warlord SET amb_kind=%s, amb_n=%s, amb_cell=%s, amb_prize=%s, amb_day=%s, renown=greatest(0,renown-%s) "
               "WHERE id=%s", k, min(n, 65535), t if k in (R.ROAD, R.THRONE) else None, prize, self.day, lost, wid)
        self.know(wid, f"Your ambition is {say}. It is worth {prize} renown." +
                  (f" The old people say {hit['name']} lies {g.COMPASS[g.bearing(w['seat'], t)].lower()}." if t else "") +
                  (" Men noticed you gave up the last one." if lost else ""),
                  [dict(kind=W.FREE, cell=t, day=self.day, a=0, b=0, name=hit["name"])] if t else [])

    def progress(self, w):
        """How far along, on the same scale as amb_n."""
        k, wid = w["amb_kind"], w["id"]
        if k == R.BREAD:
            return int(self.one("SELECT coalesce(sum(pop),0) s FROM place WHERE owner=%s AND food >= 20*pop", wid)["s"])
        if k == R.CROWN:
            return self.one("SELECT count(*) c FROM place WHERE owner=%s", wid)["c"]
        if k == R.ROAD:
            return int(bool(self.one("SELECT 1 FROM report WHERE warlord=%s AND delivered>=%s AND marks @> '[{\"kind\":99}]'",
                                     wid, w["amb_day"])))
        if k == R.THRONE:
            return self.one("SELECT count(*) c FROM place WHERE owner=%s AND id=%s", wid, w["amb_cell"])["c"]
        return 0

    def ambitions(self):
        for w in self.q("SELECT * FROM warlord WHERE alive AND amb_kind>0"):
            if self.progress(w) >= (w["amb_n"] if w["amb_kind"] in (R.BREAD, R.CROWN) else 1):
                self.x("UPDATE warlord SET renown=renown+%s, amb_kind=0, amb_n=0, amb_cell=NULL WHERE id=%s",
                       w["amb_prize"], w["id"])
                self.log(f"{w['name']} achieves {R.AMBITIONS[w['amb_kind']]}", w["id"])
                self.know(w["id"], f"Day {self.day}. It is done, and people are saying your name. "
                                   f"{w['amb_prize']} renown. What next?")

    def take_orders(self):
        """Break open the day's mail. Orders for the seat are obeyed at once;
        anything else goes in somebody's satchel, one man per destination."""
        for row in self.q("SELECT * FROM orders WHERE done_day IS NULL ORDER BY warlord, seq"):
            w = self.warlord(row["warlord"])
            self.x("UPDATE orders SET done_day=%s WHERE id=%s", self.day, row["id"])
            if not w["alive"]:
                continue
            wid, away = w["id"], {}
            for o in row["body"]:
                if "origin" in o:
                    o["origin"] = self.cell_of(wid, o["origin"])
                self.pending_marks = []
                if o["op"] == W.AMBITION:
                    self.ambition(self.warlord(wid), o)
                elif o["op"] == W.DEAL:
                    self.deal(w, o, away)
                elif o["op"] == W.SPREAD:
                    self.spread(wid, self.packed([o]))
                elif o["op"] == W.RECALL and w["party"] and o["num"] == self.party(w["party"])["num"]:
                    b = self.party(w["party"])
                    self.redirect(b, o)
                    if b["men"] > 0:
                        self.save(b)
                    self.know(wid, "They turn where you point.")
                    w = self.warlord(wid)
                elif o["op"] == W.RECALL:
                    b = self.one("SELECT * FROM party WHERE owner=%s AND num=%s AND kind='band'", wid, o["num"])
                    e = self.one("SELECT * FROM expected WHERE warlord=%s AND num=%s", wid, o["num"])
                    if b:
                        away.setdefault(("band", b["id"], b["cell"]), []).append(o)
                    elif e:                             # dead, but the seat does not know that
                        away.setdefault(("band", -1, e["cell"]), []).append(o)
                    else:   # he can only be told what the seat could know
                        self.know(wid, f"Nobody here knows where band {o['num']} is.")
                else:
                    pl = self.place(o["origin"])
                    known = pl and self.one("SELECT 1 FROM known WHERE warlord=%s AND cell=%s AND ours", wid, pl["id"])
                    if not pl:
                        self.know(wid, "Only a town can send people out or set hands to work. On the road you have only the "
                                       "band you ride with.")
                    elif pl["id"] == w["seat"] and not w["party"]:
                        self.know(wid, self.execute(wid, o))
                        w = self.warlord(wid)
                    elif known:
                        away.setdefault(("place", None, pl["id"]), []).append(o)
                    else:
                        self.know(wid, "One order was for a place that has never been yours. The clerk burned it.")
            for (what, pid, cell, *_), os_ in away.items():
                ride = any(o["flags"] & W.F_RIDER for o in os_)
                c = self.dispatch(w, cell, rider=ride, orders=os_, target_party=pid, pack=self.packed(os_))
                if c:
                    where = self.where(cell, wid) if what == "place" else f"band {os_[0]['num']}"
                    m = self.mark_party(c)
                    if what != "place":
                        m["cell"] = w["seat"]           # do not give away where the band is
                    self.know(wid, f"A {'rider' if c['mounted'] else 'messenger'} left with your word for {where}. "
                                   f"Look for him about day {c['due']}.", [m])
                else:
                    self.know(wid, "There was no one to carry your word, or no way to get there.")

    @staticmethod
    def packed(os_):
        return R.BACK_LOAD + max(o["flags"] >> W.PACK_SHIFT for o in os_)

    def party(self, pid):
        return self.one("SELECT * FROM party WHERE id=%s", pid)

    def dispatch(self, w, cell, rider=False, **kw):
        """The warlord sends a man, from his seat or from the roadside."""
        if not w["party"]:
            return self.courier(w["id"], w["seat"], cell, rider=rider, belief=w["seat"], **kw)
        b = self.party(w["party"])
        c = self.runner(b, cell, belief=w["rally"] or w["seat"], **kw)
        self.save(b)
        return c

    def spread(self, wid, pack=R.BACK_LOAD):
        """Tell every town and band where he is to be found."""
        w, sent = self.warlord(wid), 0
        here = self.party(w["party"])["cell"] if w["party"] else w["seat"]
        for k in self.q("SELECT cell FROM known WHERE warlord=%s AND ours AND cell<>%s ORDER BY h", wid, here):
            c = self.dispatch(self.warlord(wid), k["cell"], orders=[], pack=pack)
            if c:
                sent += 1
                self.know(wid, "", [self.mark_party(c)])
        for e in self.q("SELECT * FROM expected WHERE warlord=%s AND name<>'MESSENGER' ORDER BY num", wid):
            b = self.one("SELECT * FROM party WHERE owner=%s AND num=%s AND kind='band'", wid, e["num"])
            if b and b["id"] == w["party"]:
                continue
            c = self.dispatch(self.warlord(wid), b["cell"] if b else e["cell"], orders=[], target_party=b["id"] if b else -1, pack=pack)
            if c:
                sent += 1
                self.know(wid, "", [dict(self.mark_party(c), cell=w["seat"])])
        at = self.where(w["rally"] or w["seat"], wid)
        self.know(wid, f"{number(sent, 'messengers')} left to say you can be found at {at}." if sent else
                  "There was nobody to tell, or nobody to send.")

    # -- the turn ----------------------------------------------------------
    def turn(self):
        """One day. Call inside a transaction."""
        self.day += 1
        self.rng = random.Random(f"{self.seed}/{self.day}")
        self.x("UPDATE meta SET v=%s WHERE k='day'", str(self.day))
        self.moving = False
        self.take_orders()
        self.db.execute(ECONOMY, economy_numbers(self.day))
        self.scholars()
        self.x("UPDATE place SET last_word=%s WHERE id IN (SELECT seat FROM warlord WHERE alive AND party IS NULL)", self.day)
        self.x("UPDATE depot SET food=food*0.99")
        self.x("DELETE FROM depot WHERE food<1")
        self.loyalty()
        self.raiders()
        self.caravans()
        self.moving = True
        for r in self.q("SELECT id FROM party ORDER BY id"):
            p = self.one("SELECT * FROM party WHERE id=%s", r["id"])
            if not p:
                continue
            if p["target_party"] and p["leg"] == "out":         # chase a moving band
                b = self.one("SELECT cell FROM party WHERE id=%s", p["target_party"])
                if b and b["cell"] != p["target"]:
                    self.reroute(p, b["cell"], "out")
            if p["leg"] == "hold":
                self.travel(p)
                if p["men"] > 0:
                    if p["plan"][p["pc"]][0] == R.DIG:
                        self.scavenging(p)
                    elif p["plan"][p["pc"]][0] == R.CUT:
                        self.cutting(p)
                    if self.day >= p["until_day"]:
                        self.hold_ends(p)
            else:
                self.travel(p)
            if p["men"] > 0:
                self.save(p)
        self.empty_places()
        self.ambitions()
        self.watch_the_road()

    def watch_the_road(self):
        """Keep the clerk's list of who is due home."""
        for r in self.q("SELECT warlord, marks FROM report WHERE delivered=%s ORDER BY seen, id", self.day):
            for m in r["marks"]:
                if m["kind"] in (W.BAND, W.COURIER):
                    self.x("INSERT INTO expected VALUES (%s,%s,%s,%s,%s) ON CONFLICT (warlord,num) DO UPDATE "
                           "SET due=excluded.due, cell=excluded.cell, name=excluded.name",
                           r["warlord"], m["num"], m["b"], m["cell"], m["name"])
        for r in self.q("SELECT warlord, marks FROM report WHERE delivered=%s", self.day):
            for m in r["marks"]:
                if m["kind"] == W.GONE:
                    self.x("DELETE FROM expected WHERE warlord=%s AND num=%s", r["warlord"], m["num"])
        for e in self.q("SELECT * FROM expected WHERE due+5=%s", self.day):
            self.know(e["warlord"], f"No sign of {e['name'].lower()} {e['num']}. They were due on day {e['due']}.")
        for e in self.q("DELETE FROM expected WHERE due+40<%s RETURNING *", self.day):
            self.know(e["warlord"], f"The clerk has struck {e['name'].lower()} {e['num']} from the list.",
                      [dict(kind=W.GONE, num=e["num"])])

    def loyalty(self):
        for pl in self.q("SELECT p.* FROM place p JOIN warlord w ON w.id=p.owner WHERE (p.id<>w.seat OR w.party IS NOT NULL) AND "
                         "p.last_word IN (%s,%s)", self.day - R.GRUMBLE_AT, self.day - R.BREAK_AT):
            if self.day - pl["last_word"] == R.GRUMBLE_AT:
                self.send_news(pl["owner"], pl["id"], f"Day {self.day}. No word from you in {R.GRUMBLE_AT} days. Some here ask if "
                                                      f"you are dead. " + self.describe(pl, pl["owner"]),
                               [self.mark_place(pl, pl["owner"])])
            else:
                self.x("UPDATE place SET owner=NULL WHERE id=%s", pl["id"])
                self.log(f"{pl['name']} breaks away", pl["owner"])
                free = dict(pl, owner=None)
                self.send_news(pl["owner"], pl["id"], f"Day {self.day}. {pl['name']} has stopped waiting for you. They answer "
                                                      f"to no one now. I am the last who will walk to you.",
                               [self.mark_place(free, pl["owner"])])

    def empty_places(self):
        for pl in self.q("SELECT * FROM place WHERE owner IS NOT NULL AND pop<5"):
            self.x("UPDATE place SET owner=NULL, pop=greatest(pop,5) WHERE id=%s", pl["id"])
            self.lost_place(pl["owner"], dict(pl, owner=None), "hunger")

    # -- joining -----------------------------------------------------------
    def playtest(self):
        """None in a normal world. While testing, the town to gather round, or ''."""
        r = self.one("SELECT v FROM meta WHERE k='playtest'")
        return r and r["v"]

    def beside(self, taken, spots):
        """A town a few days' walk from the others, keeping the whole group tight."""
        low, high = R.PLAYTEST_APART
        for reach in (high, high * 2):
            near = [(sum(g.days(s, t) for t in taken), s) for s in spots
                    if taken and low <= min(g.days(s, t) for t in taken) <= reach]
            for _, s in sorted(near):
                t = min(taken, key=lambda t: g.days(s, t))
                path = self.paths.find(s, t, 0)                 # and a road there, not a strait
                if path and self.paths.cost(path) <= reach * 20:
                    return s
        return None

    def enrol(self, name, email, near=None):
        """Seat a new warlord. Returns the warlord row."""
        name = "".join(c for c in name.upper() if c.isalnum() or c in " .'-").strip()[:16] or "NOBODY"
        taken = [r["seat"] for r in self.q("SELECT seat FROM warlord WHERE alive")]
        spots = self.q("SELECT p.id, p.name FROM place p JOIN cell c USING (id) WHERE owner IS NULL AND kind='town' "
                       "AND p.timber>0 AND c.terrain IN (1,2,3,5) AND abs(c.lat)<58 ORDER BY p.id")
        ids = {r["id"] for r in self.q("SELECT id FROM place")}

        def neighbours(cell):
            ring = {cell}
            for _ in range(5):
                ring |= {k for c in ring for k, _d in g.neighbours(c) if self.terrain(k) != R.SEA}
            return len(ring & ids) - 1
        rng = random.Random(f"{self.seed}/{email}/{self.day}")
        far = lambda c, lim: all(g.days(c, t) >= lim for t in taken)
        pick, test = None, self.playtest()
        if test is not None:
            pick = self.beside(taken, [s["id"] for s in spots])
            near = near if pick is None and not test else test      # NEAR counts only for the first in
        if near and pick is None:
            near = near.upper().strip()
            hits = self.q("SELECT id FROM place WHERE name=%s ORDER BY pop DESC", near) or \
                self.q("SELECT cell id FROM ruin WHERE name=%s", near) or \
                self.q("SELECT id FROM place WHERE name LIKE %s ORDER BY pop DESC", near.replace("%", "") + "%")
            if hits:
                order = sorted(spots, key=lambda s: g.days(s["id"], hits[0]["id"]))
                pick = next((s["id"] for s in order if far(s["id"], 8)), None)
        if pick is None:
            # within a season's reach of somebody, but not on their doorstep
            pool = [s["id"] for s in spots if far(s["id"], 12) and
                    (not taken or min(g.days(s["id"], t) for t in taken) <= 40)] or [s["id"] for s in spots]
            rng.shuffle(pool)
            pick = max(pool[:60], key=neighbours)
        key = secrets.token_bytes(16)
        wid = self.one("INSERT INTO warlord (name,email,key,seat,joined,last_order_day) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
                       name, email, key, pick, self.day, self.day)["id"]
        key = (wid & 0xFFFF).to_bytes(2, "little") + key[2:]
        s = R.START
        self.x("UPDATE warlord SET key=%s WHERE id=%s", key, wid)
        old = self.place(pick)
        gear = self.pool(seed_guns(rng, max(0, s["pop"] - old["pop"]), old["per100"], old["make"]), old["gear"])
        self.x("UPDATE place SET belief=id, gear=%s, owner=%s, pop=%s, food=%s, wood=greatest(wood,%s), carts=greatest(carts,%s), arms=%s, bows=greatest(bows,%s), shields=greatest(shields,%s), horses=%s, feed=%s, walls=greatest(walls,%s), "
               "last_word=%s WHERE id=%s", json.dumps(gear), wid, s["pop"], s["food"], s["wood"], s["carts"], s["arms"], s["bows"], s["shields"], s["horses"], s["feed"], s["walls"], self.day, pick)
        pl = self.place(pick)
        ring = {pick}
        for _ in range(4):
            ring |= {k for c in ring for k, _d in g.neighbours(c)}
        around = self.q("SELECT * FROM place WHERE id = ANY(%s) AND id<>%s", list(ring), pick)
        around = sorted(around, key=lambda r: g.days(r["id"], pick))[:3]
        banner = ""
        if test is not None and taken:                          # testers should find each other without weeks of scouting
            rival = self.place(min(taken, key=lambda t: g.days(t, pick)))
            around = [a for a in around if a["id"] != rival["id"]][:2] + [rival]
            banner = f" They say {self.warlord(rival['owner'])['name']} has raised a banner at {rival['name']}." if rival["owner"] else ""
        self.log(f"{name} rises at {pl['name']}", wid)
        self.know(wid, f"Day {self.day}. {pl['name']} is yours, {name}. The wires are dead and the maps burned with the rest. "
                       f"A man walks a march a day on open ground and carries two days' food. Everything else follows from that."
                  + (" Old people remember " + ", ".join(f"{a['name']}, somewhere {g.COMPASS[g.bearing(pick, a['id'])].lower()}"
                                                         for a in around) + "." if around else "") + banner,
                  [self.mark_place(pl, wid)] + [dict(self.mark_place(a, wid), a=0, b=0) for a in around])
        return self.warlord(wid)

    def books(self, w, seat, rank, of):
        """The seat's books as the warlord will see them. The C64 shows this
        and understands none of it, so anything may be added here."""
        eat = max(1, seat["pop"] + seat["guard"])
        days = int(seat["food"] / eat)
        home = seat["id"] is not None
        out = [("souls" if home else "men", seat["pop"], 0)]
        out += [("guards", seat["guard"], 0)] if home and seat["guard"] else []
        out += [("rations", seat["food"], 0), ("days", days, int(days < (20 if home else 3))), ("wood", seat["wood"], 0),
                ("feed", seat["feed"], 0), ("horses", seat["horses"], 0), ("carts", seat["carts"], 0), *([("wagons", seat["wagons"], 0)] if seat["wagons"] else []),
                ("spears", seat["arms"], 0)] + [(k, seat[k], 0) for k in R.KIT if seat[k] >= 1]
        out += [("walls", seat["walls"], 0)] if home and seat["walls"] else []
        out += [(R.EXTRAS[int(i)]["name"], n, 0) for i, n in sorted(seat["stores"].items())]
        dim, hot, cyan = 11, 7, 3
        if home:
            jobs = zip(("fields", "feed", "wood", "arms", "walls", "study"), R.JOBS)
            out.append((" ".join(f"{name} {seat['work_' + j]}" for name, j in jobs if seat["work_" + j]) + (
                f". Making {R.MADE[seat['making']]}." if seat["work_craft"] else ""), dim))
        if home:
            can = self.special(seat["knows"], R.SUBJECT)
            t = f"We know {', '.join(can)}. " if can else ""
            if seat["study"] >= 0:
                i, s = seat["study"], R.SUBJECTS[seat["study"]]
                n = min(self.level(seat["knows"], i) + 1, R.steps(s))
                t += f"Studying {R.called(s, n)}: {min(99, int(100 * seat['studied'][i] / R.study_days(s, n)))}% done."
            if t:
                out.append((t.strip(), dim))
        iron = [f"{n} {R.MAKES[int(k)].capitalize()} guns, {m} rounds." for k, (n, m) in sorted(seat["gear"].items())]
        if seat["ships"]:
            iron.append("A ship in harbour." if home else "Your ship.")
        if iron:
            out.append((" ".join(iron), hot))
        now = self.progress(w)
        wish = {0: "You have no ambition.", R.BREAD: f"Bread: {now} souls fed of {w['amb_n']}.", R.CROWN: f"Crown: {now} places of {w['amb_n']}.",
                R.ROAD: "The long road is not yet walked.", R.THRONE: "The throne is not yet yours."}[w["amb_kind"]]
        return out + [(f"Renown {w['renown']}. You stand {rank} of {of}. {wish}", cyan)]

    # -- the satchel -------------------------------------------------------
    def satchels(self, w):
        """Pack everything that reached the warlord into coded messages. The
        plain form is kept, so a lost one can be sent again."""
        rows = self.q("SELECT * FROM report WHERE warlord=%s AND delivered IS NOT NULL AND NOT mailed ORDER BY seen, id", w["id"])
        lead = self.party(w["party"]) if w["party"] else None
        if lead:                                        # on the road the books are what is around the fire
            seat = dict(id=None, pop=lead["men"], food=lead["food"], wood=lead["wood"], carts=lead["carts"], arms=lead["arms"], **{k: lead[k] for k in R.KIT}, gear=lead["gear"], stores=lead["stores"],
                        horses=lead["horses"], wagons=lead["wagons"], feed=lead["feed"], guard=0, walls=0, work_farm=0, work_feed=0, work_wood=0,
                        work_craft=0, work_build=0, work_study=0, ships=int(bool(lead["ship"])))
        else:
            seat = self.place(w["seat"])
            seat["ships"] = len(self.ships_at(seat["id"]))
        rank = self.one("SELECT count(*) c FROM warlord WHERE alive AND renown>%s", w["renown"])["c"] + 1
        of = self.one("SELECT count(*) c FROM warlord WHERE alive")["c"]
        num = {k["cell"]: k["h"] for k in self.q("SELECT cell, h FROM known WHERE warlord=%s", w["id"])}
        h = num.get(seat["id"], 0)
        shown, edition = self.books(w, seat, rank, of), book.version(self.db)
        out, marks, texts, size = [], [dict(self.mark_place(seat, w["id"]), h=h)] if not lead else [], [], 0

        def flush():
            w["serial"] += 1
            out.append(W.pack_report(w["serial"] & 0xFFFF, self.day, w["last_seq"], h, edition, shown, marks, texts))
            self.x("INSERT INTO payload VALUES (%s,%s,%s,%s)", w["id"], w["serial"], self.day, out[-1])
        for r in rows:
            ms = [dict(m, h=num.get(m.get("cell"), 0)) for m in r["marks"] if m["kind"] < 98]
            add = sum(len(W.pack_mark(m)) for m in ms) + len(W.squeeze(r["text"])) + 1
            if (texts or marks) and (size + add > R.MAX_SATCHEL or len(texts) >= 30 or len(marks) + len(ms) > 60):
                flush()
                marks, texts, size = [], [], 0
            marks += ms
            if r["text"]:
                texts.append(r["text"])
            size += add
        flush()
        self.x("UPDATE report SET mailed=true WHERE id = ANY(%s)", [r["id"] for r in rows])
        self.x("UPDATE warlord SET serial=%s WHERE id=%s", w["serial"], w["id"])
        return [cipher.wrap(w, t) for t in out]
