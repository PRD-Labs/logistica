# Logistica Ultima: post finem: protocol

The client never receives a coordinate, a distance as data, or a server cell
number. A place is a **handle**, a number private to one warlord, given out in the
order he hears of places. The server resolves it. Geography exists only in the
prose of reports.

All integers are little-endian.

**There is one format, and nothing reads any other.** Orders, reports and the wordlist start with
its number, `VERSION` in `wire.py`, now 1. Raise it with any change to them. A change to updates
or to the cipher needs new first disks.

## Disks

Everything travels on a 35-track `.d64` image, usually attached to an email. A player with
a real C64 is sent the files of the report disk as plain attachments instead, byte for byte
the same, and may send `OUTBOX` alone. The client reads them whether they were saved as
SEQ, PRG or USR.

| disk | files |
|---|---|
| first, from the server | `LOGISTICA` (prg, the splash and loader), `POST FINEM` (prg, the game), `CODEBOOK`, `INBOX` |
| reports, from the server | `INBOX`, and `UPDATE 1`... if his game is not the current one |
| orders, to the server | the player's own disk; only `OUTBOX` is read |

`CODEBOOK` is one line, as typed. `INBOX` and `OUTBOX` are one or more armoured
messages. All three are SEQ files in PETSCII: capitals, digits and punctuation, a
carriage return after each line. The server also reads shifted PETSCII and ASCII.
Report disks repeat satchels the player may have missed, so skip any serial number
already read. Every disk has a different ID, because a 1541 tells disks apart by
nothing else.

## Armour

    +++ LOGISTICA ULTIMA
    040G0 BY3J6 2N1Z0 2Q24G VR0TA ER63E X1
    ...
    +++ ENDS

Base 32, alphabet `0123456789ABCDEFGHJKMNPQRSTVWXYZ`, 30 characters a line. On
reading, O is 0 and I or L is 1. The last two characters check the line: `a`
starts at line number mod 31 (from 1), `b` at 0; for each character value `v`,
`a = (a+v) mod 31`, `b = (b+a) mod 31`. Anything outside the `+++` lines is ignored,
as are leading `>` marks.

## Envelope

`kind u8` (1 orders, 2 report, 4 update, 5 wordlist), `warlord u16`, `tag 8 bytes`, ciphertext.

Speck64/128 in SIV mode. From the 16-byte codebook key, encrypt the blocks
`i,0,0,0,0,0,0,0` for i = 0..3; blocks 0-1 are the MAC key, 2-3 the encryption key.
The tag is CBC-MAC over `kind, warlord, length u16, 0,0,0` and then the zero-padded
text. The keystream for block i is the encryption of the tag with its first u16
XORed with i. In a block, bytes 0-3 are Speck's y and 4-7 its x.

The codebook is `warlord u16` + 14 secret bytes in base 32, plus two check
characters as for line 0. It travels on the first disk and in the letter with it. This is a cipher for
a game: good enough that rivals cannot forge orders, not meant for real secrets.

Order messages carry a sequence number and each one counts once, whoever
mails it. The `From:` address is never trusted.

## Two versions

A player's disk holds two things that change separately:

| | file | number |
|---|---|---|
| the **engine** | the program | `client/BUILD`: goes up when the client's source changes |
| the **wordlist** | `WORDS` | kept in the game's database: goes up when anything in the list changes |

Every order carries both. The server sends whichever is behind, or both.

## Wordlist

The engine has no list of its own of resources, order words, jobs, ambitions, kinds of place,
help pages, or the phrases that reports are written in. `book.py` makes it. It travels as a SEQ
file, not armoured: `WORDS` on a first disk, `NEW WORDS` with later reports, until the
player's orders show that he has it. The engine checks it, keeps it on his disk as `WORDS`, and
takes only a higher number than it has.

`kind u8 = 5, warlord u16, tag 8 bytes`, then, signed but not encrypted: `VERSION u8`, `number
u16`, `length u16` (from `VERSION` to the end), 128 phrases of 12 bytes padded with 0, and records
until a 0. At most 8,000 bytes: it lies in the RAM under the Kernal ROM while the game runs.

