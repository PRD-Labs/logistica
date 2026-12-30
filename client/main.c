/* Copyright (C) 2026 phaedra042
 * SPDX-License-Identifier: GPL-3.0-or-later */
/* Logistica Ultima: post finem - the warlord's table, for the Commodore 64.
 *
 * Writes orders, reads reports, knows nothing. There is no map in here and
 * no position is ever sent to it: a place is a name and a private number.
 * Paper and a pencil are part of the game.
 *
 * It does not know the rules either. Resources, order words, jobs, ambitions,
 * kinds of place, the help pages and the phrases that reports are written in
 * are the wordlist (server/logistica/book.py). It is a file of its own on the
 * player's disk, WORDS, and has its own version: the server replaces it without
 * touching this program. While the game runs it lies under the Kernal ROM. What the seat has in store
 * arrives ready to be shown. Do not teach this program what anything means.
 */
#include "ascii.h"
#include <cbm.h>
#include <peekpoke.h>
#include <string.h>
#include <stdlib.h>
#include "gen.h"

typedef unsigned char u8;
typedef unsigned int u16;
typedef unsigned long u32;

void __fastcall__ speck(const u8 *rk);
extern u8 sx[4], sy[4], gl[8];
#pragma zpsym("sx")
#pragma zpsym("sy")
void font_on(void);
u8 __fastcall__ seek(u8 tag);
void __fastcall__ grab(u8 n);
void nmi_safe(void);
extern u8 *up, *ud;
#pragma zpsym("up")
#pragma zpsym("ud")
void __fastcall__ rom_glyph(u8 code);

#define SCR ((u8 *)0x0400)
#define COL ((u8 *)0xD800)
enum { BLACK, WHITE, RED, CYAN, PURPLE, GREEN, BLUE, YELLOW, ORANGE, BROWN, PINK, DGREY, GREY, LGREEN, LBLUE, LGREY };
#define INK LGREY
#define HOT YELLOW
#define DIM DGREY

/* keys, as GETIN gives them */
#define K_RET 13
#define K_DEL 20
#define K_DOWN 17
#define K_UP 145
#define K_BACK 95          /* left arrow */

enum { SEND = 1, BAND, COMMAND };                                   /* shapes of a slip */
enum { NONE, WHERE, WAY, DAYS, MAYBE, NUMBER, GOOD, NAME, SHARES = 9 };     /* kinds of argument */
#define S_FIRST 1                           /* flags of a step; bits 3-7: the one before */
#define S_LAST 2
#define I_COUNTED 1                         /* of an item */
#define I_TRADED 2
#define I_ALONE 4
#define I_ANYORDER 8
#define I_TAKEN 16
#define P_TENFOLD 1                         /* of a kind of place */
#define P_STORE 2
#define P_DOUBT 4
enum { M_GONE, M_OWN, M_FREE, M_RIVAL, M_DEPOT, M_BAND, M_COURIER, M_RUIN };

/* ---- what is saved to disk: file CAMPAIGN ---------------------------- */
typedef struct { u8 kind, num; u16 h, day, a, b; char name[15]; } Mark;
#define MAXMARK 150
#define JSIZE 5600
#define QSIZE 900
struct Campaign {
    char magic[4];
    u8 key[16];                 /* offset 4; first two bytes are the warlord number */
    u16 serial;                 /* offset 20 */
    u16 seq;                    /* offset 22 */
    u16 day, ack, seat;
    u16 books;                              /* how long the seat's books are */
    u8 nmark, nq; u16 qlen, jlen, unread;
    u8 seatbook[SEAT_ROOM];                 /* what the seat has, as it came */
    Mark mark[MAXMARK];
    u8 q[QSIZE];                /* sealed when full or when told: [len][order]... */
    u8 j[JSIZE];                /* reports: [day lo][day hi][squeezed text][0]... */
};
/* One block of memory, so that an update can use all of it: see update() */
static struct { struct Campaign c; u8 e[SATCHEL_ROOM]; } A;
#define C A.c
#define env A.e                             /* the message being read or written */
typedef char a_part_fits[(sizeof(A) >= UPDATE_ROOM) * 2 - 1];

static u8 dev = 8;
static u16 envlen;
static u8 me[2];                            /* our number, for when C is not there */
static u8 rkmac[108], rkenc[108];
static char line[42];
static u8 row, ink = INK;
static u8 printing;

static const char alpha[] = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
static const char *const dirs[] = { "north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west" };

/* ---- screen ----------------------------------------------------------- */
static u8 __fastcall__ code(u8 c)
{
    if (c >= 0x61 && c < 0x7B) return c - 0x60;
    if (c == 0x40) return 0;
    if (c >= 0x5B && c < 0x60) return c - 0x40;
    return c;
}
static void at(u8 x, u8 y, const char *s, u8 col)
{
    static u8 *p; static u8 *k; static u8 c;
    p = SCR + y * 40 + x; k = COL + y * 40 + x;
    while ((c = *s++) != 0) { *p++ = code(c); *k++ = col; }
}
static void num(u8 x, u8 y, u16 n, u8 col)
{
    static char b[7];
    utoa(n, b, 10); at(x, y, b, col);
}
static void atn(u8 x, u8 y, const char *s, u8 n, u8 col)     /* at, for a string with a length */
{
    static char b[40];
    if (n > 39) n = 39;
    memcpy(b, s, n); b[n] = 0; at(x, y, b, col);
}
static void wipe(u8 from, u8 to)
{
    memset(SCR + from * 40, 32, (to - from) * 40);
    memset(COL + from * 40, INK, (to - from) * 40);
}
static void bar(const char *title)
{
    static u8 i;
    wipe(0, 25);
    at(1, 0, title, WHITE);
    if (C.day) { at(33, 0, "day", WHITE); num(37, 0, C.day, WHITE); }
    for (i = 0; i < 40; ++i) { SCR[i] |= 0x80; COL[i] = GREEN; }
}
static void foot(const char *s) { wipe(24, 25); at(1, 24, s, LGREEN); }

static void beep(u8 hi, u8 n)
{
    static u16 w;
    POKE(0xD418, 12); POKE(0xD405, 9); POKE(0xD406, 0);
    POKE(0xD401, hi); POKE(0xD404, 0x11);
    for (w = 0; w < (u16)n << 7; ++w) {}
    POKE(0xD404, 0x10);
}
static u8 key(void)
{
    static u8 k;
    while ((k = cbm_k_getin()) == 0) {}
    if (k >= 0xC1 && k <= 0xDA) k &= 0x7F;
    return k;
}
static void say(const char *s) { foot(s); }
static void moan(const char *s) { foot(s); memset(COL + 24 * 40, PINK, 40); beep(8, 40); }
static u8 sure(const char *s) { foot(s); return key() == 'Y'; }

/* line input at row y; returns 0 if abandoned */
static u8 ask(u8 x, u8 y, u8 max)
{
    static u8 n, k, *p;
    n = 0; p = SCR + y * 40 + x;
    memset(p, 32, max + 1); memset(COL + y * 40 + x, WHITE, max + 1);
    for (;;) {
        p[n] = 160;
        k = key();
        p[n] = 32;
        if (k == K_RET) { line[n] = 0; return 1; }
        if (k == K_BACK) { line[0] = 0; return 0; }
        if (k == K_DEL) { if (n) p[--n] = 32; }
        else if (k >= 32 && k < 0x5E && n < max) { line[n] = k; p[n++] = code(k); }
    }
}

/* ---- running text: word wrap to the screen or the printer ------------- */
static char word[40];
static u8 wl, tx, top, bottom, spill;
static void newline(void)
{
    if (printing) cbm_k_bsout(13);
    tx = 0; ++row;
}
static void flushword(void)
{
    static u8 i, c;
    if (!wl) return;
    if (tx + wl > 38) newline();
    word[wl] = 0;
    if (printing) {
        for (i = 0; i < wl; ++i) {
            c = word[i];                                    /* ASCII to printer PETSCII */
            if (c >= 0x61 && c < 0x7B) c -= 0x20; else if (c >= 0x41 && c < 0x5B) c += 0x80;
            cbm_k_bsout(c);
        }
        if (tx + wl < 38) cbm_k_bsout(' ');
    } else if (row >= top && row < bottom) at(tx + 1, row, word, ink);
    else if (row >= bottom) spill = 1;
    tx += wl + 1; wl = 0;
}
static void __fastcall__ out(u8 c)
{
    if (c == ' ') flushword();
    else if (c == 10) { flushword(); newline(); }
    else if (c == 1) { flushword(); ink = ink == HOT ? INK : HOT; }
    else { word[wl++] = c; if (wl == 38) flushword(); }
}
static void outs(const char *s) { while (*s) out(*s++); }
static void outn(u16 n) { static char b[7]; utoa(n, b, 10); outs(b); }
/* ---- the wordlist, under the ROM -------------------------------------------
 * form 1, version 2, length 2, then 128 phrases of 12 bytes, then records */
