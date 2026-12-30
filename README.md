# Logistica Ultima: post finem

A play-by-email game of survival and supply after the end of everything.
The server is Python, the world is a Postgres database, and the client is a
Commodore 64.

**Orders. Reports. Ambition.** You are a warlord with one town and no map.
A turn is one day: as far as a person walks with two days' food on their back.
You send people out with written orders. If they live, they come home and tell
you what they saw. Nothing else ever tells you anything.

| | |
|---|---|
| `docs/MANUAL.md` | how to play; give this to players |
| `docs/PROTOCOL.md` | the coded message, byte by byte |
| `python -m logistica config gui` | change the numbers of one game |
| `server/logistica/rules.py` | the standard value of every number |
| `server/logistica/book.py` | the wordlist: what the C64 is told about the game |
| `build/logistica.d64` | the game disk |

![The opening and main screens on a Commodore 64](docs/screens.png)

## Running a server

Needs Python 3.11+, PostgreSQL 14+ and a mailbox of its own.

    pip install -r server/requirements.txt
    createdb logistica
    export PYTHONPATH=server
    export LOGISTICA_DB="dbname=logistica"
    export LOGISTICA_FROM="warlords@example.org"
    export LOGISTICA_IN="imaps://user:pass@mail.example.org/INBOX"
    export LOGISTICA_OUT="smtps://user:pass@mail.example.org"
    python -m logistica newworld

Percent-encode odd characters in the password. `maildir:/path` works for both
directions too, for a local mail server or for trying things out.

Then two cron jobs. **The second one is the clock of the world: each time it runs,
one turn passes.** Nothing in the game looks at the real date.

    */10 * * * *  python -m logistica mail      # answer the post
    0 6  * * *    python -m logistica turn      # one turn a day, at six

    0 */6 * * *   ...                           # or four turns a day
    0 6  * * 1    ...                           # or one a week

The two never run at once; if they meet, one waits. Every count in the game is
in turns: 60 without word loses a town, and after 90 without orders the server
stops writing to a warlord. Set a pace your players can keep up with.

`status` and `chronicle` show the umpire what is really going on.
A turn is one database transaction: it happens completely or not at all.

## Players

People can register themselves by emailing `JOIN`, or you can do it:

    python -m logistica player add MORGAN --email m@example.org --near PRAGUE
    python -m logistica player add MORGAN --disk morgan.d64

The first emails his first disk, with the game on it. The second makes the same
disk for you to hand over. `player list`, `show`, `codebook`, `rekey`, `email`,
`disk` and `remove` do the rest: `python -m logistica --help`.

`remove` ends that warlord's game for good. `rekey` is for a codebook that got out;
typing the new one into the C64 keeps the campaign.

### Real machines

An emulator reads `.d64` images. A real C64 does not, so somebody has to make the first
floppy. For a player with real hardware:

    python -m logistica player add MORGAN --email m@example.org --real --disk morgan.d64

Copy `morgan.d64` to a floppy and post it to him. That disk is not emailed. From then on
his turns are attached as the plain files his machine reads: `INBOX`, and `UPDATE 1`, `UPDATE
2` when there is a newer game. He saves them from his mail program onto any disk,
his own included, as SEQ or PRG. He sends back just `OUTBOX`, or a disk image.

The server answers the way a player last wrote: an image for an image, files for a
file. `player send MORGAN files` or `disks` sets it by hand. With `--payloads` and in
manual turns, he gets a folder `report-morgan/` instead of `report-morgan.d64`.

### Playtesting

    python -m logistica newworld --playtest PRAGUE
    python -m logistica playtest on PRAGUE          # or for a world you already have
    python -m logistica playtest off

While it is on, every new player starts 3 to 6 marches from another one, with a road
between them, and the whole group stays as tight as the towns allow. The first
starts near the town you name; `NEAR` from anyone after that is ignored. Each
newcomer is told the name of his nearest rival, the town, and roughly which way it
lies. Players already seated do not move. The spacing is `PLAYTEST_APART` in
`rules.py`. Turn it off before a real game.

## Settings for one game

    python -m logistica config gui        # a page in your browser
    python -m logistica config            # a menu in the terminal

The page has a second view, the **tech tree**: what comes from what, with every number on the
link it belongs to. Give heavy armour some wood and a line appears; set a number to 0 and it
goes. In the menu it is `T`.

Both show the same thing: paces, rounds under the glass, farms and their crews, horses, feed, wagons, carts and how much of each thing they hold, wood,
arms and armour, know-how, food, guns, ships, and what a new warlord starts with. The page is served on this
machine only, to whoever has the address it prints, until you press Ctrl-C. For a
server somewhere else, use `--no-browser --port 8064` and the `ssh` line it prints.

From a script:

    python -m logistica config list horse
    python -m logistica config set CART_HOLDS.metal 60 HORSE_EATS 4
    python -m logistica config reset CART_HOLDS.metal
    python -m logistica config export hard.json

Changes count from the next turn. A few settings matter only when a world is made; set
them, then make the world with `newworld --wipe --keep`, or from a file with `newworld --config
hard.json`. A plain `--wipe` goes back to the standard rules.

**Rounds under the glass** are laid down when the world is made, and nothing adds to them but
players' losses. `CITY_CHANCE` is the chance that a city has any. `CITY_LAND.AMERICAN` and the
five like it multiply that for each part of the world, by the make of its guns: Mexico and
Canada count as American, Turkey as Asian. `CITY_LEAST` and `CITY_MOST` bound the number, times
the same multiplier: at 2.5, a most of 3,000 is 7,500. `ROUNDS_DIG` is how easily they are
found: the chance in a day that one digger finds any one of the boxes of 20 that are left. All
but the last matter only for a new world. `status` shows how many are left.

