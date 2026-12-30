# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""Every number you might want to tune lives here."""

SEA, STEPPE, FARM, FOREST, JUNGLE, HILL, MOUNT, DESERT, TUNDRA, ICE, MARSH, GLASS = range(12)

#            name        cost farm wild forage hazard
# cost  : tenths of a day for a walker to enter the cell
# farm  : rations grown per farm hand per day, year-round average
# wild  : what hunting and gathering adds to a town
# forage: chance a hungry traveller finds food in a day
# hazard: chance a day that a lone traveller simply never arrives
TERRAIN = [
    ("SEA",       4, 0.0, 0.0, .30, .004),
    ("STEPPE",   10, 2.7, 0.5, .40, .004),
    ("FARMLAND", 10, 3.2, 0.7, .65, .005),
    ("FOREST",   14, 2.4, 0.9, .60, .006),
    ("JUNGLE",   20, 2.5, 1.0, .60, .012),
    ("HILLS",    15, 2.3, 0.7, .45, .006),
    ("MOUNTAIN", 25, 1.7, 0.6, .25, .012),
    ("DESERT",   13, 1.5, 0.5, .08, .010),
    ("TUNDRA",   14, 1.4, 0.9, .25, .010),
    ("ICE",      25, 0.5, 0.6, .04, .020),
    ("MARSH",    20, 2.3, 1.0, .55, .012),
    ("GLASS",    12, 0.0, 0.0, .02, .120),
]
COST = [t[1] for t in TERRAIN]
FORAGE = [t[4] for t in TERRAIN]
HAZARD = [t[5] for t in TERRAIN]

FIRST_DAY = 75                  # early spring in the north
MAX_SATCHEL = 1500              # bytes of plain text in one mailed satchel
QUIET_AFTER = 90                # stop writing to a warlord silent this long

BACK_LOAD = 2                   # THE rule: a march is a day's walk with two days' rations on your back
BACK_MAX = 10                   # you can carry more, but
BACK_DRAG = .05                 # each day's food past two costs this much of your pace, until it is eaten
HORSE_FREE = 6                  # a rider's horse takes this many before it slows

# What fills one cart, or one wagon, if there is nothing else on it. Mixed
# loads share the room. 0: it cannot go on one at all.
CART_HOLDS = dict(food=40, feed=40, wood=40, metal=40, guns=10, rounds=2000, arms=40, bows=40, shields=20, medium=8, heavy=5)
WAGON_HOLDS = {k: 6 * n for k, n in CART_HOLDS.items()}

# Horses. A wagon goes at a walk however much is on it.
WAGON_WOOD, WAGON_TEAM = 60, 2  # to build it; horses to pull it
SPEED_WAGON = 10                # with somebody on foot beside them
SPEED_CONVOY = 15               # with everybody driving or riding
HORSE_EATS = 5                  # animal feed a day, where there is no grass
HORSE_BAG = 4                   # days of feed a horse carries for itself
HORSE_LASTS = 3                 # days it goes on with nothing to eat, at half pace. Then they start to die
HORSE_MEAT = 100                # rations on one
HORSE_BREED = .15               # foals a year for each horse, in a town that feeds them
GRASSLAND = (STEPPE, FARM)
GRASS_SEASON = .5               # when winter grass begins: 0, never; 1, for the whole winter half
WINTER_GRASS = .5               # what a horse gets from it, as a share of what it needs
HORSE_HARDY = 4                 # horses that live through any winter on the grass round a town, with no feed at all

# Farms, in a town that has a warlord. The steward fills one before he opens the next.
FARM_WORKERS = 10               # the most that are any use on one
FARM_FIRST = .4                 # how well one works alone, against the same man in a full crew
FEED_YIELD = .75                # feed grown by a man who would have grown one ration
FARMS = dict(STEPPE=30, FARMLAND=45, FOREST=25, JUNGLE=25, HILLS=25, MOUNTAIN=12, DESERT=15, TUNDRA=12, ICE=2, MARSH=20)
JOBS = ("farm", "feed", "wood", "craft", "build", "study")
CART_WOOD = 20                  # to build one. There is never more than one to a person
RAFT_WOOD = 5                   # a head