#define WORDS ((u8 *)0xE000)
#define PHRASES (WORDS + 5)
#define RECORDS (PHRASES + 128 * 12)
static u16 wordver;                         /* 0: there is none */
static void outc(u8 c)                      /* a letter, or a phrase from 128 up */
{
    static char ph[12]; static const char *s;
    if (!(c & 0x80)) { out(c); return; }
    up = PHRASES + (c & 0x7F) * 12; ud = (u8 *)ph; grab(12);
    for (s = ph; *s; ++s) out(*s);
}
static const u8 *unsqueeze(const u8 *p)
{
    static u8 c;
    while ((c = *p++) != 0) outc(c);
    flushword();
    return p;
}

/* ---- the codebook: Speck64/128 in SIV mode, twin of server/cipher.py -- */
static void schedule(const u8 *k, u8 *rk)
{
    static u32 l[3], a, n; static u8 i, m;
    memcpy(&a, k, 4); memcpy(l, k + 4, 12);
    for (i = 0; i < 27; ++i) {
        memcpy(rk, &a, 4); rk += 4;
        m = i % 3;
        n = l[m];
        n = ((n >> 8) | (n << 24)) + a; n ^= i;
        l[m] = n;
        a = ((a << 3) | (a >> 29)) ^ n;
    }
}
static void makekeys(void)
{
    static u8 d[32], i;
    me[0] = C.key[0]; me[1] = C.key[1];
    schedule(C.key, rkmac);
    for (i = 0; i < 4; ++i) {
        memset(sy, 0, 4); memset(sx, 0, 4); sy[0] = i;
        speck(rkmac);
        memcpy(d + i * 8, sy, 4); memcpy(d + i * 8 + 4, sx, 4);
    }
    schedule(d, rkmac); schedule(d + 16, rkenc);
}
static void mix(const u8 *p, u16 left)
{
    static u8 i;
    for (i = 0; i < 4; ++i) { if (i < left) sy[i] ^= p[i]; if (i + 4 < left) sx[i] ^= p[i + 4]; }
}
/* env: kind, warlord(2), tag(8), text. Leaves the tag in t. */
static u8 t[8];
static u8 *msg;
static void macstart(const u8 *h, u16 n)    /* h: kind and warlord. n: how much text will come */
{
    memset(sy, 0, 4); memset(sx, 0, 4);
    sy[0] = h[0]; sy[1] = h[1]; sy[2] = h[2]; sy[3] = n; sx[0] = n >> 8;
    speck(rkmac);
}
static void macmore(const u8 *p, u16 n)     /* in eights, but for the last */
{
    static u16 i;
    for (i = 0; i < n; i += 8) { mix(p + i, n - i); speck(rkmac); }
}
static void macend(void) { memcpy(t, sy, 4); memcpy(t + 4, sx, 4); }
static void mactag(void)
{
    static u16 n;
    n = envlen - 11;
    macstart(msg, n); macmore(msg + 11, n); macend();
}
static void ctr(void)
{
    static u16 i, n; static u8 j, *p;
    p = env + 11; n = envlen - 11;
    for (i = 0; n; ++i) {
        memcpy(sy, env + 3, 4); memcpy(sx, env + 7, 4);
        sy[0] ^= i; sy[1] ^= i >> 8;
        speck(rkenc);
        for (j = 0; j < 8 && n; ++j, --n) *p++ ^= j < 4 ? sy[j] : sx[j - 4];
    }
}

/* ---- letter groups ----------------------------------------------------- */
static u8 ca, cb;
static void check(u8 v)
{
    ca += v; while (ca >= 31) ca -= 31;
    cb += ca; if (cb >= 31) cb -= 31;
}
static u8 val(u8 c)
{
    static u8 i;
    if (c == 'O') return 0;
    if (c == 'I' || c == 'L') return 1;
    for (i = 0; i < 32; ++i) if (alpha[i] == c) return i;
    return 255;
}
static u8 lineno, inmsg, ll; static char lb[82];
static u16 bits; static u8 nbits;
static void startmsg(void) { envlen = 0; bits = 0; nbits = 0; lineno = 0; inmsg = 1; }
/* one line of code in lb[0..ll-1]; 0 if it does not check */
static u8 codeline(void)
{
    static u8 i, n, v; static u8 w[82];
    n = 0;
    for (i = 0; i < ll; ++i) {
        v = lb[i];
        if (v == ' ' || v == '-') continue;
        if ((v = val(v)) == 255) return 0;
        w[n++] = v;
    }
    if (n < 3) return 0;
    n -= 2;
    ca = (lineno + 1) % 31; cb = 0;
    for (i = 0; i < n; ++i) check(w[i]);
    if (ca != w[n] || cb != w[n + 1]) return 0;
    ++lineno;
    for (i = 0; i < n; ++i) {
        bits = (bits << 5) | w[i]; nbits += 5;
        if (nbits >= 8) { nbits -= 8; if (envlen < sizeof env - 1) env[envlen++] = bits >> nbits; bits &= (1 << nbits) - 1; }
    }
    return 1;
}

/* ---- disk --------------------------------------------------------------- */
static char dosmsg[41];
/* Channel 15 stays open for good: closing it makes a 1541 close every other
 * file as well. Sends a command and returns the drive's error number. */
static u8 dos(const char *cmd)
{
    static int n;
    POKE(0x90, 0);              /* the Kernal leaves the last end-of-file standing in ST */
    if (*cmd) { strcpy(dosmsg, cmd); n = strlen(cmd); dosmsg[n] = 13; cbm_write(15, dosmsg, n + 1); }      /* as BASIC does */
    n = cbm_read(15, dosmsg, 40);
    POKE(0x90, 0);              /* and it would stop the next read or write dead */
    if (n < 2) { strcpy(dosmsg, "No answer from the drive."); return 255; }
    dosmsg[n] = 0;
    if (dosmsg[n - 1] == 13) dosmsg[n - 1] = 0;
    return (dosmsg[0] - '0') * 10 + dosmsg[1] - '0';
}
static u8 create(const char *name)          /* open name for writing on 2 */
{
    static char b[24];
    strcpy(b, "S0:"); strcat(b, name); dos(b);
    strcpy(b, "0:"); strcat(b, name); strcat(b, ",S,W");
    cbm_open(2, dev, 2, b);
    return dos("");
}
/* A mail program on the C64 may have saved a file from the server as SEQ, PRG
 * or USR. It is the same inside. */
static u8 opened(const char *name)
{
    static char b[24]; static u8 i;
    for (i = 0; i < 3; ++i) {
        strcpy(b, "0:"); strcat(b, name); strcat(b, ",S,R");
        b[strlen(b) - 3] = "SPU"[i];
        cbm_open(2, dev, 2, b);
        if (!dos("")) return 1;
        cbm_close(2);
        if (dosmsg[0] != '6' || dosmsg[1] != '4') break;       /* 64: file type mismatch */
    }
    return 0;
}
/* Report disks come and go; the campaign lives on the player's own. Do not
 * write until that one is in the drive. */
static u8 settled;                          /* is there a CAMPAIGN somewhere yet? */
static u8 ours(void)                        /* is our campaign on the disk in the drive? */
{
    static u8 b[22]; static int n;
    if (!opened("CAMPAIGN") && !opened("CAMPAIGN.NEW")) return 0;
    n = cbm_read(2, b, 22); cbm_close(2);
    return n == 22 && b[4] == me[0] && b[5] == me[1];
}
static u8 mine(u8 only)                     /* only: no other disk will do */
{
    for (;;) {
        dos("I0");                          /* look again: it may be a different disk */
        if ((!settled && !only) || ours()) return 1;
        moan(only ? "Put your OWN disk in. Press a key." : "Put your OWN disk in. RETURN, or N new");
        if (key() == 'N' && !only) return 1;        /* carry on from this disk instead */
    }
}
static u8 save(void)
{
    static u8 e;
    mine(0);
    say("Writing CAMPAIGN...");
    /* write the new one first, so a pulled plug never costs you the war */
    e = create("CAMPAIGN.NEW");
    if (!e) {
        /* the journal is last and only as long as it needs to be */
        u16 n = sizeof C - JSIZE + C.jlen;
        if (cbm_write(2, &C, n) != (int)n) e = 254;
    }
    cbm_close(2);
    if (!e) e = dos("");
    if (e) { moan(dosmsg); key(); return 0; }
    dos("S0:CAMPAIGN");
    dos("R0:CAMPAIGN=CAMPAIGN.NEW");
    settled = 1;
    return 1;
}
static u8 load(void)
{
    static int n; static u8 *p;
    if (!opened("CAMPAIGN") && !opened("CAMPAIGN.NEW")) return 0;
    p = (u8 *)&C;
    do { n = cbm_read(2, p, 254); if (n > 0) p += n; } while (n == 254);     /* a short read is the end of the file */
    cbm_close(2);
    if (memcmp(C.magic, "LUP", 4)) { memset(&C, 0, sizeof C); return 0; }
    makekeys();
    settled = 1;
    return 1;
}

