# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""The wordlist: what the C64 must know about the game, sent to it by the server.

There are two things on a player's disk, each with its own version:

  the engine     the program. client/BUILD is its number
  the wordlist   the file WORDS: order words, resources, jobs, ambitions, kinds of
                 place, help, and the phrases reports are written in

The engine has none of the second in it, so changing them needs no new engine.
Whoever's orders show an old wordlist gets the new one with his next reports.

After a head of five bytes come 128 phrases of 12 bytes, and then records, up to
a 0. Each record is

    tag, code, kind, flags, next, length of word, length of the rest    seven bytes
    word                             what is typed, capitals
    show                             how it reads, length first; % stands for the argument

`next` is the step that must come after this one, the most of an item that can
be taken, or the key that picks an ambition. An engine skips any tag it does not
know. Slips written with the last wordlist may still be on their way when a new
one goes out, so do not hand an old code to something else in the middle of a
war. The same goes for phrases: add to the end, and leave the others alone.
"""
import zlib
from . import rules as R, wire as W

# --- tags
STEP, ITEM, COMMAND, JOB, MACRO, AMBITION, PLACE, HELP, LONE = b"VICJMAKHD"

# --- kinds of argument
NONE, WHERE, WAY, DAYS, MAYBE, NUMBER, GOOD, NAME, _, SHARES = range(10)

# --- flags of a step. Bits 3-7: the step that must come just before it
FIRST, LAST = 1, 2

# --- flags of an item
COUNTED, TRADED, ALONE, ANY_ORDER, TAKEN = 1, 2, 4, 8, 16

# --- flags of a kind of place
TENFOLD, STORE, DOUBT = 1, 2, 4

EVERY = 20                      # a step only the client sees: it belongs to the OFFER before

# --- items: what a party can take, and what can be traded
MEN, ARMS, CARTS, FOOD, RATIONS_EACH, ANY_GUNS, ANY_ROUNDS, HORSES, BOAT, SHIP, LEAD, RIDER, PACK, WOOD, FEED, WAGONS, HERD = range(1, 18)
GUNS_OF, ROUNDS_OF, EXTRA = 20, 30, 60          # plus the make, or the number of the extra

METAL, BOWS, SHIELDS, MEDIUM, HEAVY = range(50, 55)
KIT = {BOWS: "bows", SHIELDS: "shields", MEDIUM: "medium", HEAVY: "heavy", METAL: "metal"}
LESSONS = 80                    # items: plus which of rules.SUBJECTS
LEARN, TEACH = 100, 120         # steps: the same
STUDY = 40                      # commands: the same
KIT_GOODS = {BOWS: R.BOWS, SHIELDS: R.SHIELDS, MEDIUM: R.MEDIUM, HEAVY: R.HEAVY, METAL: R.METAL}

# --- commands: orders that are a single line
WORK, ACCEPT, END, TELL = range(1, 5)
MAKE = 20                       # plus which of rules.MAKING
WISH = 10                       # plus the kind of ambition


def item_goods(i):
    """An item as a trade good: (kind, make), or None."""
    if GUNS_OF < i < GUNS_OF + len(R.MAKES):
        return R.GUNS, i - GUNS_OF
    if ROUNDS_OF < i < ROUNDS_OF + len(R.MAKES):
        return R.ROUNDS, i - ROUNDS_OF
    if EXTRA <= i < EXTRA + len(R.EXTRAS):
        return R.FIRST_EXTRA + i - EXTRA, 0
    if LESSONS <= i < LESSONS + len(R.SUBJECTS):
        return R.TEACHING + i - LESSONS, 0
    if i in KIT_GOODS:
        return KIT_GOODS[i], 0
    return {FOOD: (R.FOOD, 0), WOOD: (R.WOOD, 0), ARMS: (R.ARMS, 0), FEED: (R.FEED, 0), HERD: (R.HERD, 0)}.get(i)


def goods_item(kind, make):
    if kind >= R.TEACHING:
        return LESSONS + kind - R.TEACHING
    if kind >= R.FIRST_EXTRA:
        return EXTRA + kind - R.FIRST_EXTRA
    for i, k in KIT_GOODS.items():
        if k == kind:
            return i
    return {R.FOOD: FOOD, R.WOOD: WOOD, R.ARMS: ARMS, R.FEED: FEED, R.HERD: HERD, R.GUNS: GUNS_OF + make, R.ROUNDS: ROUNDS_OF + make}[kind]


def records():
    """[(tag, code, kind, flags, next, word, show)]. Where two records share a
    code the first with something to show is the one displayed; the rest are
    other words for it. Longer phrases must come before their beginnings."""
    after = lambda v: v << 3
    out = [
        (STEP, R.GO, WHERE, FIRST, 0, "GO", "go to %"), (STEP, R.GO, WHERE, FIRST, 0, "GOTO", ""),
        (STEP, R.HEAD, WAY, FIRST, 0, "HEAD", "head %"),
        *((STEP, R.HEAD, WAY, FIRST, 0, w, "") for w in ("WALK", "RIDE", "SAIL")),
        (STEP, R.WAIT, DAYS, 0, 0, "WAIT", "wait %"),
        (STEP, R.HOLD, DAYS, 0, 0, "HOLD", "hold the road %"), 
        (STEP, R.DIG, DAYS, 0, 0, "DIG", "dig %"),
        (STEP, R.CUT, DAYS, 0, 0, "CUT", "cut wood %"),
        *((STEP, LEARN + i, NONE, 0, 0, f"LEARN {R.SUBJECT[x].upper()}", f"learn {R.SUBJECT[x]}") for i, x in enumerate(R.SUBJECTS)),
        *((STEP, TEACH + i, NONE, 0, 0, f"TEACH {R.SUBJECT[x].upper()}", f"teach {R.SUBJECT[x]}") for i, x in enumerate(R.SUBJECTS)),
        (STEP, R.DROP, MAYBE, 0, 0, "DROP", "drop % food"), (STEP, R.DROP, NONE, 0, 0, "", "drop all the food they can"),
        (STEP, R.DROP, MAYBE, 0, 0, "BURY", ""), 
        (STEP, R.TALK, NONE, 0, 0, "TALK", "talk"), (STEP, R.TALK, NUMBER, 0, 0, "GIVE", "talk, and give % food"),
        (STEP, R.STORM, NONE, 0, 0, "STORM", "storm it"), (STEP, R.STORM, NONE, 0, 0, "ATTACK", ""),
        (STEP, R.RAID, NONE, 0, 0, "RAID", "raid it"),
        (STEP, R.SETTLE, NAME, 0, 0, "SETTLE", "settle"),
        (STEP, R.BOARD, NONE, 0, 0, "BOARD", "board the ship"),
        (STEP, R.ARM, NONE, 0, 0, "ARM", "hand over guns and stores"), (STEP, R.ARM, NONE, 0, 0, "DELIVER", ""),
        (STEP, R.OFFER, GOOD, 0, R.FOR, "OFFER", "offer %"),
        (STEP, R.FOR, GOOD, after(R.OFFER), 0, "FOR", "for %"),
        (STEP, EVERY, NUMBER, after(R.FOR), 0, "EVERY", "every % days"),
        (STEP, R.RETURN, NONE, LAST, 0, "RETURN", "return"), (STEP, R.RETURN, NONE, LAST, 0, "HOME", ""),

        (LONE, 0, 0, 0, 0, "", "one man"),
        # not counted, and before the things themselves: BOWS TEACHING is not BOWS
        *((ITEM, LESSONS + i, 0, TRADED, 0, f"{R.SUBJECT[x].upper()} TEACHING", f"the teaching of {R.SUBJECT[x]}") for i, x in enumerate(R.SUBJECTS)),
        (ITEM, MEN, 0, TAKEN | COUNTED, 0, "MEN", ""), (ITEM, MEN, 0, TAKEN, 0, "MAN", ""),
        (ITEM, CARTS, 0, TAKEN | COUNTED, 255, "CARTS", ""),
        (ITEM, WAGONS, 0, TAKEN | COUNTED, 255, "WAGONS", ""), (ITEM, FEED, 0, TAKEN | COUNTED | TRADED, 0, "FEED", "% animal feed"),
        (ITEM, FOOD, 0, TAKEN | COUNTED | TRADED, 0, "FOOD", ""), (ITEM, FOOD, 0, TAKEN | COUNTED | TRADED, 0, "RATIONS", ""),
        (ITEM, RATIONS_EACH, 0, TAKEN | COUNTED, R.BACK_MAX, "DAYS FOOD", "% days' food each"), (ITEM, RATIONS_EACH, 0, TAKEN | COUNTED, R.BACK_MAX, "DAYS", ""),
        (ITEM, WOOD, 0, TAKEN | COUNTED | TRADED, 0, "WOOD", ""),
        (ITEM, ARMS, 0, TAKEN | COUNTED | TRADED, 0, "SPEARS", ""), (ITEM, ARMS, 0, TAKEN | COUNTED | TRADED, 0, "ARMS", ""),
        *((ITEM, i, 0, TAKEN | COUNTED | TRADED, 0, R.GOODS[k].upper(), "") for i, k in KIT_GOODS.items()),
        (ITEM, ANY_GUNS, 0, TAKEN | COUNTED, 0, "GUNS", ""),
        (ITEM, ANY_ROUNDS, 0, TAKEN | COUNTED, 0, "ROUNDS", ""),
    ]
    for k, make in enumerate(R.MAKES):
        if k:
            out += [(ITEM, GUNS_OF + k, 0, TAKEN | COUNTED | TRADED, 0, make + " GUNS", f"% {make.capitalize()} guns"),
                    (ITEM, ROUNDS_OF + k, 0, TAKEN | COUNTED | TRADED, 0, make + " ROUNDS", f"% {make.capitalize()} rounds")]
    out += [(ITEM, EXTRA + i, 0, TAKEN | COUNTED | TRADED, 0, e["name"].upper(), "") for i, e in enumerate(R.EXTRAS)]
    out += [
        (ITEM, HORSES, 0, TAKEN, 0, "HORSES", "mounted"), (ITEM, HERD, 0, COUNTED | TRADED, 0, "HORSES", "% horses"),
        (ITEM, BOAT, 0, TAKEN, 0, "BOAT", "by boat"), (ITEM, BOAT, 0, TAKEN, 0, "RAFT", ""),
        (ITEM, SHIP, 0, TAKEN, 0, "SHIP", "by ship"),
        (ITEM, LEAD, 0, ALONE, 0, "LEAD", "and you"),
        (ITEM, RIDER, 0, ALONE | ANY_ORDER, 0, "RIDER", "word sent by rider"),
        (ITEM, PACK, 0, ALONE | ANY_ORDER | COUNTED, 9, "PACK", "% days' food for the messenger"),

        (COMMAND, WORK, SHARES, 0, 0, "WORK", "work: %"),
        *((COMMAND, MAKE + i, NONE, 0, 0, "MAKE " + m.upper(), "") for i, m in enumerate(R.MADE)),
        *((COMMAND, STUDY + i, NONE, 0, 0, f"STUDY {R.SUBJECT[x].upper()}", "") for i, x in enumerate(R.SUBJECTS)),
        (COMMAND, ACCEPT, NUMBER, 0, 0, "ACCEPT", "accept bargain %"),
        (COMMAND, END, NUMBER, 0, 0, "END", "end bargain %"),
        (COMMAND, TELL, NONE, 0, 0, "TELL ALL", "tell every town and band where you are"), (COMMAND, TELL, NONE, 0, 0, "TELL", ""),
        *((JOB, i, 10, 0, 0, j, "") for i, j in enumerate(("FIELDS", "FEED", "WOOD", "ARMS", "WALLS", "STUDY"))),
        (MACRO, 0, WHERE, 0, 0, "WRITE", "GO TO *|TALK|RETURN"),

        (AMBITION, WISH + R.BREAD, NUMBER, 0, ord("B"), "How many souls?", "Bread: feed % souls"),
        (AMBITION, WISH + R.CROWN, NUMBER, 0, ord("C"), "How many places?", "Crown: hold % places"),
        (AMBITION, WISH + R.ROAD, NAME, 0, ord("R"), "Which city?", "Road: a man walks to %, and comes home alive"),
        (AMBITION, WISH + R.THRONE, NAME, 0, ord("T"), "Which city?", "Throne: rule %"),

        # kind: colour on the C64. show: what to say when the first number is nothing
        (PLACE, W.OWN, 13, TENFOLD, 0, "yours", "nobody"), (PLACE, W.FREE, 15, DOUBT, 0, "free", "hearsay"),
        (PLACE, W.RIVAL, 10, 0, 0, "rival", "hearsay"), (PLACE, W.DEPOT, 3, STORE, 0, "depot", "empty"),
        (PLACE, W.RUIN, 4, 0, 0, "glass", "nobody"),
    ]
    return out


# \1 turns the bright ink on and off
def help_pages():
    return [
    "One step on each line, in order.\n\n\1GO TO PRAGUE\nHEAD EAST\n6 DAYS\nRETURN\1\n\n"
    "WAIT, HOLD, DIG or CUT (wood): add days. DROP 100 buries food or unloads it. GIVE 50 or TALK to win a town. "
    "STORM, RAID, SETTLE and a name, BOARD a ship, ARM: hand a town of yours your guns and wood.\n\n\1UNDO CLEAR NAMES DONE",
    "TAKE 20 MEN 5 CARTS 200 FOOD, or 6 DAYS FOOD each. 10 GUNS 500 ROUNDS, SPEARS, BOWS, SHIELDS, MEDIUM ARMOUR, HORSES, BOAT, SHIP, WOOD, FEED, 2 WAGONS.\n\nA cart needs a man and holds " + f"{R.CART_HOLDS['food']:g}" + " food. A wagon needs " + str(R.WAGON_TEAM) + " horses and holds " + f"{R.WAGON_HOLDS['food']:g}" + ". "
    "LEAD: you go too. FROM another town of yours. BAND 12: new orders for people out. WORK 5 1 1 1 1 1: hands to fields, feed, wood, "
    "arms, walls, study. MAKE BOWS: what arms they make. RIDER sends word by horse. PACK 6: more food for the messenger. TELL ALL where you are.",
    "A letter: up to 160 characters.\n\n\1WRITE TO PRAGUE\nSAY SEND ME BREAD.\nSAY I WILL SEND YOU IRON.\1\n\n"
    "A bargain. Leave out EVERY to trade just once.\n\n\1GO TO PRAGUE\nOFFER 500 LATIN ROUNDS\nFOR 200 FOOD\nEVERY 30 DAYS\1\n\n"
    "ACCEPT 3 agrees to one. END 3 stops it.",
    "Know-how has to be found, and has to walk home.\n\n\1TAKE 5 MEN 200 FOOD\nGO TO PRAGUE\nLEARN BOWS\nRETURN\1\n\n"
    "A free town wants food for it. A warlord wants a bargain:\n\n\1OFFER 300 FOOD FOR BOWS TEACHING\1\n\n"
    "TEACH BOWS, in place of LEARN, takes it to another town. STUDY BOWS is how a town works it out alone, with the hands you set to study: slowly.\n\n"
    "There is: " + ", ".join(R.SUBJECT.values()) + "." + (f" Farming has {R.FARMING_LEVELS} levels. Each takes a lesson of its own." if R.FARMING_LEVELS > 1 else ""),
]


def _record(tag, code, kind, flags, next_, word, show):
    body = bytes([len(word)]) + word.encode("ascii"), bytes([len(show)]) + show
    if tag != HELP and len(body[0] + body[1]) > 84:
        raise ValueError(f"a C64 cannot hold {word!r} {show!r}")
    return bytes([tag, code, kind, flags, next_, len(word), len(word) + 1 + len(show)]) + body[0][1:] + body[1]


def contents():
    """Everything in the wordlist but its number."""
    out = b""
    for i in range(128):
        p = W.PHRASES[i] if i < len(W.PHRASES) else ""
        if len(p) > 11:
            raise ValueError(f"phrases have 11 letters at most: {p!r}")
        out += p.encode("ascii").ljust(12, b"\0")
    out += b"".join(_record(*r[:6], r[6].encode("ascii")) for r in records())
    pages = help_pages()
    if R.EXTRAS:
        pages[1] += " Also: " + ", ".join(e["name"].upper() for e in R.EXTRAS) + "."
    for n, page in enumerate(pages):
        text = W.squeeze(page)
        for i in range(0, len(text), 200):
            out += _record(HELP, n, 0, 0, 0, "", text[i:i + 200])
    return out + b"\0"


def version(db):
    """The number of this game's wordlist. It goes up by one whenever what is
    in it changes: with the code, with the settings, or with rules.EXTRAS."""
    now = f"{zlib.crc32(contents()):08x}"
    r = db.execute("SELECT v FROM meta WHERE k='words'").fetchone()
    n, was = r["v"].split() if r else ("0", "")
    if was != now:
        n = str(int(n) + 1)
        db.execute("INSERT INTO meta VALUES ('words', %s) ON CONFLICT (k) DO UPDATE SET v=excluded.v", (f"{n} {now}",))
    return int(n)


def message(db):
    """The wordlist as it goes to a player, before it is signed."""
    data = contents()
    size = 5 + len(data)
    if size > R.WORDS_ROOM:
        raise ValueError(f"the wordlist is {size} bytes and a C64 has room for {R.WORDS_ROOM}")
    return bytes([W.VERSION]) + W.u16(version(db)) + W.u16(size) + data