# Wood comes from forest and nowhere else.
WOODED = (FOREST, JUNGLE)
CUT_IN, CUT_BY = 2, 1           # wood a man cuts in a day: with the trees at his door, or a march away
WOOD_KEPT = 5                   # a town stops cutting when it has this much a head
WALL_WOOD = 300                 # for the first level; twice that for the second, and so on

# Arms. `arms` in the database are spears: the first thing anybody ever made.
# A town makes one kind at a time. Metal comes from the glass and nowhere else.
MAKING = ("arms", "bows", "shields", "medium", "heavy")
MADE = ("spears", "bows", "shields", "medium armour", "heavy armour")
KIT = ("bows", "shields", "medium", "heavy", "metal")
LABOUR = dict(arms=50, bows=80, shields=60, medium=200, heavy=400)      # days of one man's work
WOOD_IN = dict(arms=1, bows=2, shields=3, medium=0, heavy=0)
METAL_IN = dict(arms=0, bows=0, shields=0, medium=10, heavy=25)
METAL_FIND = 2                  # a digger turns up in a day
BARE_POWER, SPEAR_POWER, BOW_POWER = .5, 1.3, 1.5       # one man in a fight, against GUN_POWER
BOW_WALL = 2.5                  # an archer defending walls
SPEAR_HORSE = .5                # what a spear adds against riders
HORSE_POWER = 1.3               # riders in the open count for this much more. At a wall they are only men
ARMOUR = dict(shields=.2, medium=.35, heavy=.5)         # the share of blows it stops
ARMOUR_GUNS = .7                # the share of that which is no good against guns
ARMOUR_WEIGHT = dict(shields=2, medium=5, heavy=8)      # in rations. It rides on wheels if there is room

# Know-how. It lives in towns, not in warlords: it has to be found out, or
# learnt from people who have it, and then it has to walk home.
SUBJECTS = ("bows", "wagons", "farming", "breeding", "medium", "heavy")
SUBJECT = dict(bows="bows", wagons="wagons", farming="better farming", breeding="horse breeding", medium="medium armour", heavy="heavy armour")
SKILL = dict(bows="make good bows", wagons="build wagons", farming="farm well", breeding="breed horses", medium="make medium armour",
             heavy="make heavy armour")
STUDY_DAYS = dict(bows=500, wagons=800, farming=600, breeding=1500, medium=2000, heavy=5000)       # of one person's time, with no teacher
BEFORE = dict(heavy="medium")   # what must be known first
KNOWN = dict.fromkeys(SUBJECTS, 0)                      # 1: everybody has always known it. For farming: how many levels of it
LESSON_TIME = .2                # with a teacher, as a share of that
LESSON_FEE = .2                 # rations a free town wants, for each day of study it saves you
FARMING_LEVELS = 10             # better farming comes in so many levels, learnt one after another
FARMING_ROOM = 20               # the most there can ever be
FARMING_GAIN = .1               # what each of them adds to the yield of a farm
FARMING_HARDER = 1.25           # each takes so many times longer than the one before
BREEDING_GAIN = 3               # and herds where they know horse breeding
# The chance that a free town of the right sort knows it: bows near forest,
# breeding on grassland, farming on farmland, armour near the glass, wagons anywhere
LORE = dict(bows=.35, wagons=.15, farming=.3, breeding=.25, medium=.3, heavy=.1)
LORE_DEEPER = .5                # that a town which farms well knows one level more, and then one more again
LORE_NEAR = 4                   # marches from the glass that count as near