/* ---- names ---------------------------------------------------------------- */
static Mark *byh(u16 h)
{
    static Mark *m, *e;
    e = C.mark + C.nmark;
    for (m = C.mark; m < e; ++m) if (!m->num && m->h == h) return m;
    return 0;
}
static const char *nameof(u16 h) { static Mark *m; m = byh(h); return m ? m->name : "On the road"; }
static Mark *byname(const char *s)
{
    static Mark *m, *e; static u8 n;
    e = C.mark + C.nmark; n = strlen(s);
    if (!n) return 0;
    for (m = C.mark; m < e; ++m) if (!m->num && !strcmp(m->name, s)) return m;
    for (m = C.mark; m < e; ++m) if (!m->num && !strncmp(m->name, s, n)) return m;
    return 0;
}
static void learn(const Mark *k)
{
    static Mark *m, *e, *old;
    e = C.mark + C.nmark; old = 0;
    for (m = C.mark; m < e; ++m) {
        if (k->num ? m->num == k->num : (!m->num && m->h == k->h)) break;
        if (!m->num && m->kind != M_OWN && (!old || m->day < old->day)) old = m;
    }
    if (k->kind == M_GONE) {
        if (m < e) { --C.nmark; memmove(m, m + 1, (u8 *)(e - 1) - (u8 *)m); }
        return;
    }
    if (m < e) {
        if (m->day > k->day) return;                 /* older news than we have */
        if (!k->a && !k->num && m->a && k->kind == m->kind) return;   /* hearsay about somewhere we have seen */
    } else if (C.nmark < MAXMARK) ++C.nmark;
    else if (old) m = old;
    else return;
    *m = *k;
}

/* ---- reading a satchel ----------------------------------------------------- */
static u8 *rp;
static u8 g8(void) { return *rp++; }
static u16 g16(void) { static u16 v; v = rp[0] | (u16)rp[1] << 8; rp += 2; return v; }

static void journal(const u8 *s, u16 n)     /* n includes the closing zero */
{
    static u16 cut;
    while (C.jlen + n + 2 > JSIZE) {
        cut = 3 + strlen((char *)C.j + 2);
        memmove(C.j, C.j + cut, C.jlen - cut);
        C.jlen -= cut;
        C.unread = C.unread > cut ? C.unread - cut : 0;
    }
    C.j[C.jlen] = C.day; C.j[C.jlen + 1] = C.day >> 8;
    memcpy(C.j + C.jlen + 2, s, n);
    C.jlen += n + 2;
}
/* ---- looking things up in the wordlist ---------------------------------------- */
typedef struct {
    u8 *at;                                 /* where it is up there */
    u8 tag, code, kind, flags, next, len, rest; char word[84];      /* then: length, how it reads */
} Rec;
#define SHOW(r) ((u8 *)(r)->word + (r)->len)
#define SLOTS 7                             /* so many records can be in use at a time */
static Rec slot[SLOTS]; static u8 si;
static Rec *newslot(void) { if (++si == SLOTS) si = 0; return slot + si; }
static const Rec *fetchrec(Rec *r, u8 *at)
{
    r->at = at;
    up = at; ud = &r->tag; grab(7);
    if (r->rest) { up = at + 7; ud = (u8 *)r->word; grab(r->rest > 84 ? 84 : r->rest); }
    return r;
}
static const Rec *find(u8 tag, const Rec *r)        /* the next one after r, in its place; 0: from the start */
{
    static Rec *q;
    if (r) { q = (Rec *)r; up = r->at + 7 + r->rest; } else { q = newslot(); up = RECORDS; }
    return seek(tag) ? fetchrec(q, up) : 0;
}
static const Rec *coded(u8 tag, u8 c)
{
    static const Rec *r;
    for (r = find(tag, 0); r; r = find(tag, r)) if (r->code == c) return r;
    return 0;
}
/* Read a wordlist from the disk to its place. check: is it really from the server? */
static u8 whead[11];
static u8 words(const char *name, u8 check)
{
    static u8 b[128], ok; static u16 got_, len, ver; static int k;
    if (!opened(name)) return 0;
    got_ = 0; len = 0; ok = 0;
    if (cbm_read(2, whead, 11) == 11 && whead[0] == 5 && whead[1] == me[0] && whead[2] == me[1])
        while ((k = cbm_read(2, b, 128)) > 0) {
            if (!got_) {
                len = b[3] | (u16)b[4] << 8; ver = b[1] | (u16)b[2] << 8;
                if (b[0] != VERSION || len < 1550 || len > WORDS_ROOM) break;
                if (check) macstart(whead, len);
            }
            if (k > len - got_) k = len - got_;
            if (check) macmore(b, k);
            memcpy(WORDS + got_, b, k);
            if ((got_ += k) == len) { ok = 1; break; }
        }
    cbm_close(2);
    if (ok && check) { macend(); ok = !memcmp(t, whead + 3, 8); }
    if (ok) wordver = ver;
    else if (got_) { wordver = 0; RECORDS[0] = 0; }
    return ok;
}
static u8 keepwords(void)                   /* and from its place to the player's own disk */
{
    static u8 b[64], n, e; static u16 i, len;
    mine(0);
    say("Writing WORDS...");
    up = WORDS + 3; ud = (u8 *)&len; grab(2);
    e = create("WORDS.NEW");
    if (!e) {
        cbm_write(2, whead, 11);
        for (i = 0; i < len; i += n) {
            n = len - i > 64 ? 64 : len - i;
            up = WORDS + i; ud = b; grab(n);
            if (cbm_write(2, b, n) != n) break;
        }
    }
    cbm_close(2);
    if (!e) e = dos("");
    if (e) { moan(dosmsg); key(); return 0; }
    dos("S0:WORDS"); dos("R0:WORDS=WORDS.NEW");
    return 1;
}

enum { R_OK, R_BAD, R_OLD, R_NOTOURS, R_GAP, R_NEWER };
static u8 satchel(void)                     /* a whole message is in env */
{
    static u16 v; static u8 i, gap, tag; static Mark k; static u8 *end, *p;
    if (envlen < 20 || env[0] != 2) return R_NOTOURS;
    if (env[1] != C.key[0] || env[2] != C.key[1]) return R_NOTOURS;
    ctr(); mactag();
    if (memcmp(t, env + 3, 8)) return R_BAD;
    end = env + envlen;
    *end = 0;
    if (env[11] != VERSION) return R_NEWER;
    rp = env + 12;
    v = g16();
    if (v <= C.serial) return R_OLD;
    gap = C.serial && v != C.serial + 1;
    C.serial = v;
    C.day = g16(); C.ack = g16();
    if (C.ack > C.seq) C.seq = C.ack;      /* a new disk for an old war: carry on numbering */
    C.seat = g16(); g16();
    if (C.unread == 0xFFFF) C.unread = C.jlen;
    while (rp < end) {                      /* sections; strange ones are passed over */
        tag = g8(); v = g16(); p = rp + v;
        if (tag == 'B' && v <= SEAT_ROOM) { memcpy(C.seatbook, rp, v); C.books = v; }
        else if (tag == 'M') while (rp < p) {
            k.kind = g8(); k.num = g8(); k.h = g16(); k.day = g16(); k.a = g16(); k.b = g16();
            i = g8(); memcpy(k.name, rp, i); k.name[i] = 0; rp += i;
            learn(&k);
        }
        else if (tag == 'T') while (rp < p) {
            v = strlen((char *)rp) + 1;
            journal(rp, v);
            rp += v;
        }
        rp = p;
    }
    return gap ? R_GAP : R_OK;
}
static const char *const verdict[] = {
    "read.", "does not open. Wrong codebook?", "is old news.", "is not for us.", "read. One before it is missing!",
    "needs a newer game disk." };

static u8 got, keep;                        /* keep: INBOX is not done with */
static void finish(void)
{
    static u8 r;
    inmsg = 0;
    r = satchel();
    if (r == R_BAD || r == R_NEWER) keep = 1;
    if (r == R_OLD) return;                 /* report disks repeat themselves, in case one went astray */
    if (r == R_OK || r == R_GAP) ++got;
    if (row > 22) { wipe(2, 24); row = 2; }
    at(1, row, "Satchel", INK); at(9, row, verdict[r], r == R_BAD || r == R_GAP ? RED : LGREEN);
    ++row;
}
/* a line has arrived from disk or keyboard; 0 = it does not check */
static u8 feed(void)
{
    static u8 i;
    while (ll && lb[ll - 1] == ' ') --ll;
    lb[ll] = 0;
    for (i = 0; i < ll; ++i) if (lb[i] >= 0x61 && lb[i] < 0x7B) lb[i] -= 0x20;
    if (!ll) return 1;
    if (lb[0] == '+') {
        if (strstr(lb, "LOGISTICA")) startmsg();
        else if (inmsg) finish();
        return 1;
    }
    return inmsg ? codeline() : 1;
}
/* ---- a newer game -------------------------------------------------------------
 * When the server's game is not this one, the report disk carries it as files
 * UPDATE 1, UPDATE 2... Each part is one block of memory at most, and is
 * signed like everything else that comes from the server. The parts are
 * checked before they are used, joined under another name on the player's own
 * disk, and only then put in place of the old game.
 *   0 kind 4   1 warlord   3 tag   11 build   13 part   14 parts
 *   15 length of name   16 name, then the program */
