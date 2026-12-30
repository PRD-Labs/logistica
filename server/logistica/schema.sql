-- Copyright (C) 2026 phaedra042
-- SPDX-License-Identifier: GPL-3.0-or-later
-- Logistica Ultima: post finem. The state of the world. All of it.
CREATE TABLE meta (k text PRIMARY KEY, v text NOT NULL);
CREATE TABLE setting (                   -- everything the config programs know. newworld fills it from settings.py
  k text PRIMARY KEY, ord int NOT NULL UNIQUE, section text NOT NULL, about text NOT NULL,
  whole boolean NOT NULL, least double precision NOT NULL, most double precision NOT NULL,
  standard double precision NOT NULL, v double precision NOT NULL,
  fresh boolean NOT NULL DEFAULT false,  -- only matters when a world is made
  under text REFERENCES setting DEFERRABLE INITIALLY DEFERRED,       -- must stay below this other one
  CHECK (v BETWEEN least AND most), CHECK (standard BETWEEN least AND most), CHECK (NOT whole OR v = floor(v)));

CREATE TABLE tech (                      -- the tech tree, for the config programs. newworld fills it too
  k text PRIMARY KEY, ord int NOT NULL UNIQUE, name text NOT NULL, about text NOT NULL);
CREATE TABLE tech_link (                 -- one line of an item's recipe, or (needs null) something about the item itself
  ord int PRIMARY KEY, item text NOT NULL REFERENCES tech, needs text REFERENCES tech,
  setting text REFERENCES setting,       -- the number on it, if it has one. 0 there: the link is not there
  words text NOT NULL,                   -- what the number counts
  CHECK (item <> needs), CHECK (needs IS NOT NULL OR setting IS NOT NULL));
CREATE TABLE terrain (
  id smallint PRIMARY KEY, name text, cost real, farm real, wild real, forage real, hazard real);

CREATE TABLE cell (                      -- land only; a missing id is water
  id int PRIMARY KEY, terrain smallint NOT NULL REFERENCES terrain, landmass int NOT NULL,
  lat real NOT NULL, lon real NOT NULL);

CREATE TABLE ruin (cell int PRIMARY KEY REFERENCES cell, name text NOT NULL, per100 real NOT NULL, make int NOT NULL,   -- what the glass was called
  rounds jsonb NOT NULL DEFAULT '{}');     -- {make: rounds} still under it. None grow back