# What the old world left. Guns per head are the real figures for each country
# (data/guns.csv) times this. Nobody can make another.
OLD_WORLD_LEFT = 0.20
MAKES = ["", "AMERICAN", "LATIN", "EUROPEAN", "AFRICAN", "ASIAN", "PACIFIC"]   # rounds fit only their own make
ROUNDS_PER_GUN = 60             # what lies beside each surviving gun, on average
ROUNDS_A_FIGHT = 20             # what a gun eats in one battle
GUN_POWER = 3.5                 # against 1.3 for a man with a spear and .5 with bare hands
POUCH = 40                      # rounds a gunman carries for nothing
GUN_WEIGHT, ROUNDS_PER_RATION = 4, 50      # beyond that: a cart holds 10 guns or 2,000 rounds

GUN_FIND = .05                  # guns a digger turns up a day on glass, where everyone once had one

# Rounds under each glassed city, laid down when the world is made. Once they are
# dug up there are no more, but for what somebody leaves there.
CITY_CHANCE = .4                # that a city has any. What follows multiplies this, and how many there are
CITY_LAND = dict(AMERICAN=2.5, LATIN=1, EUROPEAN=1, AFRICAN=.5, ASIAN=.4, PACIFIC=1)
CITY_LEAST, CITY_MOST = 100, 3000
ROUNDS_BOX = 20                 # they lie in boxes of so many
ROUNDS_DIG = .001               # chance that one digger finds any one of the boxes left, in a day

SHIPS = 40                      # in the whole world, and nobody can build one
SHIP_MEN, SHIP_CARTS = 150, 60
SHIP_LOAD = 60                  # days of food per head, from your own port
SHIP_COST = 2                   # tenths of a day a cell: five times walking pace
RAFT_LOAD = 5                   # rafts are free, slow, and never leave sight of land
RAFT_COST = 12
RAFT_BUILD = 30                 # tenths of a day to knock one together
MAX_HOPS = 4                    # towns a messenger will try before he gives up looking for you
SPEED_FOOT, SPEED_CART, SPEED_HORSE = 10, 7, 20
FORAGE_CAP = 60                 # rations a day one cell can yield to a band

HEARSAY = 8                     # marches: how far people will walk to a place they only know by name

GRUMBLE_AT, BREAK_AT = 30, 60   # days without word from the warlord

# the verbs of an order slip; each step is (verb, a, n)
GO, HEAD, WAIT, DROP, TALK, STORM, RAID, HOLD, DIG, SETTLE, RETURN, BOARD, ARM, OFFER, FOR = range(1, 16)
CUT, LEARN, TEACH = 17, 18, 19     # the last two: a = which of SUBJECTS
TRADE = 16                      # stewards write this one; players cannot
VERBS = ["", "GO", "HEAD", "WAIT", "DROP", "TALK", "STORM", "RAID", "HOLD", "DIG", "SETTLE", "RETURN", "BOARD", "ARM", "OFFER", "FOR", "TRADE", "CUT", "LEARN", "TEACH"]
MAX_STEPS = 12
SETTLE_MIN = 40
LETTER = 160                    # letters are short: paper is Old World too

FOOD, WOOD, ARMS, GUNS, ROUNDS, FEED, HERD, BOWS, SHIELDS, MEDIUM, HEAVY, METAL = range(1, 13)
FIRST_EXTRA = 13                # up to 20
TEACHING = 24                   # plus which of SUBJECTS: the teaching of it, as something to trade
COLUMN = {FOOD: "food", WOOD: "wood", ARMS: "arms", FEED: "feed", HERD: "horses", BOWS: "bows", SHIELDS: "shields", MEDIUM: "medium", HEAVY: "heavy", METAL: "metal"}
GOODS = ["", "rations", "wood", "spears", "guns", "rounds", "animal feed", "horses", "bows", "shields", "medium armour", "heavy armour", "metal"]
GOODS_WEIGHT = [0, 1, 1, 1, 4, 1 / 50, 1, 0, 1, 2, 5, 8, 1]     # in rations; guns and rounds match GUN_WEIGHT and ROUNDS_PER_RATION. Horses walk