#define PART ((u8 *)&A)
static u16 newer;                           /* the build on offer, or 0 */
static u8 nm[10];
static u8 offers(const char *name, u8 kind, u8 at, u16 *ver)        /* is there one for us, and what version? */
{
    static u8 h[16]; static int n;
    if (!opened(name)) return 0;
    n = cbm_read(2, h, 16); cbm_close(2);
    if (n != 16 || h[0] != kind || h[1] != me[0] || h[2] != me[1]) return 0;
    *ver = h[at] | (u16)h[at + 1] << 8;
    return 1;
}
static const char *partname(u8 n) { memcpy(nm, "UPDATE ", 7); nm[7] = '0' + n; nm[8] = 0; return (char *)nm; }
static void lookfornew(u8 here)             /* here: this is his own disk */
{
    static u8 i;
    if (!offers(partname(1), 4, 11, &newer)) return;
    if (newer > BUILD) return;
    newer = 0;                              /* we have it, or better: the turn counts and this does not */
    if (here) for (i = 1; i < 4; ++i) { strcpy(line, "S0:"); strcat(line, partname(i)); dos(line); }
}
static u8 part(u8 n)                        /* read part n into PART, and check it */
{
    static int k; static u8 *p, ok, again;
    for (again = 0;; again = 1) {           /* it may be on the disk that is in already */
        if (again) { foot("Disk with the UPDATE in: a key, or Q"); if (key() == 'Q') return 0; }
        dos("I0");
        if (!opened(partname(n))) { if (again) { moan("It is not on that disk. Press a key."); key(); } continue; }
        say("Reading...");
        p = PART; envlen = 0;
        do {
            k = cbm_read(2, p, UPDATE_ROOM - envlen > 254 ? 254 : UPDATE_ROOM - envlen);
            if (k > 0) { p += k; envlen += k; }
        } while (k == 254);
        cbm_close(2);
        say("Checking...");
        ok = 0;
        if (envlen > 40 && PART[0] == 4 && PART[1] == me[0] && PART[2] == me[1]) {
            msg = PART; mactag(); msg = env;
            ok = !memcmp(t, PART + 3, 8) && (PART[11] | (u16)PART[12] << 8) == newer && PART[13] == n && PART[15] < 17;
        }
        if (ok) return 1;
        moan("That part is damaged. Press a key."); key();
    }
}
static u8 load(void);
static void update(void)
{
    static u8 n, parts, bad; static u16 len; static char to[17], b[44]; static u8 *p;
    bar("A newer game");
    top = 2; bottom = 23; row = 2; tx = wl = 0; ink = INK;
    outs("The server has sent you a newer game. This one can put it on your own disk in its place. "
         "It takes some minutes, and you may be asked to change disks. Your campaign is safe.\n\n");
    outs(BUILD_NAME); outs(" will become build "); outn(newer); out('.'); flushword();
    foot("Install it now? Y/N");
    if (key() != 'Y') return;
    settled = 1;
    if (!save()) return;
    /* from here the campaign is on the disk and not in memory */
    for (bad = 0, parts = 1, n = 1; n <= parts; ++n) {
        wipe(12, 14); at(1, 12, "part", INK); num(6, 12, n, HOT);
        if (!part(n)) { bad = 1; break; }
        parts = PART[14];
        at(8, 12, "of", INK); num(11, 12, parts, INK); at(13, 12, "is good", LGREEN);
        memcpy(to, PART + 16, PART[15]); to[PART[15]] = 0;
        p = PART + 16 + PART[15]; len = envlen - 16 - PART[15];
        mine(1);
        say("Writing...");
        if (n == 1) dos("S0:NEW GAME");
        cbm_open(2, dev, 2, n == 1 ? "0:NEW GAME,P,W" : "0:NEW GAME,P,A");
        bad = dos("");
        if (!bad && cbm_write(2, p, len) != (int)len) bad = 1;
        cbm_close(2);
        if (!bad) bad = dos("");
        if (bad) { moan(dosmsg); key(); break; }
    }
    if (!bad) {
        strcpy(b, "S0:"); strcat(b, to); dos(b);
        strcpy(b, "R0:"); strcat(b, to); strcat(b, "=NEW GAME");
        if (!dos(b)) {
            while (parts) { strcpy(b, "S0:"); strcat(b, partname(parts--)); dos(b); }     /* if they were saved here */
            C.day = 0;                      /* there is a piece of program there now */
            bar("A newer game");
            at(1, 2, "It is on your disk. Press a key, then", INK);
            at(1, 3, "load the game again as you always do.", INK);
            beep(50, 10); key();
            asm("jmp $FCE2");
        }
        moan(dosmsg); key();
    }
    mine(1); dos("S0:NEW GAME");            /* leave everything as it was */
    if (!load()) asm("jmp $FCE2");
}
static void takein(void)
{
    static int n, i; static u8 buf[128], bad, here, w_; static u16 v;
    bar("Fetch reports"); row = 2; got = 0; inmsg = 0; ll = 0; bad = 0; keep = 0;
    say("Reading INBOX...");
    dos("I0");
    here = !settled || ours();
    if (!opened("INBOX")) { moan(dosmsg); key(); return; }
    do {
        n = cbm_read(2, buf, 128);
        for (i = 0; i < n; ++i) {
            if (buf[i] == 13 || buf[i] == 10) {
                if (!feed()) { inmsg = 0; bad = 1; }
                ll = 0;
            } else if (ll < 80) lb[ll++] = buf[i];
        }
    } while (n == 128);
    cbm_close(2);
    lookfornew(here);
    /* a newer wordlist goes straight to its place, and to his own disk below */
    w_ = 0;
    if (offers("NEW WORDS", 5, 12, &v)) {
        if (v > wordver) {
            say("Reading NEW WORDS...");
            w_ = words("NEW WORDS", 1) ? 1 : 2;
            at(1, row, w_ == 1 ? "New wordlist read." : "The new wordlist is damaged.", w_ == 1 ? LGREEN : RED);
        } else if (here) dos("S0:NEW WORDS");
    }
    if (got && !save()) keep = 1;
    if (w_ == 1 && keepwords() && here) dos("S0:NEW WORDS");
    if (w_ == 2) { mine(1); words("WORDS", 0); }                 /* the old one will do until it comes again */
    if (here && settled && !keep && !bad) dos("S0:INBOX");       /* make room for the next one */
    if (bad) moan("A line of INBOX is damaged. Press a key.");
    else say(got || w_ ? "Read your reports. Press a key." : "Nothing new. Press a key.");
    key();
    if (newer) update();
}
static void fetch(void)
{
    bar("Fetch reports");
    at(1, 2, "Put in the disk with your reports.", INK);
    at(1, 3, "If your mail program saved INBOX on", INK);
    at(1, 4, "this one, leave it in.", INK);
    foot("Press a key, or Q"); if (key() != 'Q') takein();
}
/* ---- order slips ------------------------------------------------------------
 * A slip is things to take and steps to walk, or a single command. The words
 * for all of them are in the wordlist; only these belong to the paper itself:
 * TAKE SAY FROM BAND UNDO CLEAR, and a number of DAYS on a line of its own. */
typedef struct { u8 v; u16 a, n; } Step;
typedef struct { u8 i; u16 n; } Item;
#define MAXITEM 16
#define MAXVAL 8
static struct {
    u8 shape; u16 origin; u8 num, code;     /* which band, or which command */
    u8 nitem; Item item[MAXITEM];
    u8 n; Step st[MAX_STEPS];
    u8 nval; u16 val[MAXVAL];
    char text[LETTER + 1];
} D;
static u8 *wp;
static void p8(u8 v) { *wp++ = v; }
static void p16(u16 v) { *wp++ = v; *wp++ = v >> 8; }
static void ptext(void) { static u8 n; n = strlen(D.text); p8(n); memcpy(wp, D.text, n); wp += n; }

static void cleardraft(void) { memset(&D, 0, sizeof D); D.shape = SEND; D.origin = C.seat; }

