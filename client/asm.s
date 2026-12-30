; Copyright (C) 2026 phaedra042
; SPDX-License-Identifier: GPL-3.0-or-later
; Logistica Ultima: post finem - the parts C is too slow for
        .export _speck, _sx, _sy

; zero page BASIC no longer needs
_sy     = $57           ; y: message bytes 0-3
_sx     = $5b           ; x: message bytes 4-7
rk      = $5f
cnt     = $61

        .segment "CODE"
; void __fastcall__ speck(unsigned char *roundkeys) - Speck64/128, one block
_speck: sta rk
        stx rk+1
        lda #27
        sta cnt
@round: ldx _sx                 ; x = ror(x,8) + y ^ k
        ldy #0
        clc
        lda _sx+1
        adc _sy
        eor (rk),y
        sta _sx
        iny
        lda _sx+2
        adc _sy+1
        eor (rk),y
        sta _sx+1
        iny
        lda _sx+3
        adc _sy+2
        eor (rk),y
        sta _sx+2
        iny
        txa
        adc _sy+3
        eor (rk),y
        sta _sx+3
        .repeat 3               ; y = rol(y,3) ^ x
        lda _sy+3
        asl a
        rol _sy
        rol _sy+1
        rol _sy+2
        rol _sy+3
        .endrepeat
        .repeat 4, i
        lda _sy+i
        eor _sx+i
        sta _sy+i
        .endrepeat
        lda rk
        clc
        adc #4
        sta rk
        bcc :+
        inc rk+1
:       dec cnt
        beq @done
        jmp @round
@done:  rts

; void font_on(void) - lower/upper case font, straight from the ROM
        .export _font_on
_font_on:
        lda #$17
        sta $d018
        rts

; void __fastcall__ rom_glyph(unsigned char code) - 8 bytes of ROM font to _gl
        .export _rom_glyph, _gl
_rom_glyph:
        ldx #0
        stx rk+1
        .repeat 3
        asl a
        rol rk+1
        .endrepeat
        sta rk
        lda rk+1
        ora #$d8
        sta rk+1
        sei
        lda $01
        pha
        lda #$33
        sta $01
        ldy #7
@l:     lda (rk),y
        sta _gl,y
        dey
        bpl @l
        pla
        sta $01
        cli
        rts

; The wordlist lies in the RAM under the Kernal, from $E000. Writing there needs
; nothing special. Reading means switching the ROM off for a moment, and then
; there must be no interrupts: IRQ is held off, and nmi_safe() leaves something
; harmless for the RESTORE key.
        .export _seek, _grab, _nmi_safe
        .exportzp _up, _ud
_up     = $63           ; where to read, up there
_ud     = $65           ; where to put it
want    = $67

; unsigned char __fastcall__ seek(unsigned char tag) - move up to the next record
; with this tag. 0 if there is none
_seek:  sta want
        sei
        lda $01
        pha
        and #$f8
        ora #$05
        sta $01
@next:  ldy #0
        lda (_up),y
        beq @out
        cmp want
        beq @out
        ldy #6                  ; what follows the seven bytes of the header
        lda (_up),y
        sec
        adc #6
        bcc @low
        inc _up+1               ; 7 + 249 or more
        clc
@low:   adc _up
        sta _up
        bcc @next
        inc _up+1
        bcs @next
@out:   tax
        pla
        sta $01
        cli
        txa
        ldx #0
        rts

; void __fastcall__ grab(unsigned char n) - n bytes, 1 to 128, from up to ud
_grab:  tay
        dey
        sei
        lda $01
        pha
        and #$f8
        ora #$05
        sta $01
@b:     lda (_up),y
        sta (_ud),y
        dey
        bpl @b
        pla
        sta $01
        cli
        rts

_nmi_safe:
        lda #<@rti
        sta $fffa
        lda #>@rti
        sta $fffb
        rts
@rti:   rti
        .segment "BSS"
_gl:    .res 8