# Resources that need no rules of their own: they lie in towns, are carried,
# dug up, looted, delivered and traded. Add one here and nothing else changes:
# the C64 learns of it from the wordlist. At most eight.
#   name    one word, 9 letters at most
#   weight  in rations. A cart holds 40
#   start   how many a town begins with for every 100 people
#   dig     how many a digger turns up in a day on glass
# e.g. dict(name="medicine", weight=.2, start=5, dig=.05)
EXTRAS = []
WORDS_ROOM = 8000               # bytes a C64 has for it, under its Kernal ROM
SATCHEL_ROOM = 2200             # and for one coded message
UPDATE_ROOM = 12000             # one part of a game update: what a C64 can hold at once
SEAT_ROOM = 500                 # and for the books of the seat

KEEP_DAYS = 15                  # a steward never trades away his last fortnight of food
GIVE_UP = 3                     # caravans lost in a row before a steward stops sending them

BREAD, CROWN, ROAD, THRONE = range(1, 5)
AMBITIONS = {BREAD: "BREAD", CROWN: "CROWN", ROAD: "THE LONG ROAD", THRONE: "THRONE"}

PLAYTEST_APART = (3, 6)          # marches between neighbouring warlords while the playtest setting is on

START = dict(pop=420, food=9000, wood=300, carts=5, arms=60, bows=20, shields=20, horses=8, feed=600, walls=1)


def goods_name(kind):
    if kind >= TEACHING:
        return "the teaching of " + SUBJECT[SUBJECTS[kind - TEACHING]]
    return GOODS[kind] if kind < FIRST_EXTRA else EXTRAS[kind - FIRST_EXTRA]["name"]


def walks(kind):
    """Does it need no cart?"""
    return kind == HERD or kind >= TEACHING


# Know-how is kept as bits, one for each subject, and one more for each level of
# farming past the first. Whoever has a level has all those below it, so putting
# together what two people know is only an OR.

def bit(subject, n=1):
    return 1 << SUBJECTS.index(subject) if n == 1 else 1 << n + 6


def steps(subject):
    """How many levels there are of it."""
    return int(FARMING_LEVELS) if subject == "farming" else 1


def upto(subject, n):
    """The first n levels."""
    return sum(bit(subject, i) for i in range(1, min(int(n), steps(subject)) + 1))


def level(bits, subject):
    """How far somebody has got. 0: he knows nothing of it."""
    return (bits & upto(subject, steps(subject))).bit_count()


def study_days(subject, n):
    """One person's time to work out level n, once he has the one before."""
    return STUDY_DAYS[subject] * (FARMING_HARDER ** (n - 1) if steps(subject) > 1 else 1)


def called(subject, n):
    return f"level {n} of {SUBJECT[subject]}" if steps(subject) > 1 else SUBJECT[subject]


def known_to_all():
    return sum(upto(s, KNOWN[s]) for s in SUBJECTS)


def resource(kind):
    """A trade good by the name it has in CART_HOLDS."""
    return COLUMN.get(kind) or {GUNS: "guns", ROUNDS: "rounds"}.get(kind) or EXTRAS[kind - FIRST_EXTRA]["name"]


def holds(container, what):
    """How much of something fills one of "carts" or "wagons"."""
    table = WAGON_HOLDS if container == "wagons" else CART_HOLDS
    if what not in table:                       # one of EXTRAS: by weight, unless somebody has said
        return table["food"] / next(e["weight"] for e in EXTRAS if e["name"] == what)
    return table[what]


for _e in EXTRAS:
    CART_HOLDS.setdefault(_e["name"], CART_HOLDS["food"] / _e["weight"])
    WAGON_HOLDS.setdefault(_e["name"], WAGON_HOLDS["food"] / _e["weight"])