static void outdays(u16 n) { outn(n); outs(n == 1 ? " day" : " days"); }
static void outitem(u8 i, u16 n);
static u8 *op_; static u8 ol;
/* a line of the wordlist, with its argument where the % is */
static void reads(const Rec *r, u16 a, u16 n)
{
    static u8 c, i; static const Rec *j;
    op_ = SHOW(r); ol = *op_++;
    while (ol) {
        --ol; c = *op_++;
        if (c != '%') { out(c); continue; }
        switch (r->kind) {
        case WHERE: outs(nameof(a)); break;
        case WAY: outs(dirs[(a - 1) & 7]); out(' '); outdays(n); break;
        case DAYS: outdays(n); break;
        case GOOD: { static u8 *p; static u8 l; p = op_; l = ol; outitem(a, n); op_ = p; ol = l; } break;
        case NAME: outs(D.text); break;
        case SHARES:
            for (i = 0, j = find('J', 0); j; ++i, j = find('J', j)) {
                if (i) outs(", ");
                for (c = 0; c < j->len; ++c) out(j->word[c] | 0x20);
                out(' '); outn(D.val[i]);
            }
            break;
        default: outn(n);
        }
    }
}
static void outitem(u8 i, u16 n)
{
    static const Rec *r; static u8 c, l;
    if (!(r = coded('I', i))) { outs("? "); outn(n); return; }
    if (*SHOW(r)) { reads(r, 0, n); return; }
    if (r->flags & I_COUNTED || r->flags & I_TRADED) { outn(n); out(' '); }
    if (n == 1) for (; r; r = find('I', r)) if (r->code == i && !(r->flags & (I_COUNTED | I_TRADED))) break;  /* MAN, for one of the MEN */
    if (!r) r = coded('I', i);
    l = r->len; if (n == 1 && l && r->word[l - 1] == 'S') --l;
    for (c = 0; c < l; ++c) out(r->word[c] >= 'A' ? r->word[c] | 0x20 : r->word[c]);
}
static void showstep(const Step *s)
{
    static const Rec *r; static u8 *b;      /* TALK and GIVE are one step: with a number and without */
    for (b = 0, r = find('V', 0); r; r = find('V', r)) {
        if (r->code != s->v || !*SHOW(r)) continue;
        b = r->at;
        if (r->kind == NONE ? !s->n : (r->kind != NUMBER && r->kind != MAYBE) || s->n) break;
    }
    if (b) reads(fetchrec(newslot(), b), s->a, s->n); else outs("?");
}
static const Rec *command(void)
{
    static const Rec *r;
    return (r = coded('C', D.code)) ? r : coded('A', D.code);
}
static u8 taken;                            /* does the party number anyone? */
static void showhead(void)
{
    static u8 i; static const Rec *r;
    if (D.shape == COMMAND) {
        if (!(r = command())) { outs("?"); return; }
        if (r->kind == SHARES || D.origin != C.seat) { outs(nameof(D.origin)); outs(": "); }
        if (*SHOW(r)) reads(r, D.val[0], D.val[0]); else for (i = 0; i < r->len; ++i) out(r->word[i] == ' ' ? ' ' : r->word[i] | 0x20);
    } else if (D.shape == BAND) { outs("Band "); outn(D.num); }
    else {
        outs(nameof(D.origin)); outs(" sends ");
        for (taken = 0, i = 0; i < D.nitem; ++i) if (D.item[i].i == 1) taken = 1;
        if (!taken && (r = find('D', 0)) != 0) reads(r, 0, 0);
    }
    for (i = 0; i < D.nitem; ++i) {
        if (i || D.shape != SEND || !taken) outs(", ");
        outitem(D.item[i].i, D.item[i].n);
    }
}
static void showsteps(u8 run)               /* run: all in one line */
{
    static u8 i;
    for (i = 0; i < D.n; ++i) {
        if (run) outs(i ? ", " : ": "); else { outn(i + 1); out(' '); }
        showstep(D.st + i);
        if (!run) { flushword(); newline(); }
    }
}
static u8 encode(u8 *to)                    /* D to wire form; returns length */
{
    static u8 i;
    wp = to;
    p8(D.shape);
    if (D.shape == BAND) p8(D.num); else { if (D.shape == COMMAND) p8(D.code); p16(D.origin); }
    p8(D.nitem);
    for (i = 0; i < D.nitem; ++i) { p8(D.item[i].i); p16(D.item[i].n); }
    if (D.shape == COMMAND) {
        p8(D.nval);
        for (i = 0; i < D.nval; ++i) p16(D.val[i]);
    }
    if (D.shape != BAND) ptext();
    if (D.shape != COMMAND) {
        p8(D.n);
        for (i = 0; i < D.n; ++i) { p8(D.st[i].v); p16(D.st[i].a); p16(D.st[i].n); }
    }
    return wp - to;
}
static void decode(u8 *from)                /* and back, for the list */
{
    static u8 i;
    memset(&D, 0, sizeof D);
    rp = from;
    D.shape = g8();
    if (D.shape == BAND) D.num = g8(); else { if (D.shape == COMMAND) D.code = g8(); D.origin = g16(); }
    D.nitem = g8();
    for (i = 0; i < D.nitem; ++i) { D.item[i].i = g8(); D.item[i].n = g16(); }
    if (D.shape == COMMAND) {
        D.nval = g8();
        for (i = 0; i < D.nval; ++i) D.val[i] = g16();
    }
    if (D.shape != BAND) { i = g8(); memcpy(D.text, rp, i); rp += i; }
    if (D.shape != COMMAND) {
        D.n = g8();
        for (i = 0; i < D.n; ++i) { D.st[i].v = g8(); D.st[i].a = g16(); D.st[i].n = g16(); }
    }
}
static u8 enqueue(void)                     /* put D in the satchel */
{
    static u16 n;
    n = 14 + D.nitem * 3 + D.n * 5 + D.nval * 2 + strlen(D.text);
    if (n > 255) { moan("That is too much for one slip."); key(); return 0; }
    if (C.nq >= 12 || C.qlen + n + 1 > QSIZE) { moan("The satchel is full. Seal it first."); key(); return 0; }
    n = encode(C.q + C.qlen + 1);
    C.q[C.qlen] = n;
    C.qlen += n + 1; ++C.nq;
    return 1;
}

/* the order language. next() cuts the line into words in w; match() looks for
 * a word or phrase of the wordlist, and does not mind an S more or less. */
static const char *lp;
static char w[42];
static u8 isend(u8 c) { return !c || c == ' ' || c == ',' || c == '.'; }
static void skip(void) { while (*lp == ' ' || *lp == ',' || *lp == '.') ++lp; }
static u8 next(void)
{
    static u8 n;
    skip();
    n = 0;
    while (*lp && *lp != ' ' && *lp != ',') w[n++] = *lp++;
    if (n && w[n - 1] == '.') --n;
    w[n] = 0;
    return n;
}
static u8 match(const Rec *r)
{
    static const char *p, *q; static u8 n;
    skip();
    if (!(n = r->len)) return 0;
    p = lp; q = r->word;
    while (n && *p == *q) {
        if (*p == ' ') while (p[1] == ' ') ++p;
        ++p; ++q; --n;
    }
    if (n > 1 || (n && *q != 'S')) return 0;
    if (!n && *p == 'S') ++p;
    if (!isend(*p)) return 0;
    lp = p;
    return 1;
}
static u8 is(const char *s) { return !strcmp(w, s); }
static u8 isnum(void) { return w[0] >= '0' && w[0] <= '9'; }
static u16 number(void)
{
    static u32 v; v = strtoul(w, 0, 10); return v > 65535UL ? 65535U : (u16)v;
}
static u8 anumber(u16 *to)                  /* the next word, if it is a number */
{
    static const char *back;
    back = lp;
    if (next() && isnum()) { *to = number(); return 1; }
    lp = back;
    return 0;
}
static u8 compass(void)                     /* reads a direction, 1-8, or 0 */
{
    static u8 ns, ew; static const char *back, *r;
    ns = ew = 0; r = w;
    if (!strncmp(w, "NORTH", 5)) { ns = 1; r = w + 5; } else if (!strncmp(w, "SOUTH", 5)) { ns = 2; r = w + 5; }
    else if ((w[0] == 'N' || w[0] == 'S') && (!w[1] || !w[2])) { ns = w[0] == 'N' ? 1 : 2; r = w + 1; }
    if (*r == '-') ++r;
    if (ns && !*r) {                        /* NORTH EAST as two words */
        back = lp; next(); r = w;
        if (strcmp(w, "EAST") && strcmp(w, "WEST")) { lp = back; r = ""; }
    }
    if (!strcmp(r, "EAST") || !strcmp(r, "E")) ew = 1;
    else if (!strcmp(r, "WEST") || !strcmp(r, "W")) ew = 2;
    else if (*r) return 0;
    if (ns == 1) return ew == 1 ? 2 : ew == 2 ? 8 : 1;
    if (ns == 2) return ew == 1 ? 4 : ew == 2 ? 6 : 5;
    return ew == 1 ? 3 : ew == 2 ? 7 : 0;
}
static Mark *place(void)                    /* the rest of the line is a name */
{
    static const char *back;
    back = lp; next();
    if (!is("TO")) lp = back;
    skip();
    return byname(lp);
}
static char cm[60];
static const char *about(const char *s, const Rec *r, const char *tail)     /* a complaint with a word in it */
{
    static u8 n;
    strcpy(cm, s); n = strlen(cm);
    if (r && n + r->len < 38) { memcpy(cm + n, r->word, r->len); cm[n + r->len] = 0; }
    strcat(cm, tail); cm[38] = 0;
    return cm;
}
static const char nobody[] = "No one has heard of that place.";
static const char full[] = "The slip is full.";

