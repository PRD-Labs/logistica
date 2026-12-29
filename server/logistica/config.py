# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""Two ways to change the settings of a game: a text menu, and a page in a browser.

Neither knows anything about the game. What settings there are, what they
mean, their limits, their order and their values are all rows of the table
`setting` in the game's database. Do not write the name of one in here, or in
config.html.
"""
import hmac
import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


class Bad(ValueError):
    """What to tell the umpire."""


# --- the table --------------------------------------------------------------

def rows(db):
    """Every setting, in order. Empty if there is no game yet, or one from before this table took its present form."""
    if not db.execute("SELECT 1 FROM pg_attribute WHERE attrelid=to_regclass('setting') AND attname='under'").fetchone():
        return []
    return [dict(r) for r in db.execute("SELECT * FROM setting ORDER BY ord").fetchall()]


def find(rs, name):
    for r in rs:
        if r["k"].lower() == str(name).lower():
            return r
    near = [r["k"] for r in rs if str(name).lower() in r["k"].lower()]
    raise Bad(f"there is no setting {name}" + (". Did you mean " + ", ".join(near[:6]) + "?" if near else ""))


def show(v):
    return f"{v:.10g}"


def changed(rs):
    return {r["k"]: r["v"] for r in rs if r["v"] != r["standard"]}


def apply(rs, pairs):
    """Put new values in the rows, or raise Bad and leave them all alone."""
    new = {}
    for name, value in pairs:
        r = find(rs, name)
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise Bad(f"{r['k']} is a number, not {value}")
        if not r["least"] <= v <= r["most"]:    # and so not NaN either
            raise Bad(f"{r['k']} goes from {show(r['least'])} to {show(r['most'])}")
        if r["whole"] and v != int(v):
            raise Bad(f"{r['k']} is a whole number")
        new[r["k"]] = v
    now = {r["k"]: r["v"] for r in rs} | new
    for r in rs:
        if r["under"] and now[r["k"]] >= now[r["under"]]:
            raise Bad(f"{r['k']} must stay below {r['under']}")
    for r in rs:
        r["v"] = now[r["k"]]
    return new


def save(db, pairs, seen=None):
    """Write new values, all or none. seen: what each was when the umpire
    looked, so that two of them cannot undo each other unawares."""
    with db.transaction():
        db.execute("LOCK TABLE setting IN SHARE ROW EXCLUSIVE MODE")
        rs = rows(db)
        was = {r["k"]: r["v"] for r in rs}
        new = apply(rs, pairs)
        for k in new:
            if seen and k in seen and float(seen[k]) != was[k]:
                raise Bad(f"somebody else has just set {k} to {show(was[k])}. Look again before you change it")
        for k, v in new.items():
            db.execute("UPDATE setting SET v=%s WHERE k=%s", (v, k))
    db.commit()
    return [(k, was[k], v) for k, v in new.items()]


def read_file(path):
    try:
        with open(path) as f:
            return list(json.load(f).items())
    except (OSError, ValueError, AttributeError) as e:
        raise Bad(f"cannot use {path}: {e}")


def write_file(path, rs):
    try:
        with open(path, "x") as f:
            json.dump(changed(rs), f, indent=2)
    except OSError as e:
        raise Bad(f"cannot write {path}: {e}")


def sections(rs):
    out = {}
    for r in rs:
        out.setdefault(r["section"], []).append(r)
    return out


def line(r):
    return f"{r['k']:18} {show(r['v']):8}" + (f"(standard {show(r['standard'])}) " if r["v"] != r["standard"] else "") + r["about"] + \
        (" [new worlds only]" if r["fresh"] else "")


# --- the text menu ------------------------------------------------------------

def menu(db, ask=input, say=print):
    """Nothing is kept until he says so."""
    rs = rows(db)
    db.commit()                                 # do not sit on a transaction while he thinks
    seen = {r["k"]: r["v"] for r in rs}
    todo = lambda: {r["k"]: r["v"] for r in rs if r["v"] != seen[r["k"]]}
    names = list(sections(rs))
    try:
        while True:
            say("\nThe settings of this game\n")
            for i, s in enumerate(names, 1):
                n = len(changed(sections(rs)[s]))
                say(f"  {i}  {s}" + (f"  ({n} not standard)" if n else ""))
            pick = ask(f"\nA number, S to save{f' {len(todo())} changes' if todo() else ''}, or Q to quit: ").strip().upper()
            if pick == "S":
                if not todo():
                    return say("Nothing to save.")
                try:
                    save(db, todo().items(), seen)
                    return say("Saved. They count from the next turn.")
                except Bad as e:
                    db.rollback()
                    say(f"Not saved: {e}.")
            if pick == "Q" and (not todo() or ask("Throw your changes away? Y/N: ").strip().upper() == "Y"):
                return
            if not pick.isdigit() or not 1 <= int(pick) <= len(names):
                continue
            here = sections(rs)[names[int(pick) - 1]]
            while True:
                say(f"\n{names[int(pick) - 1]}\n")
                for i, r in enumerate(here, 1):
                    say(f"  {i:2}  {line(r)}")
                which = ask("\nWhich one? RETURN to go back: ").strip()
                if not which:
                    break
                if not which.isdigit() or not 1 <= int(which) <= len(here):
                    continue
                r = here[int(which) - 1]
                v = ask(f"{r['k']} is {show(r['v'])}, from {show(r['least'])} to {show(r['most'])}. New value, or * for the standard {show(r['standard'])}: ").strip()
                if v:
                    try:
                        apply(rs, [(r["k"], r["standard"] if v == "*" else v)])
                    except Bad as e:
                        say(f"No: {e}.")
    except (EOFError, KeyboardInterrupt):
        say("\nNothing was saved.")


# --- the page -------------------------------------------------------------------

PAGE = Path(__file__).with_name("config.html")


def server(db, port=0):
    """A web server for one umpire, on this machine only. Returns (server, address)."""
    token = secrets.token_urlsafe(24)

    class Page(BaseHTTPRequestHandler):
        def answer(self, code, body, kind="application/json"):
            body = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            for k, v in (("Content-Type", kind), ("Content-Length", len(body)), ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY"),
                         ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff")):
                self.send_header(k, str(v))
            self.end_headers()
            self.wfile.write(body)

        def allowed(self, given):
            """Only whoever has the address we printed, and only by a local name:
            other pages in his browser can reach this port, but know neither."""
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if host in ("127.0.0.1", "localhost") and hmac.compare_digest(given.encode(), token.encode()):
                return True
            self.answer(403, b"Use the whole address that the program printed.", "text/plain")
            return False

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/" and self.allowed(parse_qs(u.query).get("t", [""])[0]):
                self.answer(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif u.path == "/settings" and self.allowed(self.headers.get("X-Token", "")):
                rs = rows(db)
                db.commit()
                self.answer(200, rs)
            elif u.path not in ("/", "/settings"):
                self.answer(404, b"", "text/plain")

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if self.path != "/settings" or size > 100_000 or not self.allowed(self.headers.get("X-Token", "")):
                return
            try:
                got = json.loads(self.rfile.read(size))
                save(db, got["set"].items(), got["seen"])
                self.answer(200, rows(db))
            except Bad as e:
                self.answer(409, dict(why=str(e)))
            except (ValueError, KeyError, AttributeError, TypeError):
                self.answer(400, dict(why="that made no sense"))
            finally:
                db.rollback()

        def log_message(self, *_):
            pass
    s = HTTPServer(("127.0.0.1", port), Page)
    return s, f"http://127.0.0.1:{s.server_port}/?t={token}"


def gui(db, port=0, browser=True):
    s, address = server(db, port)
    print(f"The settings are at\n\n    {address}\n\nCtrl-C here when you are done. From another machine, first run there:\n\n"
          f"    ssh -L {s.server_port}:127.0.0.1:{s.server_port} THIS-SERVER\n", flush=True)
    if browser:
        webbrowser.open(address)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        s.server_close()
