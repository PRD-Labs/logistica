; Copyright (C) 2026 phaedra042
; SPDX-License-Identifier: GPL-3.0-or-later
; Logistica Ultima: post finem - the first program on the disk. It puts up the
; PRD Labs splash, loads the game behind it and starts it. On a real 1541 that
; takes over a minute, so the splash is worth looking at.
;
; The picture lives where the game's file does not reach: bitmap at $E000, under
; the Kernal, and its colours at $C000. The game overwrites this program as it
; loads, so the part that waits for it runs from the cassette buffer.

SETLFS  = $ffba
SETNAM  = $ffbd
CHROUT  = $ffd2
LOAD    = $ffd5
GETIN   = $ffe4
CLOCK   = $a0                   ; the jiffy clock, high byte first
START   = $080d                 ; where the game's own SYS line points
BUFFER  = $033c
LEAST   = 4 * 60                ; jiffies the splash is up, however fast the disk

src     = $fb
dst     = $fd

        .segment "LOADADDR"
        .word $0801
        .segment "CODE"
        .word @end              ; 10 SYS 2061
        .word 10
        .byte $9e, "2061", 0
@end:   .word 0

        lda #0                  ; dark while the picture is drawn
        sta $d020
        sta $d021
        lda $d011
        and #$6f
        sta $d011

        lda #<splash
        sta src
        lda #>splash
        sta src+1
        lda #$e0                ; the picture. Writes go through to the RAM
        jsr unpack              ; under the Kernal
        lda #$c0                ; and its colours
        jsr unpack

        ldx #$c4                ; the waiting part, to where it is safe
@copy:  lda resident-1,x
        sta BUFFER-1,x
        dex
        bne @copy

        lda $dd02
        ora #3
        sta $dd02
        lda $dd00
        and #$fc                ; the VIC looks at $C000-$FFFF
        sta $dd00
        lda #$08                ; colours $C000, bitmap $E000
        sta $d018
        lda #$c8
        sta $d016
        lda #$3b
        sta $d011
        sei
        lda #0
        sta CLOCK
        sta CLOCK+1
        sta CLOCK+2
        cli
        jmp BUFFER

; run-length pairs from src to page A, up to a zero count. src ends beyond it.
unpack: sta dst+1
        lda #0
        sta dst
@next:  ldy #0
        lda (src),y
        beq @done
        tax
        iny
        lda (src),y
        ldy #0
@run:   sta (dst),y
        inc dst
        bne @same
        inc dst+1
@same:  dex
        bne @run
        lda #2
        jsr skip
        jmp @next
@done:  lda #1
skip:   clc
        adc src
        sta src
        bcc @ok
        inc src+1
@ok:    rts

resident:
        .org BUFFER
        lda #1
        ldx $ba                 ; the drive we came from
        ldy #1                  ; to the address in the file
        jsr SETLFS
        lda #nameend-name
        ldx #<name
        ldy #>name
        jsr SETNAM
        lda #0
        jsr LOAD
        php
wait:   jsr GETIN               ; any key moves on
        bne go
        lda CLOCK+1
        bne go
        lda CLOCK+2
        cmp #LEAST
        bcc wait
go:     lda #$0b                ; dark again, and the screen back as it was
        sta $d011
        lda $dd00
        ora #3
        sta $dd00
        lda #$15
        sta $d018
        lda #147
        jsr CHROUT
        lda #$1b
        sta $d011
        plp
        bcs lost
        jmp START
lost:   ldx #0
@say:   lda sorry,x
        beq @out
        jsr CHROUT
        inx
        bne @say
@out:   rts
name:   .byte "POST FINEM"
nameend:
sorry:  .byte "THE GAME WOULD NOT LOAD. IS ITS DISK IN?", 13, 0
        .assert * <= $0400, error, "the waiting part has outgrown the cassette buffer"
        .assert * - BUFFER <= $c4, error, "the copy above stops too soon"
        .reloc

; the PRD Labs logo, which is not GPL: see client/art/LICENSE.logo
splash: .incbin "splash.bin"