static const char *additem(const Rec *r, u8 given, u16 n)
{
    static u8 i;
    if (D.shape == COMMAND || (D.shape == BAND && !(r->flags & I_ANYORDER))) return "Only people setting out can take that.";
    if (!given) { if (r->flags & I_COUNTED) return about("How many ", r, "?"); n = 1; }
    if (r->next && n > r->next) {
        strcpy(cm, "The most is "); utoa(r->next, cm + 12, 10); strcat(cm, "."); return cm;
    }
    for (i = 0; i < D.nitem; ++i) if (D.item[i].i == r->code) break;
    if (i == MAXITEM) return full;
    if (!n) {                               /* none after all */
        if (i < D.nitem) { --D.nitem; memmove(D.item + i, D.item + i + 1, (D.nitem - i) * sizeof(Item)); }
        return 0;
    }
    if (i == D.nitem) ++D.nitem;
    D.item[i].i = r->code; D.item[i].n = n;
    return 0;
}
static u8 gi; static u16 gn;
static const char *good(void)               /* "500 AMERICAN ROUNDS" to gi, gn */
{
    static const Rec *r; static u8 given;
    given = anumber(&gn) && gn;
    for (r = find('I', 0); r; r = find('I', r)) if (r->flags & I_TRADED && match(r)) {
        if (!(r->flags & I_COUNTED)) gn = 1; else if (!given) return "How much of it?";     /* nobody counts lessons */
        gi = r->code; return 0;
    }
    for (r = find('I', 0); r; r = find('I', r)) if (match(r)) return about("Which ", r, "? Say whose.");
    return "Nobody trades in that.";
}
static const char *dostep(const Rec *r)
{
    static u8 v; static u16 a, n; static const Rec *b; static const char *e; static Mark *m;
    if (D.shape == COMMAND) return "That is a slip of its own. CLEAR first.";
    if (D.n >= MAX_STEPS) return full;
    v = 0; b = 0;
    if (D.n) {
        v = D.st[D.n - 1].v; b = coded('V', v);
        if (b->flags & S_LAST) return about("Nothing can come after ", b, ".");
        if (b->next && b->next != r->code) return about("First say ", coded('V', b->next), ".");
    } else if (D.shape == SEND && !(r->flags & S_FIRST)) return "Begin with GO TO or HEAD.";
    if (r->flags >> 3 && r->flags >> 3 != v) return about("That comes after ", coded('V', r->flags >> 3), ".");
    a = 0; n = 0;
    switch (r->kind) {
    case WHERE: if (!(m = place())) return nobody; a = m->h; break;
    case WAY: next(); if (!(a = compass())) return "Which way?";    /* and on */
    case DAYS: e = lp; next(); if (!is("FOR")) lp = e; if (!anumber(&n)) n = 1; break;
    case MAYBE: anumber(&n); break;
    case NUMBER: if (!anumber(&n) || !n) return "How many?"; break;
    case GOOD: if ((e = good()) != 0) return e; a = gi; n = gn; break;
    case NAME: skip(); if (*lp && D.shape == SEND) { strncpy(D.text, lp, 14); D.text[14] = 0; } break;
    }
    D.st[D.n].v = r->code; D.st[D.n].a = a; D.st[D.n].n = n; ++D.n;
    return 0;
}
static const char *docommand(const Rec *r)
{
    static u8 i, sum; static const Rec *j; static Mark *m; static u16 n;
    if (D.n || D.shape == BAND) return "That needs a slip of its own.";
    D.nval = 0;
    switch (r->kind) {
    case NUMBER: if (!anumber(&n)) return "Which? Give its number."; D.val[0] = n; D.nval = 1; break;
    case WHERE: if (!(m = place())) return nobody; D.val[0] = m->h; D.nval = 1; break;
    case NAME: skip(); strncpy(D.text, lp, 14); D.text[14] = 0; break;
    case SHARES:
        for (i = sum = 0, j = find('J', 0); j && i < MAXVAL; ++i, j = find('J', j)) {
            if (!anumber(&n) || n > j->kind) return about("How much for ", j, "?");
            D.val[i] = n; sum += n;
        }
        if (sum != find('J', 0)->kind) {
            strcpy(cm, "The shares must add up to "); utoa(find('J', 0)->kind, cm + 26, 10); return cm;
        }
        D.nval = i; break;
    }
    D.shape = COMMAND; D.code = r->code; D.nitem = 0;
    return 0;
}
static const char *phrase(void)             /* one order at lp; returns a complaint or 0 */
{
    static u8 d; static u16 n; static Mark *m; static const Rec *r; static const char *e, *back;
again:
    skip();
    if (!*lp) return 0;
    back = lp; next();
    if (isnum()) {                          /* "6 DAYS" completes the step above */
        n = number(); next();
        if (!strncmp(w, "DAY", 3) && D.n && (r = coded('V', D.st[D.n - 1].v)) != 0 && (r->kind == WAY || r->kind == DAYS)) {
            D.st[D.n - 1].n = n; return 0;
        }
        return "Days of what?";
    }
    if (is("SAY")) {                        /* a letter grows a line at a time */
        if (D.shape != SEND) return "Only people setting out take letters.";
        skip();
        d = strlen(D.text);
        if (d + strlen(lp) + 1 > LETTER) return "There is no more room on the paper.";
        if (d) D.text[d++] = ' ';
        strcpy(D.text + d, lp); return 0;
    }
    if (is("FROM")) {
        if (!(m = place()) || m->kind != M_OWN) return "That is not a place of yours.";
        D.origin = m->h; return 0;
    }
    if (is("BAND")) {                       /* new orders for people already out */
        if (!anumber(&n)) n = 0;
        for (m = C.mark; m < C.mark + C.nmark; ++m) if (m->num && m->num == n && m->kind == M_BAND) break;
        if (!n || m == C.mark + C.nmark) return "No such band on the list.";
        if (D.shape != BAND) { D.nitem = 0; D.text[0] = 0; }
        D.shape = BAND; D.num = n; return 0;
    }
    if (is("UNDO")) { if (D.shape == COMMAND) cleardraft(); else if (D.n) --D.n; return 0; }
    if (is("CLEAR")) { cleardraft(); return 0; }
    if (is("TAKE")) {
        for (;;) {
            back = lp;
            if (!next()) return 0;
            if (is("AND") || is("A")) continue;
            lp = back; n = 0; d = anumber(&n);
            for (r = find('I', 0); r; r = find('I', r)) if (r->flags & I_TAKEN && match(r)) break;
            if (!r) return "They cannot take that. Try HELP.";
            if ((e = additem(r, d, n)) != 0) return e;
        }
    }
    lp = back;
    for (r = find('V', 0); r; r = find('V', r)) if (match(r)) {
        if ((e = dostep(r)) != 0) return e;
        if (r->kind == GOOD) goto again;    /* OFFER, FOR and EVERY may share a line */
        return 0;
    }
    for (r = find('C', 0); r; r = find('C', r)) if (match(r)) return docommand(r);
    for (r = find('I', 0); r; r = find('I', r)) if (r->flags & I_ALONE && match(r)) { n = 0; d = anumber(&n); return additem(r, d, n); }
    return "They do not understand. Try HELP.";
}
static const char *parse(void)
{
    static const Rec *r; static char *p, all[60]; static u8 i, l, was; static char b[42]; static Mark *m; static const char *e;
    lp = line;
    for (r = find('M', 0); r; r = find('M', r)) if (match(r)) {      /* one word for several steps */
        if (!(m = place())) return nobody;
        l = *SHOW(r); memcpy(all, SHOW(r) + 1, l); p = all; was = D.n;
        while (l) {
            for (i = 0; l && *p != '|'; --l, ++p)
                if (*p == '*') { strcpy(b + i, m->name); i += strlen(m->name); } else b[i++] = *p;
            if (l) { --l; ++p; }
            b[i] = 0; lp = b;
            if ((e = phrase()) != 0) { D.n = was; return e; }
        }
        return 0;
    }
    return phrase();
}
static const char *unfinished(void)
{
    static const Rec *r;
    if (D.shape == COMMAND) return 0;
    if (!D.n) return "The slip is blank.";
    r = coded('V', D.st[D.n - 1].v);
    return r && r->next ? about("First say ", coded('V', r->next), ".") : 0;
}
static void help(void)
{
    static u8 pg, l, n, i, b[40], *p; static const Rec *r;
    for (pg = 0; coded('H', pg); ++pg) {
        bar("How to write a slip");
        top = 2; bottom = 24; row = 2; tx = wl = 0; ink = INK;
        for (r = find('H', 0); r; r = find('H', r)) if (r->code == pg)
            for (p = r->at + 8 + r->len, l = r->rest - 1 - r->len; l; l -= n) {      /* too long for a slot */
                n = l > 40 ? 40 : l;
                up = p; ud = b; grab(n); p += n;
                for (i = 0; i < n; ++i) outc(b[i]);
            }
        flushword(); ink = INK;
        foot(coded('H', pg + 1) ? "SPACE for more, or Q" : "Press a key.");
        if (key() == 'Q') return;
    }
}
static void names(void);
static u8 norules(void)
{
    if (wordver) return 0;
    moan("No wordlist yet. Fetch reports first."); key();
    return 1;
}
static void compose(void)
{
    static u8 i; static const char *e; static u8 redraw;
    cleardraft(); redraw = 1; e = 0;
    for (;;) {
        if (redraw) {
            bar("An order slip"); at(26, 0, "HELP", WHITE); for (i = 26; i < 30; ++i) SCR[i] |= 0x80;
            top = 2; bottom = 22; row = 2; tx = wl = 0; ink = CYAN;
            showhead(); flushword(); row += 2; tx = 0; ink = HOT;
            showsteps(0);
            if (D.text[0] && D.shape == SEND) { ink = PINK; outs("\""); outs(D.text); outs("\""); flushword(); }
            ink = INK;
            if (e) moan(e); else foot("Type a step, or DONE. Left arrow quits.");
            redraw = 0;
        }
        at(1, 22, ">", GREEN);
        if (!ask(3, 22, 36)) return;
        e = 0; redraw = 1;
        if (!strcmp(line, "HELP")) help();
        else if (!strcmp(line, "NAMES")) names();
        else if (!strcmp(line, "DONE")) {
            if ((e = unfinished()) != 0) continue;
            if (enqueue()) beep(40, 8);
            return;
        } else e = parse();
    }
}

