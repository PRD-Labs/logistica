# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""python -m logistica COMMAND

  newworld [--wipe] [--seed N] [--playtest [TOWN]] [--config FILE | --keep]
                        --wipe ends the old war for good, and its settings with it.
                        --keep: the new game keeps the settings of the old one.
                        --config: start from settings saved by config export
                        make the world in an empty database
  playtest on [TOWN]    from now on, seat every new player a few days' walk from
                        the others (the first one near TOWN)
  playtest off          back to spreading them out
  config                change the numbers of this game, from a menu
  config gui [--port N] [--no-browser]
                        the same, as a page in your browser
  config list [WORD]    show them, or only those with WORD in them
  config set NAME VALUE [NAME VALUE]...
  config reset NAME...|--all
  config export FILE    save what differs from the standard rules
  config import FILE

  mail                  read the post, answer JOINs, send what is waiting
  turn [--days N] [--payloads DIR]
                        one turn: read the post, pass a day, pack and send every
                        player's disk. Cron sets the pace. DIR gets a copy of
                        each (or set LOGISTICA_PAYLOADS)

  manual check DIR      read every order-PLAYER.d64 in DIR; do nothing
  manual run DIR [--days N] [--force]
                        one turn by hand: carry out those orders, then write
                        report-PLAYER.d64 for everyone. No mail is read or sent.
                        Stops if a disk cannot be read, unless --force
  manual reports DIR    write the report disks again; no time passes

  player add NAME [--email ADDR] [--near TOWN] [--disk NEW.d64] [--real]
                        register somebody. His first disk has the game on it.
                        --real: he has a real C64. Make him a floppy of NEW.d64;
                        his turns are then emailed as plain files, not images
  player send WHO files|disks
                        how his turns go out. It also follows how he last wrote
  player list
  player show WHO       WHO is a number or a name
  player codebook WHO   print his codebook again
  player rekey WHO      new codebook; the old one stops working
  player email WHO ADDR
  player disk WHO [--all] --out FILE.d64 | --send
                        his latest disk again. --all: a new first disk, with the
                        game, his codebook and every report so far
  player remove WHO --yes

  status                what the umpire can see
  chronicle [N]         the last N things that really happened