Everything the config programs know is in the game's own database, in the table `setting`:
names, descriptions, limits, standard values and this game's values. The tree is in `tech` and
`tech_link` beside it. `newworld` fills it from
`rules.py` and the list in `settings.py`. To offer another number, add a line there.

## Changing the game

**There are two versions to track: the engine and the wordlist.** The engine is the C64
program. The wordlist is a file beside it with everything it must know about the game:
resources, order words, jobs, ambitions, kinds of place, help, and the phrases of reports.
Most changes touch only the wordlist, and settings can too. Each player gets the new one
with his next reports, and his C64 takes it in without asking. `status` shows both current
numbers, and `player list` shows who has what.

A simple resource, one that is only found, carried, looted and traded, is one line in
`EXTRAS` in `rules.py`:

    EXTRAS = [dict(name="medicine", weight=.2, start=5, dig=.05)]

At most eight. One that *does* something, as food feeds people, also needs its rule written in
`engine.py`. Adding to the end of `EXTRAS` is safe in the middle of a war. Removing or
reordering is not, and towns get their starting stock only when a world is made.

**A new engine goes out by itself too.** Every order disk says which build wrote it. When
that is older than the one in `build/logistica.d64`, his next report disk carries the new game and
his C64 offers to install it. The build number in `client/BUILD` goes up by itself when
`make` finds the client changed: commit it. The splash is not updated, only the game.

**Nothing is carried over from another version.** This is an alpha. When the tables or the list
of settings change, the server refuses the old world until you wipe it. Everyone must join
again, with a new first disk.

    python -m logistica newworld --wipe

`--wipe` ends the old war for good. It drops the game's own tables and nothing else.

## Payloads

A payload is a disk. Every turn packs one for each player, coded so only his
machine can read it, and emails it if he has an address. The first has the game on
it; later ones hold only his reports. Give `turn` a folder to get a copy of each:

    python -m logistica turn --payloads /srv/logistica/payloads

    /srv/logistica/payloads/turn-00078/report-morgan.d64

What went on every disk is kept in the database, so a lost one can be made again:

    python -m logistica player disk MORGAN --send              # the latest, by email
    python -m logistica player disk MORGAN --all --out new.d64 # a whole new first disk

The second is the rescue for somebody whose own disk died: the game, his codebook
and every report so far. Until a player next sends orders, each report disk also
repeats the ones before it, up to eight, in case one went astray.

A player who sends no orders for 90 turns is no longer sent anything until he does.

## Turns by hand

No cron and no email: one folder of disks.

    order-morgan.d64     the player's own disk, orders sealed
    report-morgan.d64    what he gets back

    python -m logistica player add MORGAN --near PRAGUE
    python -m logistica manual reports game/     # everyone's first disk
    python -m logistica manual check game/       # what has come in; does nothing
    python -m logistica manual run game/         # one turn

`run` takes the orders off the disks, passes a day in the database and writes
everybody a new report disk. If a disk cannot be read it stops and does nothing;
`--force` goes on without it. An `OUTBOX` on its own will do too, as `order-morgan.seq`. Used order disks move to `game/done/turn-00079/` with a
copy of the reports. The seal on the orders says whose they are, so any name that
starts with `order` will do.

Manual turns and cron can be mixed on one world, but manual turns email nothing.

## Playing

Email the server:

    JOIN MORGAN NEAR PRAGUE

Back comes a `.d64` disk. Put it in drive 8 of a Commodore 64 or an emulator,
`LOAD"*",8` and `RUN`. It already knows your codebook and has your first reports.
Play from that disk: your campaign is saved on it.

To send orders, seal them with `S` and email that disk to the server. Reports come
back on another disk; press `F` in the game and put it in when asked, then put your
own back. On a real C64 they come as plain files: see "Real machines". With an emulator, detach a disk before you email it, so it is all written.

`tools/d64.py` lists, reads and changes what is on a disk image.

## Building

`make` builds the disk; it needs cc65. `make LOGO=no` leaves out the boot splash. `make test` needs an empty scratch
database named in `LOGISTICA_TEST_DB`, and wipes it. `tools/mapmaker.py`
redraws the world from source data; its header says from where.
It also draws `docs/umpire-map.png`, the world as the server sees it. **Never show a
player.** Git ignores that file, to keep it out of the repository.

## World data

Guns per head: Small Arms Survey, *Civilian Firearms Holdings, 2017*, in
`data/guns.csv`, scaled by `OLD_WORLD_LEFT` in `rules.py`. The six makes follow
continents and are invented.

Forest has regrown over half the farmland where the climate allows it: `FIELDS_LEFT` in
`mapmaker.py`.

Towns, lakes and wetlands: Natural Earth (public domain). Relief: ETOPO, NOAA
(public domain). Climate: Koeppen-Geiger map by Rubel, Brugger, Haslinger and
Auer, doi:10.1127/metz/2016/0816, through kgcpy (BSD).

## Licence

Copyright (C) 2026 phaedra042

Logistica Ultima: post finem is free software: you can redistribute it and/or
modify it under the terms of the GNU General Public License as published by the
Free Software Foundation, either version 3 of the License, or (at your option) any later version.
It comes with no warranty, to the extent the law allows. See `LICENSE`.

**The PRD Labs name and logo are not covered by the GPL.** They belong to PRD Labs,
all rights reserved. `client/art/LICENSE.logo` lists the files they are in. `make
clean` and then `make LOGO=no` build the same game without the logo.

The game disk is built from `client/`. The source data listed under "World data"
keeps its own terms.