static u8 *slipat(u8 i) { static u8 *p; p = C.q; while (i--) p += *p + 1; return p; }
static void showslip(u8 *p)
{
    decode(p + 1);
    showhead(); showsteps(1);
    if (D.text[0] && D.shape == SEND) outs(". With a letter.");
}
static void seal(void);
static void orders(void)
{
    static u8 i, k, *p, dirty;
    dirty = 0;
    for (;;) {
        bar("Orders");
        top = 2; bottom = 23; row = 2; tx = wl = 0; ink = INK;
        if (!C.nq) outs("No slips written. Orders for your seat are obeyed the day the server reads them. Orders for anywhere else walk there first.");
        for (i = 0; i < C.nq; ++i) {
            ink = HOT; out('A' + i); out(' '); flushword(); ink = INK;
            showslip(slipat(i)); flushword(); newline();
        }
        flushword(); ink = INK;
        foot("N new  D drop one  S seal them  Q");
        k = key();
        if (k == 'N' && !norules()) { i = C.nq; compose(); if (C.nq != i) dirty = 1; }
        else if (k == 'D' && C.nq) {
            foot("Tear up which slip?");
            k = key() - 'A';
            if (k < C.nq) {
                p = slipat(k); i = *p + 1;
                memmove(p, p + i, C.q + C.qlen - p - i);
                C.qlen -= i; --C.nq; dirty = 1;
            }
        } else if (k == 'S') { if (C.nq) { seal(); return; } }
        else if (k == 'Q' || k == K_BACK) { if (dirty) save(); return; }
    }
}

/* ---- ambition ----------------------------------------------------------------- */
static void ambition(void)
{
    static u8 k, l; static const Rec *r; static const u8 *p;
    if (norules()) return;
    bar("Ambition");
    top = 2; bottom = 24; row = 2; tx = wl = 0; ink = INK;
    outs("What will they say you did? Reach further and it is worth more. Giving one up costs you.\n\n");
    for (r = find('A', 0); r; r = find('A', r)) {
        ink = WHITE; out(r->next); out(' '); flushword(); ink = HOT;
        for (p = SHOW(r), l = *p++; l; --l, ++p) if (*p == '%') outs("..."); else out(*p);
        out(10);
    }
    ink = INK;
    outs("\nAny name from the old world will do.\n"); flushword();
    foot("Choose, or Q");
    k = key();
    for (r = find('A', 0); r; r = find('A', r)) if (r->next == k) break;
    if (!r) return;
    atn(1, 18, r->word, r->len, INK);
    if (!ask(r->len + 2, 18, r->kind == NAME ? 14 : 5) || !line[0]) return;
    cleardraft(); D.shape = COMMAND; D.code = r->code;
    if (r->kind == NAME) strcpy(D.text, line);
    else { D.nval = 1; if (!(D.val[0] = strtoul(line, 0, 10))) return; }
    if (enqueue()) { save(); say("It goes with your next orders. Press."); key(); }
}

/* ---- sealing and sending ------------------------------------------------------- */
static u16 bp; static u8 bl;
static u8 b32(void)                         /* next 5 bits of env */
{
    static u8 v; static u16 x;
    x = (u16)env[bp] << 8 | (bp + 1 < envlen ? env[bp + 1] : 0);
    v = (x >> (11 - bl)) & 31;
    bl += 5; if (bl >= 8) { bl -= 8; ++bp; }
    return v;
}
static u8 nextline(void)                    /* one armoured line into lb */
{
    static u8 i, v;
    if (bp >= envlen) return 0;
    ll = 0; ca = lineno % 31; cb = 0;
    for (i = 0; i < 30 && bp < envlen; ++i) {
        if (i && i % 5 == 0) lb[ll++] = ' ';
        v = b32(); check(v); lb[ll++] = alpha[v];
    }
    lb[ll++] = ' '; lb[ll++] = alpha[ca]; lb[ll++] = alpha[cb]; lb[ll] = 0;
    ++lineno;
    return 1;
}
static void rewind_(void) { bp = 0; bl = 0; lineno = 1; }
#define TOPLINE "+++ LOGISTICA ULTIMA"
#define ENDLINE "+++ ENDS"
static void emit(u8 lfn)
{
    static const char cr = 13;
    rewind_();
    cbm_write(lfn, TOPLINE, 20); cbm_write(lfn, &cr, 1);
    while (nextline()) { lb[ll++] = 13; cbm_write(lfn, lb, ll); }
    cbm_write(lfn, ENDLINE, 8); cbm_write(lfn, &cr, 1);
}
static void seal(void)
{
    static u8 i, *p; static u16 u;
    bar("Seal your orders");
    mine(0);
    say("Coding...");
    env[0] = 1; env[1] = C.key[0]; env[2] = C.key[1];
    wp = env + 11;
    p8(VERSION); p16(BUILD); u = ++C.seq; p16(u); p16(wordver); p8(C.nq);
    for (p = C.q, i = 0; i < C.nq; ++i) { memcpy(wp, p + 1, *p); wp += *p; p += *p + 1; }
    envlen = wp - env;
    mactag(); memcpy(env + 3, t, 8); ctr();
    say("Writing OUTBOX...");
    if (create("OUTBOX")) { cbm_close(2); moan(dosmsg); key(); --C.seq; return; }
    emit(2); cbm_close(2);
    if (dos("")) { moan(dosmsg); key(); --C.seq; return; }
    C.nq = 0; C.qlen = 0;
    save();
    beep(50, 10);
    at(1, 2, "Sealed. Your orders are on this disk", INK);
    at(1, 3, "as OUTBOX.", INK);
    at(1, 5, "Email the disk, or just that file.", HOT);
    say("Press a key."); key();
}

/* ---- reports --------------------------------------------------------------------- */
static u16 after(u16 i) { return i + 3 + strlen((char *)C.j + i + 2); }
static void reports(void)
{
    static u16 i, j, k; static u8 c, fresh, r0;
    i = C.unread == 0xFFFF ? 0 : C.unread;
    if (C.unread == 0xFFFF) for (k = 0; k < C.jlen; k = after(k)) i = k;    /* start at the last one */
    fresh = C.unread != 0xFFFF;
    if (fresh) { C.unread = 0xFFFF; }
    for (;;) {
        bar("Reports"); top = 2; bottom = 23; row = 2; j = i;
        while (j < C.jlen && row < 22) {
            tx = wl = 0; spill = 0; r0 = row; ink = INK;
            unsqueeze(C.j + j + 2);
            if (spill && r0 > 2) { wipe(r0, 24); break; }     /* keep a report in one piece */
            j = after(j); row += 2;
        }
        if (!C.jlen) at(1, 2, "Nobody has come back yet.", INK);
        foot("SPACE on  U back  T top  P print  Q");
        c = key();
        if ((c == ' ' || c == K_DOWN || c == K_RET) && j < C.jlen) i = j;
        else if (c == ' ' || c == 'Q' || c == K_BACK) break;
        else if ((c == 'U' || c == K_UP) && i) { for (k = 0; after(k) < i; k = after(k)) {} i = k; }
        else if (c == 'T') i = 0;
        else if (c == 'P' && C.jlen) {
            if (cbm_open(4, 4, 7, "") || cbm_k_ckout(4)) { cbm_k_clrch(); moan("No printer. Press a key."); key(); }
            else {
                printing = 1;
                for (k = i; k < j; k = after(k)) { tx = wl = 0; unsqueeze(C.j + k + 2); newline(); newline(); }
                printing = 0; cbm_k_clrch();
            }
            cbm_close(4); POKE(0x90, 0);
        }
    }
    if (fresh) save();
}