A record is `tag, code, kind, flags, next, length of word, length of what follows` (u8 each),
`word`, `reads` (length u8, text). Skip a tag you do not know. In `reads`, `%` stands for the
argument.

| tag | what | kind | flags | next |
|---|---|---|---|---|
| `V` | a step | argument, below | 1 may open a slip, 2 nothing follows; bits 3-7: the step that must come before | the step that must follow |
| `I` | something to take or trade | | 1 has a count, 2 can be traded, 4 said without `TAKE`, 8 on any slip, 16 said after `TAKE` | the most allowed |
| `C` | a slip of one line | argument | | |
| `J` | a job, for `WORK` | what the shares add up to | | |
| `M` | short for several steps, in `reads`: `*` the place, a bar between steps | argument | | |
| `A` | an ambition; `word` is the question to ask | argument | | the key that picks it |
| `K` | a kind of place | its colour | 1 second number is in tens, 2 first number is food, 4 `?` until seen | |
| `H` | a piece of help page `code`, squeezed | | | |
| `D` | who goes if no men are named | | | |

Arguments: 0 none, 1 a place, 2 a direction and days, 3 days, 4 a number or none,
5 a number, 6 so much of an item, 7 a name, 9 shares among the jobs. Records may share
a code: the first with something in `reads` is shown, and the others are other words
for it. Step 20, `EVERY`, belongs to the `OFFER` before it.

## Orders

`VERSION u8`, `client build u16`, `seq u16`, `book u16` (the wordlist the
client has, or 0), `count u8`, and for each order:

| shape | body |
|---|---|
| 1 send | origin u16, items, text, steps |
| 2 band | band number u8, items, steps |
| 3 command | code u8, origin u16, items, `count u8` and that many u16, text |

Items: `count u8`, then `code u8, n u16`. Steps: `count u8` (at most 12), then
`verb u8, a u16, n u16`; a is a handle, a direction 1-8 clockwise from north, or an item
code. Text: length u8, at most 160 bytes. An ambition is a command.

## Reports

`VERSION u8`, `serial u16`, `day u16`, `last orders seq u16`, `seat u16` (0 on the road),
`book u16`, then sections of `tag u8, length u16, data`. Skip a tag you do not know.

`B`, what the seat has, ready to be shown. The client does not know what any of it
means. Entries: `1, label (u8 length), number u24, u8` (not 0: alarm), or `2, colour u8,
text, 0`.

`T`, texts, each ending in 0.

`M`, marks: `kind u8, number u8, handle u16, day u16, a u16, b u16, name (u8 length)`.

| kind | a | b |
|---|---|---|
| 0 gone: strike this party number | | |
| 1 yours | souls | food/10 |
| 2 free (a = 0: hearsay) | souls | fighters |
| 3 rival | souls | |
| 4 depot | rations | |
| 5 band, 6 courier | men | day due |
| 7 glass | | |

In texts, bytes 128 up are phrases from the wordlist. Phrases may be added during a war but
not changed: old reports on players' disks still use them.

## Updates

If the last build a client reported is lower than the one in `build/logistica.d64`, or it has
not reported one yet, every report disk also carries the current game as SEQ files
`UPDATE 1`, `UPDATE 2` and so on, not armoured. Each is at most 12,000 bytes:

| at | |
|---|---|
| 0 | kind u8 = 4, warlord u16, tag 8 bytes, as in the envelope, but what follows is **not** encrypted |
| 11 | build u16 |
| 13 | part u8, parts u8 |
| 15 | file to replace: length u8, name |
| | a piece of the program file |

A client ignores an update whose build is not higher than its own, and reads the turn as
usual. To undo a change, build again: that gets a new, higher number.

The client checks the tag of each part, joins them on the player's own disk as `NEW
GAME`, then deletes the old file and renames the new one.
