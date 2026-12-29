# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
# make            build the disk, build/logistica.d64  (needs cc65 and python3)
# make LOGO=no    the same without the PRD Labs splash, which is not GPL; make clean first
# make test       needs LOGISTICA_TEST_DB, an empty scratch database
CL65 ?= cl65
PY ?= python3
LOGO ?= yes
ifeq ($(LOGO),no)
BOOT =
else
BOOT = build/boot.prg
endif
all: build/logistica.d64
client/gen.h: client/main.c client/asm.s client/ascii.h tools/genheader.py data/phrases.txt server/logistica/rules.py server/logistica/wire.py
	$(PY) tools/genheader.py
build/logistica.prg: client/main.c client/asm.s client/gen.h client/ascii.h
	mkdir -p build
	$(CL65) -t c64 -Os -Cl -Wl -D,__STACKSIZE__=0x0200 -o $@ -m build/logistica.map -Ln build/logistica.lbl client/main.c client/asm.s
# the splash: made from client/art by tools/makesplash.py, and kept in client/
build/boot.prg: client/boot.s client/boot.cfg client/splash.bin
	mkdir -p build
	$(CL65) -t none -C client/boot.cfg -o $@ client/boot.s
build/logistica.d64: $(BOOT) build/logistica.prg tools/mkdisk.py server/logistica/d64.py
	$(PY) tools/mkdisk.py $(BOOT) build/logistica.prg $@
test:
	$(PY) -m pytest -q tests
clean:
	rm -rf build client/gen.h client/*.o
.PHONY: all test clean