/* ---- names and the road -------------------------------------------------------------- */
static void names(void)
{
    static u8 page, i, k, n, y, skip; static Mark *m; static const Rec *r;
    page = 0;
    for (;;) {
        bar("Names you know");
        at(1, 1, "place          is     souls food seen", GREEN);
        skip = page * 21; n = 0; y = 2;
        for (r = find('K', 0); r; r = find('K', r))
            for (i = 0; i < C.nmark; ++i) {
                m = C.mark + i;
                if (m->num || m->kind != r->code) continue;
                if (n++ < skip || y > 22) continue;
                at(1, y, m->name, r->kind);
                if (r->flags & P_DOUBT && !m->a) at(16, y, "?", r->kind); else atn(16, y, r->word, r->len, r->kind);
                if (m->a) {
                    num(r->flags & P_STORE ? 30 : 23, y, m->a, INK);
                    if (r->flags & P_TENFOLD) {
                        if (m->b < 1000) num(29, y, m->b * 10, INK);
                        else { num(29, y, m->b / 100, INK); SCR[y * 40 + (m->b < 10000 ? 31 : 32)] = 11; }   /* 17k */
                    }
                    num(35, y, m->day, DIM);
                } else atn(23, y, (const char *)SHOW(r) + 1, *SHOW(r), DIM);
                ++y;
            }
        foot("SPACE more  R who is on the road  Q");
        k = key();
        if (k == ' ' && n > skip + 21) ++page;
        else if (k == ' ' && page) page = 0;
        else if (k == 'R') {
            bar("Who is on the road");
            at(1, 1, " no  errand      men  due  bound for", GREEN); y = 2;
            for (i = 0; i < C.nmark && y < 23; ++i) {
                m = C.mark + i;
                if (!m->num) continue;
                num(1, y, m->num, INK); at(6, y, m->name, m->b < C.day ? PINK : HOT);
                num(18, y, m->a, INK); num(23, y, m->b, m->b < C.day ? RED : INK);
                if (m->h) at(28, y, nameof(m->h), INK);
                SCR[y * 40 + 39] = 32; ++y;
            }
            if (y == 2) at(1, 2, "Nobody.", INK);
            foot("This is what you were told, not what is."); key();
        } else if (k == 'Q' || k == K_BACK || k == K_RET) return;
    }
}

/* ---- the codebook --------------------------------------------------------------------- */
static u8 codebook(u8 ondisk)               /* ondisk: a first disk brings its own */
{
    static u8 i, n, v, w2[30], nb, o, nk[16]; static u16 b; static int got_;
    if (ondisk) {
        if (!opened("CODEBOOK")) return 0;
        got_ = cbm_read(2, line, 35); cbm_close(2);
        if (got_ < 34) return 0;
        line[34] = 0;
    }
    bar("Your codebook");
    at(1, 2, "Type in the seven groups of letters", INK);
    at(1, 3, "from your commission. To get one, email", INK);
    at(1, 4, "the server: JOIN and the name you want.", INK);
    for (;; ondisk = 0) {
        at(1, 7, ">", GREEN);
        if (ondisk) at(3, 7, line, WHITE);
        else if (!ask(3, 7, 35)) return 0;
        for (n = 0, i = 0; line[i] && n < 30; ++i) {
            if (line[i] == ' ' || line[i] == '-') continue;
            v = val(line[i]); if (v == 255) { n = 99; break; }
            w2[n++] = v;
        }
        ca = cb = 0;
        if (n == 28) { for (i = 0; i < 26; ++i) check(w2[i]); if (ca == w2[26] && cb == w2[27]) break; }
        moan("That is not right. Check it.");
    }
    b = 0; nb = 0; o = 0;
    for (i = 0; i < 26 && o < 16; ++i) { b = b << 5 | w2[i]; nb += 5; if (nb >= 8) { nb -= 8; nk[o++] = b >> nb; } }
    if (!C.magic[0] || nk[0] != C.key[0] || nk[1] != C.key[1]) {     /* somebody else's: a new war */
        if (C.magic[0] && !sure("This ends your old campaign. Sure? Y/N")) return 0;
        memset(&C, 0, sizeof C);
        C.unread = 0xFFFF; settled = 0; wordver = 0; RECORDS[0] = 0;
    }                                                               /* else a new book for the same command */
    memcpy(C.key, nk, 16);
    memcpy(C.magic, "LUP", 4);
    makekeys();
    return save();
}

/* ---- the table --------------------------------------------------------------------------- */
static const u8 quad[] = { 32, 126, 124, 226, 123, 97, 255, 236, 108, 127, 225, 251, 98, 252, 254, 160 };
static void big(u8 x, u8 y, const char *s, u8 col)   /* ROM font at half-character pixels */
{
    static u8 r, c, a, b, o, *p; static u16 off;
    for (; *s; ++s, x += 4) {
        rom_glyph(code(*s));
        for (r = 0; r < 4; ++r) {
            a = gl[r * 2]; b = gl[r * 2 + 1];
            off = (y + r) * 40 + x; p = SCR + off;
            for (c = 0; c < 4; ++c) {
                o = (a & 0x80 ? 1 : 0) | (a & 0x40 ? 2 : 0) | (b & 0x80 ? 4 : 0) | (b & 0x40 ? 8 : 0);
                p[c] = quad[o]; COL[off + c] = col; a <<= 2; b <<= 2;
            }
        }
    }
}
static void title(void)
{
    wipe(0, 25);
    big(2, 4, "LOGISTICA", GREEN); big(8, 9, "ULTIMA", LGREEN);
    at(10, 14, "p o s t   f i n e m", WHITE);
    at(3, 18, "One man. One day. Two days' bread.", LGREY);
    at(10, 21, "Looking for CAMPAIGN", DIM);
    at(1, 24, BUILD_NAME, DIM);
}
/* the seat's books: numbers in two columns, then lines of text. The server
 * chose the words; nothing here knows what they mean. 0: it did not all fit */
static u8 books(u8 y, u8 last)
{
    static u8 *p, *end, x, n; static u32 v; static char b[10];
    p = C.seatbook; end = p + C.books; x = 1;
    top = 0; bottom = last; row = y; tx = wl = 0; spill = 0;
    while (p < end) {
        if (*p++ == 1) {
            if (row >= last) return 0;
            n = *p++; atn(x, row, (char *)p, n, INK); p += n;
            v = 0; memcpy(&v, p, 3); p += 3;
            ultoa(v, b, 10); at(x + 10, row, b, *p++ ? RED : WHITE);
            if (x == 1) x = 21; else { x = 1; ++row; }
        } else {
            if (x != 1) { x = 1; ++row; }
            ink = *p++; tx = 0;
            p = (u8 *)unsqueeze(p); ++row;
        }
    }
    ink = INK;
    return !spill;
}
static void table(void)
{
    static u8 k, i, out_, more; static Mark *m;
    for (;;) {
        bar("LOGISTICA ULTIMA: post finem");
        more = 0;
        if (C.serial) {
            at(1, 2, nameof(C.seat), HOT);
            more = !books(4, 15);
        } else at(1, 2, "No reports yet. Fetch your first.", HOT);
        for (out_ = 0, i = 0, m = C.mark; i < C.nmark; ++i, ++m) if (m->num) ++out_;
        at(1, 15, "O  ORDERS", WHITE);
        if (C.nq) { num(17, 15, C.nq, HOT); at(20, 15, "waiting to be sealed", INK); }
        else if (C.ack < C.seq) at(17, 15, "last ones not yet read", DIM);
        at(1, 16, "R  REPORTS", WHITE); if (C.unread != 0xFFFF && C.unread < C.jlen) at(17, 16, "unread", HOT);
        at(1, 17, "A  AMBITION", WHITE);
        at(1, 19, "N  names you know, and the road", INK); if (out_) { num(34, 19, out_, INK); at(37, 19, "out", INK); }
        at(1, 20, "F  fetch reports from a disk", INK);
        at(1, 21, "C  change codebook", DIM);
        if (newer) at(1, 23, "U  update the game", HOT);
        if (more) at(1, 22, "B  the books in full", HOT);
        k = key();
        if (k == 'O') orders(); else if (k == 'R') reports(); else if (k == 'A') ambition();
        else if (k == 'N') names(); else if (k == 'F') fetch(); else if (k == 'C') codebook(0);
        else if (k == 'U' && newer) update();
        else if (k == 'B' && more) { bar(nameof(C.seat)); books(2, 24); foot("Press a key."); key(); }
    }
}

int main(void)
{
    static u8 i;
    msg = env;
    POKE(0xD020, 0); POKE(0xD021, 0);
    POKE(0x0291, 0x80);                     /* no font flipping with SHIFT + C= */
    font_on();
    if (PEEK(0xBA) >= 8) dev = PEEK(0xBA);
    cbm_open(15, dev, 15, "");
    nmi_safe(); RECORDS[0] = 0;
    title();
    i = load();
    wipe(21, 22); at(14, 21, "Press a key", HOT);
    POKE(198, 0);                           /* not one left over from the splash */
    key();
    if (i) words("WORDS", 0);
    if (!i) {
        if (codebook(1)) { words("WORDS", 0); takein(); }
        else while (!codebook(0)) {}
    }
    table();
    return 0;
}