CREATE TABLE warlord (
  id int PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
  name text NOT NULL, email text,       -- no email: the umpire hands him his payloads
  key bytea NOT NULL, seat int,
  joined int NOT NULL, last_order_day int NOT NULL,
  party int,                             -- not null: he is on the road with this party, and seat is where he left
  rally int,                             -- where he said he could be found
  confirmed boolean NOT NULL DEFAULT false, alive boolean NOT NULL DEFAULT true,
  renown int NOT NULL DEFAULT 0, last_seq int NOT NULL DEFAULT 0, serial int NOT NULL DEFAULT 0,
  files boolean NOT NULL DEFAULT false,  -- a real C64: send him plain files, not .d64 images
  client int,                            -- the build of the game his C64 last said it runs; null: not a word yet
  book int NOT NULL DEFAULT 0,           -- the wordlist his C64 last said it had
  amb_kind smallint NOT NULL DEFAULT 0, amb_n int NOT NULL DEFAULT 0,
  amb_cell int, amb_prize int NOT NULL DEFAULT 0, amb_day int NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX one_living_warlord_per_address ON warlord (lower(email)) WHERE alive;

CREATE TABLE place (
  id int PRIMARY KEY REFERENCES cell, name text NOT NULL, kind text NOT NULL,   -- town, camp
  owner int REFERENCES warlord,
  pop double precision NOT NULL, food double precision NOT NULL, wood double precision NOT NULL DEFAULT 0, arms double precision NOT NULL DEFAULT 0,
  bows double precision NOT NULL DEFAULT 0, shields double precision NOT NULL DEFAULT 0, medium double precision NOT NULL DEFAULT 0,
  heavy double precision NOT NULL DEFAULT 0, metal double precision NOT NULL DEFAULT 0,
  making int NOT NULL DEFAULT 0,         -- which of rules.MAKING the armourers are at
  carts int NOT NULL DEFAULT 0, timber real NOT NULL DEFAULT 0,     -- wood a man can cut in a day; 0: no forest within a march
  horses double precision NOT NULL DEFAULT 0, feed double precision NOT NULL DEFAULT 0, wagons int NOT NULL DEFAULT 0,
  pasture boolean NOT NULL DEFAULT false,                          -- grass within a march
  walls int NOT NULL DEFAULT 0, guard int NOT NULL DEFAULT 0,
  works double precision NOT NULL DEFAULT 0,
  work_farm int NOT NULL DEFAULT 7, work_feed int NOT NULL DEFAULT 1, work_wood int NOT NULL DEFAULT 1,
  work_craft int NOT NULL DEFAULT 0, work_build int NOT NULL DEFAULT 1, work_study int NOT NULL DEFAULT 0,
  knows int NOT NULL DEFAULT 0,          -- bits: see rules.bit
  study int NOT NULL DEFAULT -1,         -- which one they are at, or -1
  studied double precision[] NOT NULL DEFAULT '{0,0,0,0,0,0}',       -- days of work put into each
  grudge int[] NOT NULL DEFAULT '{}',    -- warlords who have raided them: these are taught nothing
  gear jsonb NOT NULL DEFAULT '{}',      -- {make: [guns, rounds]}
  stores jsonb NOT NULL DEFAULT '{}',    -- {number in rules.EXTRAS: how many}
  per100 real NOT NULL DEFAULT 0, make int NOT NULL DEFAULT 1,
  belief int,                            -- where the steward THINKS the warlord is
  last_word int NOT NULL DEFAULT 0, hungry int NOT NULL DEFAULT 0,
  CHECK (work_farm + work_feed + work_wood + work_craft + work_build + work_study = 10),
  CHECK (pop >= 0 AND food >= 0 AND wood >= 0 AND least(arms, bows, shields, medium, heavy, metal) >= 0 AND carts >= 0 AND horses >= 0 AND feed >= 0 AND wagons >= 0 AND guard >= 0));
CREATE INDEX ON place (owner);

CREATE TABLE depot (                     -- food buried by the road
  cell int REFERENCES cell, owner int REFERENCES warlord, food double precision NOT NULL CHECK (food >= 0),
  PRIMARY KEY (cell, owner));

CREATE TABLE party (                     -- everyone on the road
  id int PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
  owner int REFERENCES warlord,          -- null: raiders
  num int NOT NULL DEFAULT 0,            -- the number the warlord knows them by
  kind text NOT NULL,                    -- courier, band, raiders
  plan jsonb NOT NULL DEFAULT '[]', pc int NOT NULL DEFAULT 0,   -- the order slip, and how far down it they are
  men int NOT NULL, arms int NOT NULL DEFAULT 0, carts int NOT NULL DEFAULT 0,
  bows int NOT NULL DEFAULT 0, shields int NOT NULL DEFAULT 0, medium int NOT NULL DEFAULT 0, heavy int NOT NULL DEFAULT 0,
  metal double precision NOT NULL DEFAULT 0,
  food double precision NOT NULL DEFAULT 0, wood double precision NOT NULL DEFAULT 0, mounted boolean NOT NULL DEFAULT false,
  horses int NOT NULL DEFAULT 0, wagons int NOT NULL DEFAULT 0, feed double precision NOT NULL DEFAULT 0,
  lore int NOT NULL DEFAULT 0,           -- know-how in their heads, like place.knows
  thin int NOT NULL DEFAULT 0,           -- days the horses have had nothing
  gear jsonb NOT NULL DEFAULT '{}', stores jsonb NOT NULL DEFAULT '{}',
  pack int NOT NULL DEFAULT 2,           -- days of food each back is told to carry
  boat int NOT NULL DEFAULT 0, ship int, -- 0 on foot, 1 may raft, 2 has a ship
  belief int, hops int NOT NULL DEFAULT 0,
  origin int NOT NULL, cell int NOT NULL, target int NOT NULL, target_party int,
  path int[] NOT NULL, step int NOT NULL DEFAULT 0, progress double precision NOT NULL DEFAULT 0,
  leg text NOT NULL DEFAULT 'out',       -- out, hold, back
  leg_from int NOT NULL DEFAULT 0,       -- day this leg began
  hunger int NOT NULL DEFAULT 0, until_day int NOT NULL DEFAULT 0,
  orders jsonb, letter text,
  route int, goods jsonb,                -- a trade caravan, and what is on its carts
  halted text,                           -- why this leg will end early
  sent int NOT NULL, due int NOT NULL);
CREATE INDEX ON party (cell);

CREATE TABLE ship (id int PRIMARY KEY, name text NOT NULL, cell int NOT NULL, crew int);
CREATE INDEX ON ship (cell);

CREATE TABLE route (                     -- a bargain between two warlords, walked by a's people
  id int PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
  a int NOT NULL REFERENCES warlord, a_town int NOT NULL, b int NOT NULL REFERENCES warlord, b_town int NOT NULL,
  give int NOT NULL, give_make int NOT NULL, give_n int NOT NULL,
  want int NOT NULL, want_make int NOT NULL, want_n int NOT NULL,
  every int NOT NULL,                    -- days between caravans; 0 = just once
  open boolean NOT NULL DEFAULT false,   -- a's steward is sending
  willing boolean NOT NULL DEFAULT false, -- b's steward is receiving
  next_day int NOT NULL DEFAULT 0, party int, due int NOT NULL DEFAULT 0, lost int NOT NULL DEFAULT 0);

CREATE TABLE report (                    -- knowledge, and whose satchel it is in
  id int PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
  warlord int NOT NULL REFERENCES warlord, seen int NOT NULL,
  carrier int REFERENCES party ON DELETE SET NULL,
  text text NOT NULL DEFAULT '', marks jsonb NOT NULL DEFAULT '[]',
  at int,                                -- or lying unread in a town, waiting for him
  delivered int, mailed boolean NOT NULL DEFAULT false);
CREATE INDEX ON report (carrier);
CREATE INDEX ON report (warlord) WHERE delivered IS NOT NULL AND NOT mailed;

CREATE TABLE known (                     -- each warlord's private numbering of the places he has heard of.
  warlord int NOT NULL REFERENCES warlord, h int NOT NULL,     -- the client only ever sees h
  cell int NOT NULL, name text NOT NULL,
  seen boolean NOT NULL DEFAULT false,   -- someone of his has stood there and got home
  ours boolean NOT NULL DEFAULT false, PRIMARY KEY (warlord, h), UNIQUE (warlord, cell));

CREATE TABLE expected (                  -- who the clerk is watching the road for; built ONLY from what was
  warlord int NOT NULL REFERENCES warlord, num int NOT NULL,   -- delivered, so it can never betray a death
  due int NOT NULL, cell int NOT NULL, name text NOT NULL, PRIMARY KEY (warlord, num));

CREATE TABLE payload (                   -- every satchel ever packed, unsealed, so it can be sealed again
  warlord int NOT NULL REFERENCES warlord, serial int NOT NULL, day int NOT NULL, plain bytea NOT NULL,
  PRIMARY KEY (warlord, serial));
CREATE INDEX ON payload (day);

CREATE TABLE orders (
  id int PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
  warlord int NOT NULL REFERENCES warlord, seq int NOT NULL, received timestamptz NOT NULL DEFAULT now(),
  body jsonb NOT NULL, done_day int, UNIQUE (warlord, seq));

CREATE TABLE inbox (message_id text PRIMARY KEY, received timestamptz NOT NULL DEFAULT now(), outcome text);
CREATE TABLE outbox (
  id int PRIMARY KEY GENERATED ALWAYS AS IDENTITY, to_addr text NOT NULL, subject text NOT NULL,
  body text NOT NULL,
  disk jsonb,                            -- {warlord, first, last, starter}: the .d64 to make and attach when it goes
  created timestamptz NOT NULL DEFAULT now(), sent timestamptz);

CREATE TABLE chronicle (                 -- the umpire's eyes only
  id int PRIMARY KEY GENERATED ALWAYS AS IDENTITY, day int NOT NULL, warlord int, text text NOT NULL);