"""
import argparse
import os
from . import book, config, disks, mail, manual, players, settings
from .db import connect, create_world
from .engine import World
from . import rules as R
from .rules import QUIET_AFTER


def need(var):
    if not os.environ.get(var):
        raise SystemExit(f"set {var} first (see README.md)")
    return os.environ[var]


def read_post(db):
    for raw in mail.fetch(need("LOGISTICA_IN")):
        with db.transaction():
            print("post:", mail.receive(db, raw))
        db.commit()


def pass_days(db, n):
    """n days, one transaction: the world never stops half way through a turn."""
    with db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(1945)")
        w = World(db)
        for _ in range(n):
            w.turn()
        for lord in w.q("SELECT * FROM warlord WHERE confirmed AND last_order_day+%s>=%s AND (alive OR id IN "
                        "(SELECT warlord FROM report WHERE delivered IS NOT NULL AND NOT mailed))", QUIET_AFTER, w.day):
            mail.send_satchels(db, w, lord)
    db.commit()
    return w


def by_hand(db, o):
    if not os.path.isdir(o.dir):
        raise SystemExit(f"there is no folder {o.dir}")
    if o.act == "reports":
        return print("report disks written", manual.write_reports(db, o.dir))
    good, bad = manual.check(db, o.dir)
    for path, w, seq, orders in good:
        print(f"{path.name}: {w['name']}, " + (f"orders {seq}: {len(orders)} slips" if orders is not None else
                                               f"nothing new (orders {seq} were done before)"))
    for path, why in bad:
        print(f"{path.name}: {why}")
    heard = {w["id"] for _, w, _, orders in good if orders is not None}
    quiet = [w["name"] for w in db.execute("SELECT id, name FROM warlord WHERE alive ORDER BY id").fetchall() if w["id"] not in heard]
    if quiet:
        print("no new orders from " + ", ".join(quiet))
    db.commit()
    if o.act == "check":
        raise SystemExit(1 if bad else 0)
    if bad and not o.force:
        raise SystemExit("nothing was done. Sort out those disks, or use --force to go on without them")
    if o.days < 1:
        raise SystemExit("time only goes forward")
    with db.transaction():
        day, read = manual.run(db, o.dir, o.days)
    db.commit()
    print("it is day", day)
    print("report disks written", manual.write_reports(db, o.dir, os.path.join(o.dir, "done", f"turn-{day:05d}"), read))


def set_playtest(db, town):
    """town: a name, '' for anywhere, None for off."""
    town = town and town.upper().strip()
    if town and not db.execute("SELECT 1 FROM place WHERE name=%s UNION SELECT 1 FROM ruin WHERE name=%s", (town, town)).fetchone():
        raise SystemExit(f"there is no town called {town}")
    db.execute("DELETE FROM meta WHERE k='playtest'")
    if town is not None:
        db.execute("INSERT INTO meta VALUES ('playtest', %s)", (town,))
    db.commit()
    print("playtest off: new players are spread out" if town is None else
          "playtest on: new players start close together" + (f", near {town}" if town else ""))


def configure(db, o):
    rs = config.rows(db)
    if o.act is None:
        return config.menu(db)
    if o.act == "gui":
        return config.gui(db, o.port, not o.no_browser)
    if o.act == "list":
        for name, part in config.sections(rs).items():
            part = [r for r in part if not o.word or o.word.lower() in f"{r['k']} {r['about']} {name}".lower()]
            if part:
                print(f"\n{name}\n" + "\n".join("  " + config.line(r) for r in part))
        return
    if o.act == "export":
        config.write_file(o.file, rs)
        return print(o.file, "holds", len(config.changed(rs)), "settings")
    if o.act == "import":
        pairs = config.read_file(o.file)
    elif o.act == "reset":
        if not o.name and not o.all:
            raise config.Bad("name them, or say --all")
        pairs = [(r["k"], r["standard"]) for r in (rs if o.all else [config.find(rs, n) for n in o.name]) if r["v"] != r["standard"]]
    else:
        if len(o.pair) % 2:
            raise config.Bad("give a name and a value")
        pairs = list(zip(o.pair[::2], o.pair[1::2]))
    for k, was, v in config.save(db, pairs):
        print(f"{k}: {config.show(was)} -> {config.show(v)}" + ("   (counts when a new world is made)" if config.find(rs, k)["fresh"] else ""))


def waiting(db):
    return db.execute("SELECT count(*) n FROM outbox WHERE sent IS NULL").fetchone()["n"]


def player(db, o):
    if o.act == "list":
        for r in db.execute("SELECT w.*, p.name town, (SELECT max(day) FROM payload WHERE warlord=w.id) last FROM warlord w "
                            "LEFT JOIN place p ON p.id=w.seat ORDER BY id").fetchall():
            state = "dead" if not r["alive"] else "on the road" if r["party"] else "" if r["confirmed"] else "no orders yet"
            print(f"{r['id']:4} {r['name']:16} {r['email'] or '(no email)':32} {r['town'] or '':14} "
                  f"engine {r['client'] or '?'}, words {r['book'] or '?'}, last orders day {r['last_order_day']}, payload day {r['last']}  {state}")
        return
    if o.act == "add":
        if o.disk and os.path.exists(o.disk):
            raise players.No(f"{o.disk} exists; not writing over it")
        if o.real and not o.disk:
            raise players.No("--real needs --disk NEW.d64: that is the image to make his floppy from")
        w = players.add(db, o.name, o.email, o.near, o.real)
        print(f"{w['name']} is warlord {w['id']}, at {World(db).name(w['seat'])}")
        print("codebook", players.codebook(w))
        if o.disk:
            players.write(o.disk, disks.make(db, w, *disks.due(db, w)))
            print("his first disk:", o.disk)
        if o.real:
            print("copy it to a real floppy for him. It is not emailed; his turns will be, as plain files")
        elif o.email:
            print("his first disk goes out with the next mail or turn")
        return
    w = players.get(db, o.who)
    if o.act == "show":
        n = db.execute("SELECT (SELECT count(*) FROM place WHERE owner=%(i)s) places, (SELECT count(*) FROM party WHERE owner=%(i)s) "
                       "parties, (SELECT count(*) FROM payload WHERE warlord=%(i)s) payloads", dict(i=w["id"])).fetchone()
        print(f"{w['name']}, warlord {w['id']}{'' if w['alive'] else ', dead'}\nemail     {w['email'] or 'none'}\n"
              f"seat      {World(db).name(w['seat'])}{' (he is on the road)' if w['party'] else ''}\njoined    day {w['joined']}\n"
              f"sent      {'plain files' if w['files'] else '.d64 disks'}, engine {w['client'] or 'unknown'}, wordlist {w['book'] or 'unknown'}\norders    last on day {w['last_order_day']}, number {w['last_seq']}\npayloads  {n['payloads']}\n"
              f"holds     {n['places']} places, {n['parties']} parties out\nrenown    {w['renown']}")
    elif o.act == "codebook":
        print(players.codebook(w))
    elif o.act == "rekey":
        print("codebook", players.codebook(players.rekey(db, w)))
    elif o.act == "send":
        db.execute("UPDATE warlord SET files=%s WHERE id=%s", (o.how == "files", w["id"]))
        print(f"{w['name']} gets {'plain files' if o.how == 'files' else '.d64 disks'}")
    elif o.act == "email":
        players.set_email(db, w, o.address)
        print(f"{w['name']} is now at {o.address}")
    elif o.act == "remove":
        if not o.yes:
            raise players.No(f"this ends the game for {w['name']} (warlord {w['id']}) and cannot be undone. Add --yes")
        players.remove(db, w)
        print(f"{w['name']} is gone, and his towns are free")
    elif o.act == "disk":
        span = players.disk(db, w, o.all)
        if o.out:
            players.write(o.out, disks.make(db, w, *span))
            print(o.out, "holds satchels", span[0], "to", span[1], "and the game" if span[2] else "")
        elif not w["email"]:
            raise players.No(f"{w['name']} has no email")
        else:
            mail.post(db, w["email"], "Your disk", mail.FIRST_DISK if span[2] else (mail.FILES if w["files"] else mail.REPORTS).format(day=World(db).day), (w["id"], *span))
            print("it goes out with the next mail or turn")


def main():
    ap = argparse.ArgumentParser(prog="logistica", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    a = sub.add_parser("newworld"); a.add_argument("--seed", type=int); a.add_argument("--wipe", action="store_true"); x = a.add_mutually_exclusive_group(); x.add_argument("--config", metavar="FILE"); x.add_argument("--keep", action="store_true")
    a.add_argument("--playtest", nargs="?", const="", metavar="TOWN")
    act = sub.add_parser("config").add_subparsers(dest="act", metavar="ACTION")
    act.add_parser("list").add_argument("word", nargs="?")
    a = act.add_parser("gui"); a.add_argument("--port", type=int, default=0); a.add_argument("--no-browser", action="store_true")
    act.add_parser("set").add_argument("pair", nargs="+", metavar="NAME VALUE")
    a = act.add_parser("reset"); a.add_argument("name", nargs="*"); a.add_argument("--all", action="store_true")
    act.add_parser("export").add_argument("file"); act.add_parser("import").add_argument("file")
    a = sub.add_parser("playtest"); a.add_argument("state", choices=["on", "off"]); a.add_argument("town", nargs="?", default="")
    sub.add_parser("mail")
    a = sub.add_parser("turn"); a.add_argument("--days", type=int, default=1)
    a.add_argument("--payloads", metavar="DIR", default=os.environ.get("LOGISTICA_PAYLOADS"))
    act = sub.add_parser("manual").add_subparsers(dest="act", required=True, metavar="ACTION")
    for name in ("check", "run", "reports"):
        a = act.add_parser(name); a.add_argument("dir")
    a = act.choices["run"]; a.add_argument("--days", type=int, default=1); a.add_argument("--force", action="store_true")
    act = sub.add_parser("player").add_subparsers(dest="act", required=True, metavar="ACTION")
    a = act.add_parser("add"); a.add_argument("name"); a.add_argument("--email"); a.add_argument("--near"); a.add_argument("--disk"); a.add_argument("--real", action="store_true")
    act.add_parser("list")
    for name in ("show", "codebook", "rekey"):
        act.add_parser(name).add_argument("who")
    a = act.add_parser("send"); a.add_argument("who"); a.add_argument("how", choices=["files", "disks"])
    a = act.add_parser("email"); a.add_argument("who"); a.add_argument("address")
    a = act.add_parser("remove"); a.add_argument("who"); a.add_argument("--yes", action="store_true")
    a = act.add_parser("disk"); a.add_argument("who"); a.add_argument("--all", action="store_true")
    x = a.add_mutually_exclusive_group(required=True); x.add_argument("--out"); x.add_argument("--send", action="store_true")
    sub.add_parser("status")
    a = sub.add_parser("chronicle"); a.add_argument("n", type=int, nargs="?", default=30)
    o = ap.parse_args()
    db = connect()
    if o.cmd in ("mail", "turn", "player", "manual"):
        # cron jobs queue up behind each other: never two at once, whatever the
        # crontab says. Held until this process ends.
        db.execute("SELECT pg_advisory_lock(1946)")
        db.commit()
    ours = settings.world(db)
    if ours:
        settings.load(db)
    elif o.cmd != "newworld":
        raise SystemExit("there is no world here. Run newworld" if ours is None else
                         "this world was made by another version, and nothing is carried over. Run newworld --wipe")
    if o.cmd == "newworld":
        if ours is False and not o.wipe:
            raise SystemExit("there is a world here already, made by another version. Add --wipe to end it")
        if o.keep and not ours:
            raise SystemExit("there are no settings here that this version can keep")
        mine = config.changed(config.rows(db)) if ours else {}
        try:
            pairs = list(mine.items()) if o.keep else config.read_file(o.config) if o.config else []
            print("the world is made; seed", create_world(db, o.seed, o.wipe, pairs))
        except config.Bad as e:
            raise SystemExit(str(e))
        now = config.changed(config.rows(db))
        if now:
            print("settings:", ", ".join(f"{k} {config.show(v)}" for k, v in now.items()))
        elif mine:
            print("the last game had its own settings, and this one is back to the standard rules. --keep would have kept them")
        if o.playtest is not None:
            set_playtest(db, o.playtest)
    elif o.cmd == "config":
        try:
            configure(db, o)
        except (config.Bad, OSError) as e:
            raise SystemExit(str(e))
    elif o.cmd == "playtest":
        set_playtest(db, o.town if o.state == "on" else None)
    elif o.cmd == "mail":
        read_post(db)
        print("sent", mail.flush(db, need("LOGISTICA_OUT")))
    elif o.cmd == "turn":
        if os.environ.get("LOGISTICA_IN"):
            read_post(db)
        else:
            print("LOGISTICA_IN is not set: no post read")
        day = pass_days(db, o.days).day
        print("it is day", day)
        if o.payloads:
            print("payloads written", players.write_turn(db, o.payloads, day))
        if waiting(db) or os.environ.get("LOGISTICA_OUT"):
            print("sent", mail.flush(db, need("LOGISTICA_OUT")))
    elif o.cmd == "manual":
        by_hand(db, o)
    elif o.cmd == "player":
        try:
            with db.transaction():
                player(db, o)
        except players.No as e:
            raise SystemExit(str(e))
        db.commit()
    elif o.cmd == "status":
        w = World(db)
        print(f"engine {disks.game()[0]}, wordlist {book.version(db)}")
        print("day", w.day, "" if w.playtest() is None else "(playtest: new players start close together)")
        ruins = [(r["make"], sum(r["rounds"].values())) for r in w.q("SELECT make, rounds FROM ruin")]
        print(f"rounds under {sum(n > 0 for _, n in ruins)} of {len(ruins)} glassed cities, {sum(n for _, n in ruins)} in all")
        for i, name in enumerate(R.MAKES[1:], 1):
            here = [n for m, n in ruins if m == i]
            print(f"  {name.capitalize():10} {sum(n > 0 for n in here):4} of {len(here):3} {sum(here):8}")
        for r in w.q("SELECT w.*, p.name seat_name, (SELECT count(*) FROM place WHERE owner=w.id) places, "
                     "(SELECT count(*) FROM party WHERE owner=w.id) parties FROM warlord w LEFT JOIN place p ON p.id=w.seat "
                     "ORDER BY renown DESC, id"):
            print(f"{r['id']:4} {r['name']:16} {'' if r['alive'] else 'DEAD '}seat {r['seat_name']}, {r['places']} places, "
                  f"{r['parties']} parties out, renown {r['renown']}")
        db.commit()
    elif o.cmd == "chronicle":
        for r in reversed(db.execute("SELECT * FROM chronicle ORDER BY id DESC LIMIT %s", (o.n,)).fetchall()):
            print(f"day {r['day']}: {r['text']}")


if __name__ == "__main__":
    main()
