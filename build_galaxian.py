#!/usr/bin/env python3
"""
Galaxian C64 Builder (Hybrid BASIC V2 + 6502 Machine Language)

Generates:
  - galaxian.prg : Ready-to-run Commodore 64 PRG (for VICE / real C64)
  - galaxian.bas : Human-readable C64 BASIC V2 listing matching the PRG

Memory Map (VIC-II Bank 1: $4000 - $7FFF):
  $0801 - <$4FFF : BASIC V2 program + compact hex DATA blocks (2.6 KB headroom!)
  $5000 - $57FF  : Custom Character Set ($D018 = $74, Screen at $5C00)
                   - Chars   0.. 63: Copied from Char ROM $D000-$D1FF ($5000-$51FF)
                   - Chars  64..127: Pre-shifted aliens ($5200-$53FF)
                   - Chars 128..135: Starfield & UI glyphs ($5400-$543F)
  $5800 - $5BFF  : Hardware Sprites (16 x 64 bytes, pointers 96..111)
  $5C00 - $5FFF  : Screen RAM (KERNAL $0288=$5C so PRINT works natively!)
  $6000 - $7DFF  : 6502 ML Game Engine (~4.8 KB)
  $7E00 - $7E1F  : Shared BASIC <-> ML Mailbox
  $7F00 - $7FFF  : ML Runtime Variables
  $FB   - $FE    : Temporary Zero-Page pointers (safe for C64 BASIC V2)
"""

from __future__ import annotations
import math
import os
import re
import sys
from typing import Dict, List, Optional, Tuple


# =============================================================================
# 1. Minimal, strict 6502 Assembler (NMOS 6502/6510)
# =============================================================================

OPCODES: Dict[Tuple[str, str], int] = {
    ("ADC", "imm"): 0x69, ("ADC", "zp"): 0x65, ("ADC", "zpx"): 0x75,
    ("ADC", "abs"): 0x6D, ("ADC", "absx"): 0x7D, ("ADC", "absy"): 0x79,
    ("ADC", "indx"): 0x61, ("ADC", "indy"): 0x71,

    ("AND", "imm"): 0x29, ("AND", "zp"): 0x25, ("AND", "zpx"): 0x35,
    ("AND", "abs"): 0x2D, ("AND", "absx"): 0x3D, ("AND", "absy"): 0x39,
    ("AND", "indx"): 0x21, ("AND", "indy"): 0x31,

    ("ASL", "acc"): 0x0A, ("ASL", "zp"): 0x06, ("ASL", "zpx"): 0x16,
    ("ASL", "abs"): 0x0E, ("ASL", "absx"): 0x1E,

    ("BCC", "rel"): 0x90, ("BCS", "rel"): 0xB0, ("BEQ", "rel"): 0xF0,
    ("BMI", "rel"): 0x30, ("BNE", "rel"): 0xD0, ("BPL", "rel"): 0x10,
    ("BVC", "rel"): 0x50, ("BVS", "rel"): 0x70,

    ("BIT", "zp"): 0x24, ("BIT", "abs"): 0x2C,
    ("BRK", "imp"): 0x00,

    ("CLC", "imp"): 0x18, ("CLD", "imp"): 0xD8, ("CLI", "imp"): 0x58,
    ("CLV", "imp"): 0xB8,

    ("CMP", "imm"): 0xC9, ("CMP", "zp"): 0xC5, ("CMP", "zpx"): 0xD5,
    ("CMP", "abs"): 0xCD, ("CMP", "absx"): 0xDD, ("CMP", "absy"): 0xD9,
    ("CMP", "indx"): 0xC1, ("CMP", "indy"): 0xD1,

    ("CPX", "imm"): 0xE0, ("CPX", "zp"): 0xE4, ("CPX", "abs"): 0xEC,
    ("CPY", "imm"): 0xC0, ("CPY", "zp"): 0xC4, ("CPY", "abs"): 0xCC,

    ("DEC", "zp"): 0xC6, ("DEC", "zpx"): 0xD6, ("DEC", "abs"): 0xCE,
    ("DEC", "absx"): 0xDE,
    ("DEX", "imp"): 0xCA, ("DEY", "imp"): 0x88,

    ("EOR", "imm"): 0x49, ("EOR", "zp"): 0x45, ("EOR", "zpx"): 0x55,
    ("EOR", "abs"): 0x4D, ("EOR", "absx"): 0x5D, ("EOR", "absy"): 0x59,
    ("EOR", "indx"): 0x41, ("EOR", "indy"): 0x51,

    ("INC", "zp"): 0xE6, ("INC", "zpx"): 0xF6, ("INC", "abs"): 0xEE,
    ("INC", "absx"): 0xFE,
    ("INX", "imp"): 0xE8, ("INY", "imp"): 0xC8,

    ("JMP", "abs"): 0x4C, ("JMP", "ind"): 0x6C,
    ("JSR", "abs"): 0x20,

    ("LDA", "imm"): 0xA9, ("LDA", "zp"): 0xA5, ("LDA", "zpx"): 0xB5,
    ("LDA", "abs"): 0xAD, ("LDA", "absx"): 0xBD, ("LDA", "absy"): 0xB9,
    ("LDA", "indx"): 0xA1, ("LDA", "indy"): 0xB1,

    ("LDX", "imm"): 0xA2, ("LDX", "zp"): 0xA6, ("LDX", "zpy"): 0xB6,
    ("LDX", "abs"): 0xAE, ("LDX", "absy"): 0xBE,

    ("LDY", "imm"): 0xA0, ("LDY", "zp"): 0xA4, ("LDY", "zpx"): 0xB4,
    ("LDY", "abs"): 0xAC, ("LDY", "absx"): 0xBC,

    ("LSR", "acc"): 0x4A, ("LSR", "zp"): 0x46, ("LSR", "zpx"): 0x56,
    ("LSR", "abs"): 0x4E, ("LSR", "absx"): 0x5E,

    ("NOP", "imp"): 0xEA,

    ("ORA", "imm"): 0x09, ("ORA", "zp"): 0x05, ("ORA", "zpx"): 0x15,
    ("ORA", "abs"): 0x0D, ("ORA", "absx"): 0x1D, ("ORA", "absy"): 0x19,
    ("ORA", "indx"): 0x01, ("ORA", "indy"): 0x11,

    ("PHA", "imp"): 0x48, ("PHP", "imp"): 0x08,
    ("PLA", "imp"): 0x68, ("PLP", "imp"): 0x28,

    ("ROL", "acc"): 0x2A, ("ROL", "zp"): 0x26, ("ROL", "zpx"): 0x36,
    ("ROL", "abs"): 0x2E, ("ROL", "absx"): 0x3E,

    ("ROR", "acc"): 0x6A, ("ROR", "zp"): 0x66, ("ROR", "zpx"): 0x76,
    ("ROR", "abs"): 0x6E, ("ROR", "absx"): 0x7E,

    ("RTI", "imp"): 0x40, ("RTS", "imp"): 0x60,

    ("SBC", "imm"): 0xE9, ("SBC", "zp"): 0xE5, ("SBC", "zpx"): 0xF5,
    ("SBC", "abs"): 0xED, ("SBC", "absx"): 0xFD, ("SBC", "absy"): 0xF9,
    ("SBC", "indx"): 0xE1, ("SBC", "indy"): 0xF1,

    ("SEC", "imp"): 0x38, ("SED", "imp"): 0xF8, ("SEI", "imp"): 0x78,

    ("STA", "zp"): 0x85, ("STA", "zpx"): 0x95, ("STA", "abs"): 0x8D,
    ("STA", "absx"): 0x9D, ("STA", "absy"): 0x99,
    ("STA", "indx"): 0x81, ("STA", "indy"): 0x91,

    ("STX", "zp"): 0x86, ("STX", "zpy"): 0x96, ("STX", "abs"): 0x8E,
    ("STY", "zp"): 0x84, ("STY", "zpx"): 0x94, ("STY", "abs"): 0x8C,

    ("TAX", "imp"): 0xAA, ("TAY", "imp"): 0xA8, ("TSX", "imp"): 0xBA,
    ("TXA", "imp"): 0x8A, ("TXS", "imp"): 0x9A, ("TYA", "imp"): 0x98,
}

BRANCHES = {"BCC", "BCS", "BEQ", "BMI", "BNE", "BPL", "BVC", "BVS"}
MODE_SIZE = {
    "imp": 1, "acc": 1, "imm": 2, "zp": 2, "zpx": 2, "zpy": 2,
    "indx": 2, "indy": 2, "rel": 2, "abs": 3, "absx": 3, "absy": 3, "ind": 3,
}


def eval_expr(expr: str, symbols: Dict[str, int]) -> int:
    s = expr.strip()
    lo = False
    hi = False
    if s.startswith("<"):
        lo = True
        s = s[1:].strip()
    elif s.startswith(">"):
        hi = True
        s = s[1:].strip()

    # Replace hex ($xxxx) and binary (%xxxx) literals with Python syntax
    def repl_hex(m: re.Match) -> str:
        return "0x" + m.group(1)

    def repl_bin(m: re.Match) -> str:
        return "0b" + m.group(1)

    s = re.sub(r"\$([0-9A-Fa-f]+)", repl_hex, s)
    s = re.sub(r"%([01]+)", repl_bin, s)
    # Safe evaluation with symbols dict
    val = eval(s, {"__builtins__": {}}, symbols)
    if not isinstance(val, int):
        raise ValueError(f"Expression did not evaluate to int: {expr!r} -> {val!r}")
    if lo:
        return val & 0xFF
    if hi:
        return (val >> 8) & 0xFF
    return val


def is_zp_expr(expr: str, symbols: Dict[str, int], pass_num: int) -> bool:
    if pass_num == 1:
        # In pass 1, treat already-known < 0x100 literals/symbols as zp ONLY if
        # they are explicitly defined constants (no forward labels can be zp).
        try:
            v = eval_expr(expr, symbols)
            return 0 <= v <= 0xFF
        except Exception:
            return False
    v = eval_expr(expr, symbols)
    return 0 <= v <= 0xFF


def assemble_6502(src: str, org: int = 0xC000) -> Tuple[bytes, Dict[str, int]]:
    lines = src.splitlines()
    symbols: Dict[str, int] = {}

    # Pre-scan constants (=) so ZP sizing stays consistent between pass 1 & pass 2
    for raw in lines:
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        if "=" in line and not line.startswith("."):
            name, expr = [p.strip() for p in line.split("=", 1)]
            if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
                symbols[name] = eval_expr(expr, symbols)

    def run_pass(pass_num: int) -> bytearray:
        pc = org
        out = bytearray()
        branch_errors: List[str] = []
        for lineno, raw in enumerate(lines, 1):
            line = raw.split(";", 1)[0].strip()
            if not line:
                continue
            # Constant definition (already parsed, skip)
            if "=" in line and not line.startswith(".") and ":" not in line.split("=")[0]:
                name, expr = [p.strip() for p in line.split("=", 1)]
                if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
                    symbols[name] = eval_expr(expr, symbols)
                    continue

            # Labels
            while ":" in line:
                lbl, rest = line.split(":", 1)
                lbl = lbl.strip()
                if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", lbl):
                    raise SyntaxError(f"Line {lineno}: bad label {lbl!r}")
                if pass_num == 1:
                    if lbl in symbols:
                        raise SyntaxError(f"Line {lineno}: duplicate label {lbl!r}")
                    symbols[lbl] = pc
                else:
                    if symbols[lbl] != pc:
                        raise RuntimeError(
                            f"Phase error on label {lbl}: pass1=${symbols[lbl]:04X} != pass2=${pc:04X}"
                        )
                line = rest.strip()
                if not line:
                    break
            if not line:
                continue

            # Directives
            if line.startswith("."):
                parts = line.split(None, 1)
                d = parts[0].lower()
                arg = parts[1] if len(parts) > 1 else ""
                if d == ".org":
                    new_pc = eval_expr(arg, symbols)
                    if new_pc < pc:
                        raise ValueError(f"Line {lineno}: .org ${new_pc:04X} < pc ${pc:04X}")
                    if new_pc > pc:
                        out.extend(b"\x00" * (new_pc - pc))
                        pc = new_pc
                elif d == ".byte":
                    vals = [p.strip() for p in arg.split(",") if p.strip()]
                    for vexpr in vals:
                        v = eval_expr(vexpr, symbols) if pass_num == 2 else 0
                        if pass_num == 2:
                            if not (-128 <= v <= 255):
                                raise ValueError(f"Line {lineno}: .byte out of range: {v}")
                            out.append(v & 0xFF)
                        pc += 1
                elif d == ".word":
                    vals = [p.strip() for p in arg.split(",") if p.strip()]
                    for vexpr in vals:
                        v = eval_expr(vexpr, symbols) if pass_num == 2 else 0
                        if pass_num == 2:
                            out.append(v & 0xFF)
                            out.append((v >> 8) & 0xFF)
                        pc += 2
                else:
                    raise SyntaxError(f"Line {lineno}: unknown directive {d}")
                continue

            # Instruction
            parts = line.split(None, 1)
            op = parts[0].upper()
            operand = parts[1].strip() if len(parts) > 1 else ""

            if operand == "":
                mode = "imp"
                val = 0
            elif op in BRANCHES:
                mode = "rel"
                if pass_num == 2:
                    target = eval_expr(operand, symbols)
                    diff = target - (pc + 2)
                    if not (-128 <= diff <= 127):
                        branch_errors.append(
                            f"Line {lineno}: branch {op} {operand} out of range ({diff})"
                        )
                    val = diff & 0xFF
                else:
                    val = 0
            elif operand.upper() == "A" and (op, "acc") in OPCODES:
                mode = "acc"
                val = 0
            elif operand.startswith("#"):
                mode = "imm"
                val = (eval_expr(operand[1:], symbols) & 0xFF) if pass_num == 2 else 0
            elif operand.startswith("(") and operand.upper().endswith(",X)"):
                mode = "indx"
                inner = operand[1:-3].strip()
                val = eval_expr(inner, symbols) if pass_num == 2 else 0
                if pass_num == 2 and not (0 <= val <= 0xFF):
                    raise ValueError(f"Line {lineno}: indirect X must be zp: {inner}")
            elif operand.startswith("(") and operand.upper().endswith("),Y"):
                mode = "indy"
                inner = operand[1:-3].strip()
                val = eval_expr(inner, symbols) if pass_num == 2 else 0
                if pass_num == 2 and not (0 <= val <= 0xFF):
                    raise ValueError(f"Line {lineno}: indirect Y must be zp: {inner}")
            elif operand.startswith("(") and operand.endswith(")"):
                mode = "ind"
                inner = operand[1:-1].strip()
                val = eval_expr(inner, symbols) if pass_num == 2 else 0
            elif re.search(r",\s*X$", operand, re.IGNORECASE):
                expr = re.sub(r",\s*X$", "", operand, flags=re.IGNORECASE).strip()
                use_zp = (op, "zpx") in OPCODES and is_zp_expr(expr, symbols, pass_num)
                mode = "zpx" if use_zp else "absx"
                val = eval_expr(expr, symbols) if pass_num == 2 else 0
            elif re.search(r",\s*Y$", operand, re.IGNORECASE):
                expr = re.sub(r",\s*Y$", "", operand, flags=re.IGNORECASE).strip()
                use_zp = (op, "zpy") in OPCODES and is_zp_expr(expr, symbols, pass_num)
                mode = "zpy" if use_zp else "absy"
                val = eval_expr(expr, symbols) if pass_num == 2 else 0
            else:
                use_zp = (op, "zp") in OPCODES and is_zp_expr(operand, symbols, pass_num)
                mode = "zp" if use_zp else "abs"
                val = eval_expr(operand, symbols) if pass_num == 2 else 0

            if (op, mode) not in OPCODES:
                raise SyntaxError(f"Line {lineno}: invalid opcode/mode {op} {mode} ({line!r})")

            sz = MODE_SIZE[mode]
            if pass_num == 2:
                out.append(OPCODES[(op, mode)])
                if sz == 2:
                    out.append(val & 0xFF)
                elif sz == 3:
                    out.append(val & 0xFF)
                    out.append((val >> 8) & 0xFF)
            pc += sz
        if pass_num == 2 and branch_errors:
            raise ValueError("Out-of-range branches:\n" + "\n".join(branch_errors))
        return out

    run_pass(1)
    code = bytes(run_pass(2))
    return code, symbols


# =============================================================================
# 2. Graphics Bitmaps (Sprites & Pre-shifted Formation Alien Glyphs)
# =============================================================================

def parse_hires_sprite(rows: List[str]) -> bytes:
    """Convert 21 lines of 24 chars ('.' or '#') to 64-byte C64 hi-res sprite."""
    assert len(rows) <= 21
    data = bytearray(64)
    for r, line in enumerate(rows):
        line = line.ljust(24, ".")
        assert len(line) == 24, f"Bad sprite row len {len(line)}: {line!r}"
        for b in range(3):
            val = 0
            for bit in range(8):
                ch = line[b * 8 + bit]
                val = (val << 1) | (1 if ch != "." else 0)
            data[r * 3 + b] = val
    return bytes(data)


def parse_mc_sprite(rows: List[str]) -> bytes:
    """Convert 21 lines of 12 multicolor chars ('.'=00, '1'=01, '2'=10, '3'=11)."""
    cmap = {".": 0, "1": 1, "2": 2, "3": 3}
    assert len(rows) <= 21
    data = bytearray(64)
    for r, line in enumerate(rows):
        line = line.ljust(12, ".")
        assert len(line) == 12, f"Bad mc sprite row len {len(line)}: {line!r}"
        for b in range(3):
            val = 0
            for p in range(4):
                ch = line[b * 4 + p]
                val = (val << 2) | cmap[ch]
            data[r * 3 + b] = val
    return bytes(data)


def parse_alien_char10(rows: List[str]) -> bytes:
    """
    Convert 8 lines of 10-pixel wide hi-res alien into 16 bytes:
    [8 bytes left char (bits 7..0 = px 0..7), 8 bytes right char (bits 7..6 = px 8..9)].
    At init time, the 6502 routine pre-shifts these right by 0, 2, 4, 6 px cleanly
    within 16 pixels (no overflow past bit 0 of right char!).
    """
    assert len(rows) == 8
    left = bytearray(8)
    right = bytearray(8)
    for r, line in enumerate(rows):
        line = line.ljust(10, ".")
        assert len(line) == 10, f"Bad alien row len {len(line)}: {line!r}"
        bits = 0
        for ch in line:
            bits = (bits << 1) | (1 if ch != "." else 0)
        # Place into top 10 bits of 16-bit word
        w = bits << 6
        left[r] = (w >> 8) & 0xFF
        right[r] = w & 0xFF
    return bytes(left + right)


def parse_char8(rows: List[str]) -> bytes:
    assert len(rows) == 8
    out = bytearray(8)
    for r, line in enumerate(rows):
        line = line.ljust(8, ".")
        assert len(line) == 8
        val = 0
        for ch in line:
            val = (val << 1) | (1 if ch != "." else 0)
        out[r] = val
    return bytes(out)


def build_sprites() -> bytes:
    sprites: List[bytes] = []

    # Sprite 192: Player Ship (Multicolor: 1=Cyan $D025, 2=White $D027, 3=LtRed $D026)
    player = parse_mc_sprite([
        "............",
        "............",
        "............",
        "............",
        ".....22.....",
        ".....22.....",
        ".....33.....",
        "....1331....",
        "....2222....",
        "...122221...",
        "..11233211..",
        "..1.2332.1..",
        "..3.2222.3..",
        "..3.1..1.3..",
        "............",
        "............",
        "............",
        "............",
        "............",
        "............",
        "............",
    ])
    sprites.append(player)

    # Sprite 193: Player Missile (hi-res yellow crisp bolt)
    missile = parse_hires_sprite([
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "...........##...........",
        "...........##...........",
        "...........##...........",
        "...........##...........",
        "...........##...........",
        "...........##...........",
        "...........##...........",
        "...........##...........",
        "...........##...........",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
    ])
    sprites.append(missile)

    # Diving Alien Helper: embed a 10x8 pattern centered at x=6..15, y=5..12 (or double-tall!)
    def make_alien_sprite(pattern_10x10: List[str]) -> bytes:
        rows = ["." * 24 for _ in range(21)]
        for i, p in enumerate(pattern_10x10):
            p = p.ljust(10, ".")
            rows[5 + i] = "." * 7 + p + "." * 7
        return parse_hires_sprite(rows)

    # Sprites 194, 195: Flagship (Yellow)
    sprites.append(make_alien_sprite([
        "##..##..##",
        "###.##.###",
        ".########.",
        "##.####.##",
        "##########",
        ".#.####.#.",
        "...#..#...",
        "..##..##..",
    ]))
    sprites.append(make_alien_sprite([
        "..#.##.#..",
        ".########.",
        "###.##.###",
        "##.####.##",
        ".########.",
        "##.####.##",
        "#..#..#..#",
        "....##....",
    ]))

    # Sprites 196, 197: Red Guard
    sprites.append(make_alien_sprite([
        "..##..##..",
        "...####...",
        ".########.",
        "###.##.###",
        "##.####.##",
        ".#.####.#.",
        "#..#..#..#",
        "...#..#...",
    ]))
    sprites.append(make_alien_sprite([
        "..##..##..",
        "#..####..#",
        "##########",
        "###.##.###",
        ".#.####.#.",
        "...####...",
        "..#....#..",
        ".##....##.",
    ]))

    # Sprites 198, 199: Purple Wing
    sprites.append(make_alien_sprite([
        "#..####..#",
        "##.####.##",
        ".########.",
        "##.####.##",
        "##########",
        ".#.#..#.#.",
        "#..#..#..#",
        "..........",
    ]))
    sprites.append(make_alien_sprite([
        "...####...",
        ".#.####.#.",
        "##########",
        "##.####.##",
        ".########.",
        ".#.#..#.#.",
        "..#....#..",
        ".#......#.",
    ]))

    # Sprites 200, 201: Drone (Cyan / Lt.Green)
    sprites.append(make_alien_sprite([
        "...####...",
        ".########.",
        "##.####.##",
        "##########",
        ".##.##.##.",
        "#.#....#.#",
        "..#....#..",
        "..........",
    ]))
    sprites.append(make_alien_sprite([
        "...####...",
        ".########.",
        "##.####.##",
        "##########",
        ".##.##.##.",
        "..##..##..",
        ".#......#.",
        "..........",
    ]))

    # Sprites 202, 203: Alien Bomb (2 animation frames)
    sprites.append(parse_hires_sprite([
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "...........##...........",
        "..........####..........",
        "...........##...........",
        "...........##...........",
        "..........####..........",
        "...........##...........",
        "...........##...........",
        "..........####..........",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
    ]))
    sprites.append(parse_hires_sprite([
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "..........####..........",
        "...........##...........",
        "..........####..........",
        "...........##...........",
        "..........####..........",
        "...........##...........",
        "...........##...........",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
    ]))

    # Sprites 204, 205, 206: Explosion Frames (tight -> medium -> dispersing)
    sprites.append(parse_hires_sprite([
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "...........##...........",
        "........#..##..#........",
        ".........######.........",
        ".......#.######.#.......",
        ".......###.##.###.......",
        "........########........",
        ".......###.##.###.......",
        ".......#.######.#.......",
        ".........######.........",
        "........#..##..#........",
        "...........##...........",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
    ]))
    sprites.append(parse_hires_sprite([
        "........................",
        "........................",
        "........................",
        ".....#.....##.....#.....",
        "......#...#..#...#......",
        ".......#...##...#.......",
        "....#...#......#...#....",
        ".....#...##..##...#.....",
        "...#..#.#..##..#.#..#...",
        "....#..#...##...#..#....",
        "...###...#.##.#...###...",
        "....#..#...##...#..#....",
        "...#..#.#..##..#.#..#...",
        ".....#...##..##...#.....",
        "....#...#......#...#....",
        ".......#...##...#.......",
        "......#...#..#...#......",
        ".....#.....##.....#.....",
        "........................",
        "........................",
        "........................",
    ]))
    sprites.append(parse_hires_sprite([
        "........................",
        "....#..............#....",
        "..#........##........#..",
        "......#..........#......",
        "...#......#..#......#...",
        ".............#...#......",
        ".#....#..........#....#.",
        "........#......#........",
        "..#..................#..",
        "....#....#....#....#....",
        ".##....................#",
        "....#....#....#....#....",
        "..#..................#..",
        "........#......#........",
        ".#....#..........#....#.",
        "......#...#.............",
        "...#......#..#......#...",
        "......#..........#......",
        "..#........##........#..",
        "....#..............#....",
        "........................",
    ]))

    # Sprite 111 (SPR_BASE+15): Bonus Mystery Ship (flashing golden saucer!)
    bonus_ufo = parse_hires_sprite([
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        ".........######.........",
        ".......##########.......",
        "......############......",
        "....##.##..##..##.##....",
        "...##################...",
        "..####################..",
        "...##################...",
        "....####..####..####....",
        "......##...##...##......",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
    ])
    sprites.append(bonus_ufo)

    assert len(sprites) == 16
    blob = b"".join(sprites)
    assert len(blob) == 1024
    return blob


def build_base_chars() -> Tuple[bytes, bytes]:
    """
    Returns:
      - alien_bases: 8 frames x 16 bytes = 128 bytes (4 types x 2 frames)
        Stored directly inside ML data table so 6502 pre-shifts them into $3A00-$3BFF!
      - extra_chars: 8 chars x 8 bytes = 64 bytes -> placed at $3C00-$3C3F (chars 128..135)
    """
    alien_frames = [
        # Type 0: Flagship frame 0 & 1
        parse_alien_char10([
            "##..##..##",
            "###.##.###",
            ".########.",
            "##.####.##",
            "##########",
            ".#.####.#.",
            "...#..#...",
            "..##..##..",
        ]),
        parse_alien_char10([
            "..#.##.#..",
            ".########.",
            "###.##.###",
            "##.####.##",
            ".########.",
            "##.####.##",
            "#..#..#..#",
            "....##....",
        ]),
        # Type 1: Red Guard frame 0 & 1
        parse_alien_char10([
            "..##..##..",
            "...####...",
            ".########.",
            "###.##.###",
            "##.####.##",
            ".#.####.#.",
            "#..#..#..#",
            "...#..#...",
        ]),
        parse_alien_char10([
            "..##..##..",
            "#..####..#",
            "##########",
            "###.##.###",
            ".#.####.#.",
            "...####...",
            "..#....#..",
            ".##....##.",
        ]),
        # Type 2: Purple Wing frame 0 & 1
        parse_alien_char10([
            "#..####..#",
            "##.####.##",
            ".########.",
            "##.####.##",
            "##########",
            ".#.#..#.#.",
            "#..#..#..#",
            "..........",
        ]),
        parse_alien_char10([
            "...####...",
            ".#.####.#.",
            "##########",
            "##.####.##",
            ".########.",
            ".#.#..#.#.",
            "..#....#..",
            ".#......#.",
        ]),
        # Type 3: Drone (Cyan/Green) frame 0 & 1
        parse_alien_char10([
            "...####...",
            ".########.",
            "##.####.##",
            "##########",
            ".##.##.##.",
            "#.#....#.#",
            "..#....#..",
            "..........",
        ]),
        parse_alien_char10([
            "...####...",
            ".########.",
            "##.####.##",
            "##########",
            ".##.##.##.",
            "..##..##..",
            ".#......#.",
            "..........",
        ]),
    ]

    extra = [
        # Char 128..131: 4 vertical star steps
        parse_char8([
            "........",
            "...#....",
            "........",
            "........",
            "........",
            "........",
            "........",
            "........",
        ]),
        parse_char8([
            "........",
            "........",
            "........",
            "...#....",
            "........",
            "........",
            "........",
            "........",
        ]),
        parse_char8([
            "........",
            "........",
            "........",
            "........",
            "........",
            "...#....",
            "........",
            "........",
        ]),
        parse_char8([
            "........",
            "........",
            "........",
            "........",
            "........",
            "........",
            "........",
            "...#....",
        ]),
        # Char 132: Mini life ship icon
        parse_char8([
            "...##...",
            "...##...",
            "..####..",
            ".######.",
            "##.##.##",
            "##.##.##",
            "#......#",
            "........",
        ]),
        # Char 133: Wave flag icon
        parse_char8([
            ".#####..",
            ".######.",
            ".#####..",
            ".#..#...",
            ".#......",
            ".#......",
            ".#......",
            "###.....",
        ]),
        # Char 134: Sparkle star (title)
        parse_char8([
            "........",
            "...#....",
            "...#....",
            ".#####..",
            "...#....",
            "...#....",
            "........",
            "........",
        ]),
        # Char 135: Subtle horizontal divider
        parse_char8([
            "........",
            "........",
            "........",
            "########",
            "........",
            "........",
            "........",
            "........",
        ]),
    ]
    return b"".join(alien_frames), b"".join(extra)


# =============================================================================
# 3. 6502 Machine Language Game Engine ($C000)
# =============================================================================

def generate_ml_source(alien_bases: bytes) -> str:
    # Build smooth Galaxian dive sine offset table (-32..+32 signed, 32 steps)
    sine_vals = [int(round(math.sin(2.0 * math.pi * i / 32.0) * 3.0)) for i in range(32)]
    # In 6502 signed dx per frame: smooth graceful curves left/right!
    sine_str = ", ".join(str(v & 0xFF) for v in sine_vals)

    # Embed alien base frames (128 bytes) directly in ML data
    alien_bytes = ", ".join(f"${b:02X}" for b in alien_bases)

    # Screen RAM row addresses ($0400 + r*40) and Color RAM ($D800 + r*40)
    scr_lo = ", ".join(f"${(0x0400 + r * 40) & 0xFF:02X}" for r in range(25))
    scr_hi = ", ".join(f"${((0x0400 + r * 40) >> 8) & 0xFF:02X}" for r in range(25))
    col_hi = ", ".join(f"${((0xD800 + r * 40) >> 8) & 0xFF:02X}" for r in range(25))

    return f"""
; --- Zero-page scratch pointers (guaranteed safe for BASIC V2) ---
PTR_LO      = $FB
PTR_HI      = $FC
PTR2_LO     = $FD
PTR2_HI     = $FE

; --- Hardware Registers ---
VIC_SP0X    = $D000
VIC_SP0Y    = $D001
VIC_MSBX    = $D010
VIC_CTRL1   = $D011
VIC_RASTER  = $D012
VIC_SPENA   = $D015
VIC_CTRL2   = $D016
VIC_MEMPTR  = $D018
VIC_SPMC    = $D01C
VIC_BORDER  = $D020
VIC_BG      = $D021
VIC_SPMC0   = $D025
VIC_SPMC1   = $D026
VIC_SP0COL  = $D027

SID_V1FL    = $D400
SID_V1FH    = $D401
SID_V1CR    = $D404
SID_V1AD    = $D405
SID_V1SR    = $D406
SID_V2FL    = $D407
SID_V2FH    = $D408
SID_V2CR    = $D40B
SID_V2AD    = $D40C
SID_V2SR    = $D40D
SID_V3FL    = $D40E
SID_V3FH    = $D40F
SID_V3CR    = $D412
SID_V3AD    = $D413
SID_V3SR    = $D414
SID_VOL     = $D418

CIA1_PA     = $DC00
CIA1_PB     = $DC01
CIA1_DDRA   = $DC02
CIA1_DDRB   = $DC03
CIA1_ICR    = $DC0D

SCREEN      = $0400
COLOR_RAM   = $D800
SPR_PTRS    = $07F8
CHAR_RAM    = $3800
SPR_BASE    = 192          ; $3000 / 64

; --- Shared BASIC <-> ML Mailbox ($C7E0 - $C7FF) ---
MB_STATUS   = $C7E0        ; 0=playing, 1=wave clear, 2=game over, 3=run/stop
MB_WAVE     = $C7E1        ; 1..99
MB_LIVES    = $C7E2        ; 0..5
MB_ALIENS   = $C7E3        ; 0..36
MB_SCORE0   = $C7E4        ; BCD lo (ones/tens)
MB_SCORE1   = $C7E5        ; BCD mid (hundreds/thousands)
MB_SCORE2   = $C7E6        ; BCD hi
MB_HI0      = $C7E7        ; BCD hi-score lo
MB_HI1      = $C7E8        ; BCD hi-score mid
MB_HI2      = $C7E9        ; BCD hi-score hi
MB_BONUS_TH = $C7EA        ; BCD threshold in thousands (starts $03 = 3000)
MB_NEW_HI   = $C7EB        ; 1 if new hi-score beaten

; --- ML Variables ($C800 - $C8FF) ---
VAR_FRAME   = $C800        ; Frame counter
VAR_INPUT   = $C801        ; bit0=left, bit1=right, bit2=fire, bit3=runstop
VAR_RNG     = $C802        ; 8-bit Galois LFSR
VAR_PL_XLO  = $C803        ; Player sprite X lo
VAR_PL_XHI  = $C804        ; Player sprite X hi
VAR_PL_Y    = $C805        ; Player sprite Y (216)
VAR_PL_STA  = $C806        ; 0=alive, 1=invuln, 2=exploding, 3=respawn wait
VAR_PL_TMR  = $C807        ; Player state timer
VAR_MS_ACT  = $C808        ; 0=ready, 1=flying, 2=exploding
VAR_MS_XLO  = $C809
VAR_MS_XHI  = $C80A
VAR_MS_Y    = $C80B
VAR_MS_EXP  = $C80C
VAR_FIRE_PR = $C80D        ; Edge-latch for fire button

VAR_FX      = $C810        ; Formation left char column (for slot col=0)
VAR_FPX     = $C811        ; Formation sub-char shift index (0..3 -> 0,2,4,6 px)
VAR_FDIR    = $C812        ; 0=right, 1=left
VAR_FTMR    = $C813        ; Formation step timer
VAR_FSPD    = $C814        ; Frames per formation 2px step
VAR_FANIM   = $C815        ; Wing animation frame (0 or 1)
VAR_FATMR   = $C816        ; Animation flip timer
VAR_FMINC   = $C817        ; Current leftmost occupied column (0..9)
VAR_FMAXC   = $C818        ; Current rightmost occupied column (0..9)
VAR_DIVE_CD = $C819        ; Cooldown before next alien dives
VAR_DIVE_MX = $C81A        ; Max simultaneous divers (2..4)
VAR_BOMB_CD = $C81B        ; Bomb cooldown
VAR_SND1_T  = $C81C        ; Voice 1 laser timer
VAR_SND1_F  = $C81D        ; Voice 1 freq hi
VAR_SND2_T  = $C81E        ; Voice 2 explosion timer
VAR_SND2_F  = $C81F        ; Voice 2 freq hi
VAR_SND3_T  = $C820        ; Voice 3 pulse/dive timer
VAR_SND3_PH = $C821        ; Voice 3 march toggle
VAR_TMP0    = $C822
VAR_TMP1    = $C823
VAR_TMP2    = $C824
VAR_TMP3    = $C825
VAR_TMP4    = $C826
VAR_TMP5    = $C827
VAR_TMP6    = $C828
VAR_TMP7    = $C829
VAR_SH_IDX  = $C82A        ; Shift builder index
VAR_SH_F    = $C82B        ; Shift builder frame index

; Formation alive grid (5 rows x 10 cols = 50 bytes at $C830-$C861)
; 0=dead, 1=in formation, 2=diving
FORM_ALIVE  = $C830

; Diver slots (4 divers, mapped to sprites 2..5)
D_ACT       = $C864        ; 0=free, 1=diving, 2=exploding (4)
D_SLOT      = $C868        ; 0..49 (4)
D_TYPE      = $C86C        ; 0..3 (4)
D_COL       = $C870        ; VIC color (4)
D_XLO       = $C874        ; 9-bit X lo (4)
D_XHI       = $C878        ; 9-bit X hi (4)
D_Y         = $C87C        ; Y (4)
D_PH        = $C880        ; dive phase (4)
D_DIR       = $C884        ; peel direction 0=R,1=L (4)
D_EXP       = $C888        ; explosion timer (4)
D_SPD       = $C88C        ; Y speed (4)

; Alien bombs (2 bombs, mapped to sprites 6..7)
B_ACT       = $C890        ; 0=free, 1=active (2)
B_XLO       = $C892        ; (2)
B_XHI       = $C894        ; (2)
B_Y         = $C896        ; (2)
B_SPD       = $C898        ; (2)

; Starfield (16 stars)
ST_COL      = $C8A0        ; screen column 0..39 (16)
ST_ROW      = $C8B0        ; screen row 2..23 (16)
ST_SUB      = $C8C0        ; sub-char 0..3 (16)
ST_SPD      = $C8D0        ; frame divider 1..3 (16)
ST_TMR      = $C8E0        ; timer (16)
ST_CLR      = $C8F0        ; color (16)

; =============================================================================
; Fixed Entry Point Jump Table ($C000)
; =============================================================================
    .org $C000
    JMP ml_init            ; SYS 49152 ($C000)
    JMP ml_new_wave        ; SYS 49155 ($C003)
    JMP ml_play            ; SYS 49158 ($C006)
    JMP ml_wait_fire       ; SYS 49161 ($C009)
    JMP ml_draw_hud        ; SYS 49164 ($C00C)

; =============================================================================
; ml_init ($C000 -> JMP): Copy Char ROM, pre-shift aliens, init VIC/SID/HI
; =============================================================================
ml_init:
    SEI
    ; Copy chars 0..63 ($D000-$D1FF, 512 bytes) from Char ROM to $3800-$39FF
    LDA $01
    PHA
    AND #$FB               ; clear bit 2 -> Char ROM visible at $D000
    STA $01
    LDX #$00
init_cp1:
    LDA $D000,X
    STA CHAR_RAM,X
    LDA $D100,X
    STA CHAR_RAM+$100,X
    INX
    BNE init_cp1
    PLA
    STA $01
    CLI

    ; Pre-shift 8 alien base frames (4 types x 2 frames) x 4 shifts (0,2,4,6 px)
    ; Output goes to $3A00-$3BFF (chars 64..127, 1024 bytes)
    LDA #<alien_base_data
    STA PTR_LO
    LDA #>alien_base_data
    STA PTR_HI
    LDA #$00
    STA PTR2_LO
    LDA #$62               ; $6200 (char 64 in Bank 1)
    STA PTR2_HI            ; PTR2 = $3A00 (char 64)

    LDA #$00
    STA VAR_SH_F           ; frame index 0..7
sh_frame_loop:
    LDA #$00
    STA VAR_SH_IDX         ; shift index 0..3
sh_shift_loop:
    LDY #$00               ; row 0..7
sh_row_loop:
    LDA (PTR_LO),Y         ; left byte
    STA VAR_TMP0
    TYA
    CLC
    ADC #$08
    TAY
    LDA (PTR_LO),Y         ; right byte
    STA VAR_TMP1
    TYA
    SEC
    SBC #$08
    TAY

    ; Shift right by 2 * VAR_SH_IDX pixels
    LDX VAR_SH_IDX
    BEQ sh_no_shift
sh_bit_loop:
    LSR VAR_TMP0
    ROR VAR_TMP1
    LSR VAR_TMP0
    ROR VAR_TMP1
    DEX
    BNE sh_bit_loop
sh_no_shift:
    ; Store left char byte at PTR2 + Y
    LDA VAR_TMP0
    STA (PTR2_LO),Y
    ; Store right char byte at PTR2 + Y + 8
    TYA
    CLC
    ADC #$08
    TAY
    LDA VAR_TMP1
    STA (PTR2_LO),Y
    TYA
    SEC
    SBC #$08
    TAY

    INY
    CPY #$08
    BNE sh_row_loop

    ; Advance PTR2 by 16 bytes (next shifted pair)
    LDA PTR2_LO
    CLC
    ADC #$10
    STA PTR2_LO
    BCC sh_p2nc
    INC PTR2_HI
sh_p2nc:
    INC VAR_SH_IDX
    LDA VAR_SH_IDX
    CMP #$04
    BNE sh_shift_loop

    ; Advance PTR by 16 bytes (next base alien frame)
    LDA PTR_LO
    CLC
    ADC #$10
    STA PTR_LO
    BCC sh_p1nc
    INC PTR_HI
sh_p1nc:
    INC VAR_SH_F
    LDA VAR_SH_F
    CMP #$08
    BNE sh_frame_loop

    ; Configure VIC-II: Black border/bg, Hi-res screen at $0400, Charset at $3800
    LDA #$00
    STA VIC_BORDER
    STA VIC_BG
    STA VIC_SPENA          ; hide all sprites
    LDA #$1B
    STA VIC_CTRL1
    LDA #$08
    STA VIC_CTRL2
    LDA #$1E               ; Screen $0400, Charset $3800
    STA VIC_MEMPTR

    ; Sprite multicolor setup (ONLY sprite 0 = player ship is multicolor!)
    LDA #$01
    STA VIC_SPMC
    LDA #$03               ; Cyan wing accents
    STA VIC_SPMC0
    LDA #$0A               ; Lt.Red cockpit/fins
    STA VIC_SPMC1
    LDA #$01               ; White body
    STA VIC_SP0COL
    LDA #$07               ; Yellow missile
    STA VIC_SP0COL+1
    LDA #$01               ; White bombs
    STA VIC_SP0COL+6
    STA VIC_SP0COL+7

    ; Init SID (silence + max volume)
    JSR sid_clear
    LDA #$0F
    STA SID_VOL

    ; Init RNG seed
    LDA #$A7
    STA VAR_RNG

    ; Default Hi-Score = 001000 (BCD)
    LDA #$00
    STA MB_HI0
    LDA #$10
    STA MB_HI1
    LDA #$00
    STA MB_HI2
    STA MB_NEW_HI

    ; Initialize starfield positions
    JSR init_stars
    RTS

; =============================================================================
; init_stars: seed 16 stars across rows 2..23
; =============================================================================
init_stars:
    LDX #$0F
ist_loop:
    LDA star_init_col,X
    STA ST_COL,X
    LDA star_init_row,X
    STA ST_ROW,X
    TXA
    AND #$03
    STA ST_SUB,X
    LDA star_init_spd,X
    STA ST_SPD,X
    STA ST_TMR,X
    LDA star_init_clr,X
    STA ST_CLR,X
    DEX
    BPL ist_loop
    RTS

; =============================================================================
; ml_new_wave: initialize 36-alien formation, reset sprites, draw screen
; =============================================================================
ml_new_wave:
    ; Reset formation grid: 5 rows x 10 cols
    LDX #49
    LDA #$00
nw_clr:
    STA FORM_ALIVE,X
    DEX
    BPL nw_clr

    ; Row 0 (cols 4, 5): 2 Flagships
    LDA #$01
    STA FORM_ALIVE+4
    STA FORM_ALIVE+5
    ; Row 1 (cols 2..7): 6 Red Guards
    LDX #2
nw_r1:
    STA FORM_ALIVE+10,X
    INX
    CPX #8
    BNE nw_r1
    ; Row 2 (cols 1..8): 8 Purple Wing
    LDX #1
nw_r2:
    STA FORM_ALIVE+20,X
    INX
    CPX #9
    BNE nw_r2
    ; Row 3 (cols 0..9): 10 Cyan Drones
    LDX #0
nw_r3:
    STA FORM_ALIVE+30,X
    INX
    CPX #10
    BNE nw_r3
    ; Row 4 (cols 0..9): 10 Green Drones
    LDX #0
nw_r4:
    STA FORM_ALIVE+40,X
    INX
    CPX #10
    BNE nw_r4

    LDA #36
    STA MB_ALIENS

    ; Reset formation position & wave-scaled speed
    LDA #$0A               ; centered (col 10..29)
    STA VAR_FX
    LDA #$00
    STA VAR_FPX
    STA VAR_FDIR
    STA VAR_FANIM
    STA VAR_FTMR
    STA VAR_FATMR
    STA VAR_FMINC
    LDA #$09
    STA VAR_FMAXC

    ; Speed scales with wave: 4 (w1), 3 (w2-3), 2 (w4-6), 1 (w7+)
    LDA MB_WAVE
    CMP #$02
    BCC nw_s4
    CMP #$04
    BCC nw_s3
    CMP #$07
    BCC nw_s2
    LDA #$01
    BNE nw_s_st
nw_s4:
    LDA #$04
    BNE nw_s_st
nw_s3:
    LDA #$03
    BNE nw_s_st
nw_s2:
    LDA #$02
nw_s_st:
    STA VAR_FSPD

    ; Max divers scales with wave (2 on w1, 3 on w2-3, 4 on w4+)
    LDA MB_WAVE
    CMP #$02
    BCC nw_dm2
    CMP #$04
    BCC nw_dm3
    LDA #$04
    BNE nw_dm_st
nw_dm2:
    LDA #$02
    BNE nw_dm_st
nw_dm3:
    LDA #$03
nw_dm_st:
    STA VAR_DIVE_MX
    LDA #55
    STA VAR_DIVE_CD
    LDA #40
    STA VAR_BOMB_CD

    ; Clear divers & bombs
    LDX #$03
    LDA #$00
nw_cd:
    STA D_ACT,X
    DEX
    BPL nw_cd
    LDX #$01
nw_cb:
    STA B_ACT,X
    DEX
    BPL nw_cb

    ; Reset player ship & missile
    LDA #168
    STA VAR_PL_XLO
    LDA #$00
    STA VAR_PL_XHI
    LDA #216
    STA VAR_PL_Y
    LDA #$00
    STA VAR_PL_STA
    STA VAR_PL_TMR
    STA VAR_MS_ACT
    STA VAR_SND1_T
    STA VAR_SND2_T
    STA VAR_SND3_T
    STA MB_STATUS

    ; Reset sprite pointers for player & missile
    LDA #SPR_BASE
    STA SPR_PTRS+0
    LDA #SPR_BASE+1
    STA SPR_PTRS+1
    LDA #SPR_BASE+10
    STA SPR_PTRS+6
    STA SPR_PTRS+7

    ; Enable only player sprite
    LDA #$01
    STA VIC_SPENA
    JSR sync_player_sprite

    ; Draw clean playfield (preserve rows 0-1 HUD)
    JSR clear_playfield
    JSR draw_divider
    JSR ml_draw_hud
    JSR draw_stars_all
    JSR draw_formation_full
    RTS

; =============================================================================
; ml_play: main 50fps PAL raster-synced game loop
; Returns when MB_STATUS != 0 (1=wave cleared, 2=game over, 3=run/stop)
; =============================================================================
ml_play:
    SEI
    LDA #$7F
    STA CIA1_ICR           ; disable CIA1 timer IRQ during game loop
    LDA CIA1_ICR           ; ack pending
    LDA #$00
    STA MB_STATUS

play_loop:
    ; Sync cleanly to bottom border (raster line 250)
wait_not_250:
    LDA VIC_RASTER
    CMP #250
    BEQ wait_not_250
wait_250:
    LDA VIC_RASTER
    CMP #250
    BNE wait_250

    INC VAR_FRAME
    JSR rng_next

    ; 1. Read Joystick Port 2 + Keyboard (Z/X/SPACE + RUN/STOP)
    JSR read_input
    LDA VAR_INPUT
    AND #$08               ; RUN/STOP?
    BEQ no_stop
    LDA #$03
    STA MB_STATUS
    JMP play_exit
no_stop:

    ; 2. Update scrolling parallax starfield (during VBlank!)
    JSR update_stars

    ; 3. Update alien formation march & wing animation
    JSR update_formation

    ; 4. Update player ship (move, fire, invuln blink, respawn)
    JSR update_player

    ; 5. Update player missile & check collisions (divers + formation)
    JSR update_missile

    ; 6. Spawn & update diving aliens + alien bombs
    JSR update_diver_spawner
    JSR update_divers
    JSR update_bombs

    ; 7. Update SID sound engine
    JSR update_sound

    ; 8. Check wave clear!
    LDA MB_ALIENS
    BNE check_status
    LDA #$01
    STA MB_STATUS
    JMP play_exit

check_status:
    LDA MB_STATUS
    BEQ play_loop

play_exit:
    ; Restore sprites & SID silence & CIA1 IRQ before returning to BASIC
    LDA #$00
    STA VIC_SPENA
    JSR sid_clear
    LDA #$FF
    STA CIA1_DDRA
    LDA #$00
    STA CIA1_DDRB
    LDA #$81
    STA CIA1_ICR           ; re-enable CIA1 timer A IRQ for KERNAL/BASIC
    CLI
    RTS

; =============================================================================
; ml_wait_fire: animate starfield gently until SPACE or Joy2 Fire pressed
; =============================================================================
ml_wait_fire:
    SEI
    LDA #$7F
    STA CIA1_ICR
    LDA CIA1_ICR
    ; Wait for fire release first so held button doesn't skip screen
wf_rel:
    JSR wait_vbl
    JSR update_stars
    JSR read_input
    LDA VAR_INPUT
    AND #$04
    BNE wf_rel
wf_wait:
    JSR wait_vbl
    JSR update_stars
    JSR read_input
    LDA VAR_INPUT
    AND #$04
    BEQ wf_wait
    ; Restore CIA1 for BASIC
    LDA #$FF
    STA CIA1_DDRA
    LDA #$00
    STA CIA1_DDRB
    LDA #$81
    STA CIA1_ICR
    CLI
    RTS

wait_vbl:
wv1:
    LDA VIC_RASTER
    CMP #250
    BEQ wv1
wv2:
    LDA VIC_RASTER
    CMP #250
    BNE wv2
    RTS

; =============================================================================
; read_input: combines Joystick Port 2 + Keyboard Z/X/SPACE + RUN/STOP
; Result in VAR_INPUT: bit0=LEFT, bit1=RIGHT, bit2=FIRE, bit3=RUN/STOP
; =============================================================================
read_input:
    LDA #$00
    STA VAR_INPUT

    ; First read Joystick Port 2 cleanly (temporarily DDRA = $00)
    LDA #$00
    STA CIA1_DDRA
    LDA CIA1_PA
    TAX                    ; save raw Joy2 byte
    LDA #$FF
    STA CIA1_DDRA          ; restore DDRA for keyboard matrix scan
    LDA #$00
    STA CIA1_DDRB

    TXA
    AND #$04               ; Joy2 Left
    BNE ri_j_nr
    LDA VAR_INPUT
    ORA #$01
    STA VAR_INPUT
ri_j_nr:
    TXA
    AND #$08               ; Joy2 Right
    BNE ri_j_nf
    LDA VAR_INPUT
    ORA #$02
    STA VAR_INPUT
ri_j_nf:
    TXA
    AND #$10               ; Joy2 Fire
    BNE ri_kb
    LDA VAR_INPUT
    ORA #$04
    STA VAR_INPUT

ri_kb:
    ; Scan Z (Row 1 = $FD, Col 4 = $10)
    LDA #$FD
    STA CIA1_PA
    LDA CIA1_PB
    AND #$10
    BNE ri_no_z
    LDA VAR_INPUT
    ORA #$01
    STA VAR_INPUT
ri_no_z:
    ; Scan X (Row 2 = $FB, Col 7 = $80)
    LDA #$FB
    STA CIA1_PA
    LDA CIA1_PB
    AND #$80
    BNE ri_no_x
    LDA VAR_INPUT
    ORA #$02
    STA VAR_INPUT
ri_no_x:
    ; Scan SPACE (Row 7 = $7F, Col 4 = $10) and RUN/STOP (Col 7 = $80)
    LDA #$7F
    STA CIA1_PA
    LDA CIA1_PB
    TAY
    AND #$10
    BNE ri_no_sp
    LDA VAR_INPUT
    ORA #$04
    STA VAR_INPUT
ri_no_sp:
    TYA
    AND #$80
    BNE ri_no_rs
    LDA VAR_INPUT
    ORA #$08
    STA VAR_INPUT
ri_no_rs:
    LDA #$FF
    STA CIA1_PA
    RTS

; =============================================================================
; rng_next: 8-bit Galois LFSR
; =============================================================================
rng_next:
    LDA VAR_RNG
    ASL A
    BCC rn_ok
    EOR #$1D
rn_ok:
    STA VAR_RNG
    RTS

; =============================================================================
; Player Ship Update
; =============================================================================
update_player:
    LDA VAR_PL_STA
    CMP #$02               ; exploding?
    BEQ up_exploding
    CMP #$03               ; respawn wait?
    BEQ up_wait

    ; Invulnerability blink countdown
    CMP #$01
    BNE up_move
    DEC VAR_PL_TMR
    BNE up_blink
    LDA #$00
    STA VAR_PL_STA
    LDA VIC_SPENA
    ORA #$01
    STA VIC_SPENA
    JMP up_move
up_blink:
    LDA VAR_PL_TMR
    AND #$04
    BEQ up_hide
    LDA VIC_SPENA
    ORA #$01
    STA VIC_SPENA
    JMP up_move
up_hide:
    LDA VIC_SPENA
    AND #$FE
    STA VIC_SPENA

up_move:
    ; Move Left (speed = 3 px/frame -> silky fast!)
    LDA VAR_INPUT
    AND #$01
    BEQ up_chk_r
    LDA VAR_PL_XLO
    SEC
    SBC #$03
    STA VAR_PL_XLO
    BCS up_clamp_l
    DEC VAR_PL_XHI
up_clamp_l:
    LDA VAR_PL_XHI
    BNE up_chk_r
    LDA VAR_PL_XLO
    CMP #30
    BCS up_chk_r
    LDA #30
    STA VAR_PL_XLO

up_chk_r:
    ; Move Right
    LDA VAR_INPUT
    AND #$02
    BEQ up_chk_fire
    LDA VAR_PL_XLO
    CLC
    ADC #$03
    STA VAR_PL_XLO
    BCC up_clamp_r
    INC VAR_PL_XHI
up_clamp_r:
    LDA VAR_PL_XHI
    BEQ up_chk_fire
    LDA VAR_PL_XLO
    CMP #54                ; 256 + 54 = 310 max X
    BCC up_chk_fire
    LDA #54
    STA VAR_PL_XLO

up_chk_fire:
    JSR sync_player_sprite

    ; Fire (edge-triggered OR fast auto-refire once missile cleared)
    LDA VAR_INPUT
    AND #$04
    BEQ up_no_fire
    LDA VAR_MS_ACT
    BNE up_done
    ; Spawn missile at player nose!
    LDA #$01
    STA VAR_MS_ACT
    LDA VAR_PL_XLO
    STA VAR_MS_XLO
    LDA VAR_PL_XHI
    STA VAR_MS_XHI
    LDA VAR_PL_Y
    SEC
    SBC #$08
    STA VAR_MS_Y
    LDA #SPR_BASE+1
    STA SPR_PTRS+1
    LDA #$07
    STA VIC_SP0COL+1
    LDA VIC_SPENA
    ORA #$02
    STA VIC_SPENA
    JSR sync_missile_sprite
    JSR sfx_laser
up_no_fire:
up_done:
    RTS

up_exploding:
    DEC VAR_PL_TMR
    BEQ up_exp_done
    ; Switch explosion frames
    LDA VAR_PL_TMR
    CMP #24
    BCS up_ef0
    CMP #12
    BCS up_ef1
    LDA #SPR_BASE+14
    BNE up_ef_st
up_ef0:
    LDA #SPR_BASE+12
    BNE up_ef_st
up_ef1:
    LDA #SPR_BASE+13
up_ef_st:
    STA SPR_PTRS+0
    RTS
up_exp_done:
    ; Hide player sprite, pause before respawn or game over
    LDA VIC_SPENA
    AND #$FE
    STA VIC_SPENA
    LDA #$03
    STA VAR_PL_STA
    LDA #55                ; ~1.1 sec pause
    STA VAR_PL_TMR
    RTS

up_wait:
    DEC VAR_PL_TMR
    BNE up_wait_rts
    LDA MB_LIVES
    BNE up_respawn
    ; Game Over!
    LDA #$02
    STA MB_STATUS
    RTS
up_respawn:
    ; Reset player ship centered with invulnerability shield
    LDA #168
    STA VAR_PL_XLO
    LDA #$00
    STA VAR_PL_XHI
    LDA #SPR_BASE
    STA SPR_PTRS+0
    LDA #$01
    STA VIC_SPMC
    LDA #$01
    STA VIC_SP0COL
    LDA #$01
    STA VAR_PL_STA
    LDA #90                ; ~1.8s blink invulnerability
    STA VAR_PL_TMR
    LDA VIC_SPENA
    ORA #$01
    STA VIC_SPENA
    JSR sync_player_sprite
up_wait_rts:
    RTS

kill_player:
    ; Ignore if already invulnerable or exploding
    LDA VAR_PL_STA
    BNE kp_rts
    DEC MB_LIVES
    JSR ml_draw_hud
    ; Clear active bombs for fairness
    LDA #$00
    STA B_ACT
    STA B_ACT+1
    LDA VIC_SPENA
    AND #$3F
    STA VIC_SPENA
    ; Turn player sprite into bright yellow/red explosion!
    LDA #$02
    STA VAR_PL_STA
    LDA #36
    STA VAR_PL_TMR
    LDA #$00
    STA VIC_SPMC           ; hi-res explosion
    LDA #$0A               ; bright light red/orange
    STA VIC_SP0COL
    LDA #SPR_BASE+12
    STA SPR_PTRS+0
    JSR sfx_big_explosion
kp_rts:
    RTS

sync_player_sprite:
    LDX #$00
    LDA VAR_PL_XLO
    LDY VAR_PL_XHI
    JSR set_sprite_x
    LDA VAR_PL_Y
    STA VIC_SP0Y
    RTS

sync_missile_sprite:
    LDX #$01
    LDA VAR_MS_XLO
    LDY VAR_MS_XHI
    JSR set_sprite_x
    LDA VAR_MS_Y
    STA VIC_SP0Y+2
    RTS

; =============================================================================
; set_sprite_x: X=sprite (0..7), A=X lo, Y=X hi (0/1)
; =============================================================================
set_sprite_x:
    STA VAR_TMP0
    TXA
    ASL A
    TAX
    LDA VAR_TMP0
    STA VIC_SP0X,X
    TXA
    LSR A
    TAX
    CPY #$00
    BEQ ssx_clr
    LDA VIC_MSBX
    ORA bit_mask,X
    STA VIC_MSBX
    RTS
ssx_clr:
    LDA VIC_MSBX
    AND inv_mask,X
    STA VIC_MSBX
    RTS

; =============================================================================
; Player Missile Update + Collision vs Divers & Formation
; =============================================================================
update_missile:
    LDA VAR_MS_ACT
    BNE um_active
    RTS
um_active:
    CMP #$02
    BNE um_fly
    JMP um_exp
um_fly:

    ; Move missile up by 6 px/frame
    LDA VAR_MS_Y
    SEC
    SBC #$06
    STA VAR_MS_Y
    CMP #56
    BCS um_chk_col
    ; Off top of combat zone
    LDA #$00
    STA VAR_MS_ACT
    LDA VIC_SPENA
    AND #$FD
    STA VIC_SPENA
    RTS

um_chk_col:
    JSR sync_missile_sprite
    ; Compute missile center: (cx = ms_x + 12, cy = ms_y + 9)
    LDA VAR_MS_XLO
    CLC
    ADC #12
    STA VAR_TMP2           ; cx lo
    LDA VAR_MS_XHI
    ADC #$00
    STA VAR_TMP3           ; cx hi
    LDA VAR_MS_Y
    CLC
    ADC #9
    STA VAR_TMP4           ; cy

    ; 1. Check collision against active diving aliens (sprites 2..5)
    LDX #$03
um_div_loop:
    LDA D_ACT,X
    CMP #$01
    BNE um_div_next

    ; dy diff: |cy - (D_Y[X] + 10)| < 11
    LDA D_Y,X
    CLC
    ADC #10
    SEC
    SBC VAR_TMP4
    BCS um_dy_pos
    EOR #$FF
    ADC #$01
um_dy_pos:
    CMP #11
    BCS um_div_next

    ; dx diff (16-bit): |cx - (D_X[X] + 12)| < 12
    LDA D_XLO,X
    CLC
    ADC #12
    STA VAR_TMP0
    LDA D_XHI,X
    ADC #$00
    STA VAR_TMP1

    LDA VAR_TMP0
    SEC
    SBC VAR_TMP2
    STA VAR_TMP5
    LDA VAR_TMP1
    SBC VAR_TMP3
    BEQ um_dx_chk          ; hi == 0
    CMP #$FF
    BNE um_div_next        ; |diff| >= 256
    LDA VAR_TMP5
    EOR #$FF
    CLC
    ADC #$01
    STA VAR_TMP5
um_dx_chk:
    LDA VAR_TMP5
    CMP #12
    BCS um_div_next

    ; HIT DIVING ALIEN! Double points!
    JSR hit_diver
    RTS

um_div_next:
    DEX
    BPL um_div_loop

    ; 2. Check collision against formation grid (rows 3, 5, 7, 9, 11)
    LDY #$04               ; row_idx 4..0
um_frow_loop:
    LDA form_screen_row,Y
    ; Pixel Y center of row = 50 + r*8 + 4
    ASL A
    ASL A
    ASL A
    CLC
    ADC #54
    SEC
    SBC VAR_TMP4
    BCS um_fry_pos
    EOR #$FF
    ADC #$01
um_fry_pos:
    CMP #7
    BCC um_fry_ok
    JMP um_frow_next
um_fry_ok:

    ; Compute formation origin X: 24 + form_x*8 + form_px*2
    LDA VAR_FX
    STA VAR_TMP0
    LDA #$00
    STA VAR_TMP1
    ASL VAR_TMP0
    ROL VAR_TMP1
    ASL VAR_TMP0
    ROL VAR_TMP1
    ASL VAR_TMP0
    ROL VAR_TMP1
    LDA VAR_FPX
    ASL A
    CLC
    ADC #24
    ADC VAR_TMP0
    STA VAR_TMP0
    BCC um_fpx_nc
    INC VAR_TMP1
um_fpx_nc:
    ; rel_x = cx - origin_x
    LDA VAR_TMP2
    SEC
    SBC VAR_TMP0
    STA VAR_TMP5
    LDA VAR_TMP3
    SBC VAR_TMP1
    BNE um_frow_next       ; < 0 or >= 256
    LDA VAR_TMP5
    CMP #160               ; 10 cols * 16 px
    BCS um_frow_next

    ; in_cell = rel_x & 15; ignore misses in the empty 4px gap
    AND #$0F
    CMP #12
    BCS um_frow_next

    ; col = rel_x >> 4
    LDA VAR_TMP5
    LSR A
    LSR A
    LSR A
    LSR A
    STA VAR_TMP6           ; col 0..9

    ; slot = row_idx * 10 + col
    LDA row_mul10,Y
    CLC
    ADC VAR_TMP6
    TAX
    LDA FORM_ALIVE,X
    CMP #$01
    BNE um_frow_next

    ; HIT FORMATION ALIEN!
    STX VAR_TMP7
    LDA #$00
    STA FORM_ALIVE,X
    DEC MB_ALIENS
    ; Erase 2 chars in screen RAM
    LDA VAR_TMP6
    ASL A
    CLC
    ADC VAR_FX
    TAX                    ; screen col
    LDA form_screen_row,Y
    JSR erase_alien_pair

    ; Award single points (by row)
    LDA row_score_lo,Y
    LDX row_score_mid,Y
    JSR add_score

    ; Turn missile sprite into crisp explosion flash!
    LDA #$02
    STA VAR_MS_ACT
    LDA #10
    STA VAR_MS_EXP
    LDA row_color,Y
    STA VIC_SP0COL+1
    LDA #SPR_BASE+12
    STA SPR_PTRS+1
    JSR sfx_explosion
    RTS

um_frow_next:
    DEY
    BMI um_rts
    JMP um_frow_loop
um_rts:
    RTS

um_exp:
    DEC VAR_MS_EXP
    BEQ um_exp_end
    LDA VAR_MS_EXP
    CMP #5
    BCS um_ef0
    LDA #SPR_BASE+13
    BNE um_ef_s
um_ef0:
    LDA #SPR_BASE+12
um_ef_s:
    STA SPR_PTRS+1
    RTS
um_exp_end:
    LDA #$00
    STA VAR_MS_ACT
    LDA VIC_SPENA
    AND #$FD
    STA VIC_SPENA
    RTS

hit_diver:
    ; X = diver index (0..3)
    STX VAR_TMP7
    LDA D_SLOT,X
    TAY
    LDA #$00
    STA FORM_ALIVE,Y
    DEC MB_ALIENS

    ; Double points for diving alien!
    LDA D_TYPE,X
    TAY
    LDA dive_score_lo,Y
    LDX dive_score_mid,Y
    JSR add_score

    ; Turn diver into explosion
    LDX VAR_TMP7
    LDA #$02
    STA D_ACT,X
    LDA #14
    STA D_EXP,X
    TXA
    CLC
    ADC #$02
    TAX
    LDA #SPR_BASE+12
    STA SPR_PTRS,X

    ; Hide player missile immediately
    LDA #$00
    STA VAR_MS_ACT
    LDA VIC_SPENA
    AND #$FD
    STA VIC_SPENA
    JSR sfx_big_explosion
    RTS

; =============================================================================
; BCD Score & Extra Life & Hi-Score
; A = BCD lo (ones/tens), X = BCD mid (hundreds/thousands)
; =============================================================================
add_score:
    SED
    CLC
    ADC MB_SCORE0
    STA MB_SCORE0
    TXA
    ADC MB_SCORE1
    STA MB_SCORE1
    LDA MB_SCORE2
    ADC #$00
    STA MB_SCORE2
    CLD

    ; Check hi-score (compare hi -> mid -> lo)
    LDA MB_SCORE2
    CMP MB_HI2
    BCC as_no_hi
    BNE as_set_hi
    LDA MB_SCORE1
    CMP MB_HI1
    BCC as_no_hi
    BNE as_set_hi
    LDA MB_SCORE0
    CMP MB_HI0
    BCC as_no_hi
    BEQ as_no_hi
as_set_hi:
    LDA MB_SCORE0
    STA MB_HI0
    LDA MB_SCORE1
    STA MB_HI1
    LDA MB_SCORE2
    STA MB_HI2
    LDA #$01
    STA MB_NEW_HI
as_no_hi:
    ; Check extra life milestone (BCD thousands in MB_SCORE1 upper nibble + MB_SCORE2)
    LDA MB_SCORE1
    LSR A
    LSR A
    LSR A
    LSR A
    STA VAR_TMP0
    LDA MB_SCORE2
    ASL A
    ASL A
    ASL A
    ASL A
    ORA VAR_TMP0
    CMP MB_BONUS_TH
    BCC as_draw
    LDA MB_LIVES
    CMP #$05
    BCS as_bump
    INC MB_LIVES
as_bump:
    SED
    LDA MB_BONUS_TH
    CLC
    ADC #$05               ; next bonus every +5000 pts
    STA MB_BONUS_TH
    CLD
as_draw:
    JSR ml_draw_hud
    RTS

; =============================================================================
; Formation Movement & Drawing (5 rows x 10 cols, 4 sub-char shifts = 2px smooth)
; =============================================================================
update_formation:
    ; Wing flap animation every 18 frames
    INC VAR_FATMR
    LDA VAR_FATMR
    CMP #18
    BCC uf_no_anim
    LDA #$00
    STA VAR_FATMR
    LDA VAR_FANIM
    EOR #$01
    STA VAR_FANIM
    JSR draw_formation_full
uf_no_anim:

    ; Horizontal march step timer
    INC VAR_FTMR
    LDA VAR_FTMR
    CMP VAR_FSPD
    BCS uf_step
    RTS
uf_step:
    LDA #$00
    STA VAR_FTMR

    ; Subtle Galaxian background beat (Voice 3)
    JSR sfx_march

    ; Update occupied min/max columns so formation sweeps further as edges clear!
    JSR calc_form_bounds

    LDA VAR_FDIR
    BNE uf_left

    ; --- Marching RIGHT ---
    INC VAR_FPX
    LDA VAR_FPX
    CMP #$04
    BCC uf_redraw_same
    ; Wrap sub-char -> advance char column +1
    LDA #$00
    STA VAR_FPX
    ; Check right edge: (FX + MAXC*2 + 2) <= 38
    LDA VAR_FMAXC
    ASL A
    CLC
    ADC VAR_FX
    ADC #$02
    CMP #39
    BCC uf_do_r
    ; Bounce LEFT
    LDA #$03
    STA VAR_FPX
    LDA #$01
    STA VAR_FDIR
    JMP uf_redraw_same
uf_do_r:
    ; Erase old trailing edges? Full 5-row redraw handles clean overwrite!
    INC VAR_FX
    JSR clear_form_rows
    JSR draw_formation_full
    RTS

uf_left:
    ; --- Marching LEFT ---
    DEC VAR_FPX
    BPL uf_redraw_same
    LDA #$03
    STA VAR_FPX
    ; Check left edge: (FX + MINC*2) >= 2
    LDA VAR_FMINC
    ASL A
    CLC
    ADC VAR_FX
    CMP #$02
    BCS uf_do_l
    ; Bounce RIGHT
    LDA #$00
    STA VAR_FPX
    STA VAR_FDIR
    JMP uf_redraw_same
uf_do_l:
    DEC VAR_FX
    JSR clear_form_rows
    JSR draw_formation_full
    RTS

uf_redraw_same:
    JSR draw_formation_full
    RTS

calc_form_bounds:
    LDA #$09
    STA VAR_FMINC
    LDA #$00
    STA VAR_FMAXC
    LDX #49
cfb_loop:
    LDA FORM_ALIVE,X
    BEQ cfb_next
    ; col = X mod 10 (table lookup!)
    LDA slot_to_col,X
    CMP VAR_FMINC
    BCS cfb_chk_max
    STA VAR_FMINC
cfb_chk_max:
    CMP VAR_FMAXC
    BCC cfb_next
    STA VAR_FMAXC
cfb_next:
    DEX
    BPL cfb_loop
    RTS

clear_form_rows:
    LDY #$04
cfr_row:
    LDA form_screen_row,Y
    TAX
    LDA row_scr_lo,X
    STA PTR_LO
    LDA row_scr_hi,X
    STA PTR_HI
    LDA #$20
    LDX #39
cfr_col:
    STA (PTR_LO),Y         ; wait - fix! use X in Y register!
    RTS

; Replaced cleanly below:
"""


# Wait! I caught that little typo (`STA (PTR_LO),Y` while looping X) immediately while writing!
# Let's write the clean, bug-free complete ML source now.
def build_ml_source(alien_bases: bytes) -> str:
    # Smooth signed delta-X sine wave (32 steps) for diving aliens
    sine_vals = [int(round(math.sin(2.0 * math.pi * i / 32.0) * 3.0)) for i in range(32)]
    sine_str = ", ".join(str(v & 0xFF) for v in sine_vals)

    alien_bytes = ", ".join(f"${b:02X}" for b in alien_bases)
    scr_lo = ", ".join(f"${(0x6C00 + r * 40) & 0xFF:02X}" for r in range(25))
    scr_hi = ", ".join(f"${((0x6C00 + r * 40) >> 8) & 0xFF:02X}" for r in range(25))
    col_hi = ", ".join(f"${((0xD800 + r * 40) >> 8) & 0xFF:02X}" for r in range(25))
    slot_col = ", ".join(str(i % 10) for i in range(50))
    slot_row = ", ".join(str(i // 10) for i in range(50))

    # PAL C64 SID note frequencies (f_clk = 985248 Hz -> reg = Hz * 16777216 / 985248)
    # Index 0 = REST
    pal_notes_hz = [
        0.0,       # 0: REST
        130.81,    # 1: C3
        146.83,    # 2: D3
        164.81,    # 3: E3
        174.61,    # 4: F3
        196.00,    # 5: G3
        220.00,    # 6: A3
        246.94,    # 7: B3
        261.63,    # 8: C4
        293.66,    # 9: D4
        329.63,    # 10: E4
        349.23,    # 11: F4
        392.00,    # 12: G4
        440.00,    # 13: A4
        493.88,    # 14: B4
        523.25,    # 15: C5
        587.33,    # 16: D5
        659.25,    # 17: E5
        783.99,    # 18: G5
        1046.50,   # 19: C6
        233.08,    # 20: Bb3
        466.16,    # 21: Bb4
        311.13,    # 22: Eb4
    ]
    note_regs = [int(round(hz * 16777216.0 / 985248.0)) for hz in pal_notes_hz]
    note_lo_str = ", ".join(f"${r & 0xFF:02X}" for r in note_regs)
    note_hi_str = ", ".join(f"${(r >> 8) & 0xFF:02X}" for r in note_regs)

    # Loop-de-loop spiral table (24 signed dx, dy pairs for Pattern 1!)
    loop_dx_vals = [2, 3, 3, 2, 1, 0, -1, -2, -3, -3, -2, -1, 0, 1, 2, 3, 3, 2, 1, 0, -1, -2, -1, 0]
    loop_dy_vals = [-2, -2, -1, 0, 1, 2, 2, 2, 1, 0, -1, -2, -2, -1, 0, 1, 2, 2, 2, 2, 2, 2, 2, 2]
    loop_dx_str = ", ".join(str(v & 0xFF) for v in loop_dx_vals)
    loop_dy_str = ", ".join(str(v & 0xFF) for v in loop_dy_vals)

    # Title screen music (16 steps: melody + bass, loops forever!)
    title_mel = [15, 12, 10, 12, 15, 17, 15, 0, 16, 14, 12, 14, 16, 18, 17, 15]
    title_bas = [1, 1, 5, 5, 6, 6, 5, 5, 2, 2, 5, 5, 4, 4, 5, 1]
    title_mel_str = ", ".join(str(n) for n in title_mel)
    title_bas_str = ", ".join(str(n) for n in title_bas)

    # Gameplay dynamic bassline (8 notes on Voice 3!)
    game_bas_str = "1, 2, 3, 5, 6, 5, 4, 3"

    # Jingles: pairs of (note_idx, frames), $FF terminator
    j_start = "8,6, 10,6, 12,6, 15,10, 0,3, 12,5, 15,12, 255"
    j_clear = "12,6, 15,6, 17,6, 18,8, 17,5, 18,6, 19,16, 255"
    j_over  = "15,10, 14,10, 21,10, 13,12, 0,4, 12,10, 11,10, 10,18, 255"
    bon_chm = "19, 18, 17, 15"  # popped in reverse order (15->17->18->19)

    return f"""
; --- Zero-page scratch pointers (guaranteed safe for BASIC V2) ---
PTR_LO      = $FB
PTR_HI      = $FC
PTR2_LO     = $FD
PTR2_HI     = $FE

; --- Hardware Registers ---
VIC_SP0X    = $D000
VIC_SP0Y    = $D001
VIC_MSBX    = $D010
VIC_CTRL1   = $D011
VIC_RASTER  = $D012
VIC_SPENA   = $D015
VIC_CTRL2   = $D016
VIC_MEMPTR  = $D018
VIC_SPMC    = $D01C
VIC_BORDER  = $D020
VIC_BG      = $D021
VIC_SPMC0   = $D025
VIC_SPMC1   = $D026
VIC_SP0COL  = $D027

SID_V1FL    = $D400
SID_V1FH    = $D401
SID_V1CR    = $D404
SID_V1AD    = $D405
SID_V1SR    = $D406
SID_V2FL    = $D407
SID_V2FH    = $D408
SID_V2CR    = $D40B
SID_V2AD    = $D40C
SID_V2SR    = $D40D
SID_V3FL    = $D40E
SID_V3FH    = $D40F
SID_V3CR    = $D412
SID_V3AD    = $D413
SID_V3SR    = $D414
SID_VOL     = $D418

CIA1_PA     = $DC00
CIA1_PB     = $DC01
CIA1_DDRA   = $DC02
CIA1_DDRB   = $DC03
CIA1_ICR    = $DC0D
CIA2_PA     = $DD00

SCREEN      = $6C00
COLOR_RAM   = $D800
SPR_PTRS    = $6FF8
CHAR_RAM    = $6000
SPR_BASE    = 160          ; ($6800 - $4000) / 64

; --- Shared BASIC <-> ML Mailbox ($9E00 - $9E1F) ---
MB_STATUS   = $9E00        ; 0=playing, 1=wave clear, 2=game over, 3=run/stop
MB_WAVE     = $9E01        ; 1..99
MB_LIVES    = $9E02        ; 0..5
MB_ALIENS   = $9E03        ; 0..36
MB_SCORE0   = $9E04        ; BCD lo (ones/tens)
MB_SCORE1   = $9E05        ; BCD mid (hundreds/thousands)
MB_SCORE2   = $9E06        ; BCD hi
MB_HI0      = $9E07        ; BCD hi-score lo
MB_HI1      = $9E08        ; BCD hi-score mid
MB_HI2      = $9E09        ; BCD hi-score hi
MB_BONUS_TH = $9E0A        ; BCD threshold in thousands (starts $03 = 3000)
MB_NEW_HI   = $9E0B        ; 1 if new hi-score beaten
MB_WBON_LO  = $9E0C        ; Last wave bonus BCD lo (e.g. $00)
MB_WBON_MID = $9E0D        ; Last wave bonus BCD mid (e.g. $02 = 200, $04 = 400...)
MB_MUS_MODE = $9E0E        ; 1=play title music in ml_wait_fire, 0=silent (Game Over)

; --- ML Variables ($9F00 - $9FFF) ---
VAR_FRAME   = $9F00
VAR_INPUT   = $9F01        ; bit0=left, bit1=right, bit2=fire, bit3=runstop
VAR_RNG     = $9F02
VAR_PL_XLO  = $9F03
VAR_PL_XHI  = $9F04
VAR_PL_Y    = $9F05
VAR_PL_STA  = $9F06        ; 0=alive, 1=invuln, 2=exploding, 3=respawn wait
VAR_PL_TMR  = $9F07
VAR_MS_ACT  = $9F08        ; 0=ready, 1=flying, 2=exploding
VAR_MS_XLO  = $9F09
VAR_MS_XHI  = $9F0A
VAR_MS_Y    = $9F0B
VAR_MS_EXP  = $9F0C

VAR_FX      = $9F10        ; Formation left char column (for slot col=0)
VAR_FPX     = $9F11        ; Formation sub-char shift index (0..3 -> 0,2,4,6 px)
VAR_FDIR    = $9F12        ; 0=right, 1=left
VAR_FTMR    = $9F13
VAR_FSPD    = $9F14
VAR_FANIM   = $9F15        ; 0 or 1
VAR_FATMR   = $9F16
VAR_FMINC   = $9F17
VAR_FMAXC   = $9F18
VAR_DIVE_CD = $9F19
VAR_DIVE_MX = $9F1A
VAR_BOMB_CD = $9F1B
VAR_SND1_T  = $9F1C
VAR_SND1_F  = $9F1D
VAR_SND2_T  = $9F1E
VAR_SND2_F  = $9F1F
VAR_SND3_T  = $9F20
VAR_SND3_PH = $9F21
VAR_TMP0    = $9F22
VAR_TMP1    = $9F23
VAR_TMP2    = $9F24
VAR_TMP3    = $9F25
VAR_TMP4    = $9F26
VAR_TMP5    = $9F27
VAR_TMP6    = $9F28
VAR_TMP7    = $9F29
VAR_SH_IDX  = $9F2A
VAR_SH_F    = $9F2B
VAR_SAVE_Y  = $9F2C
VAR_SAVE_X  = $9F2D
VAR_OLD_FX  = $9F2E
VAR_SND3_F  = $9F2F
VAR_MUS_TMR = $9F9A        ; Music step countdown
VAR_MUS_IDX = $9F9B        ; Music step index
D_PAT       = $9F9C        ; Dive pattern per diver slot (4 bytes: $9F9C-$9F9F)
VAR_BON_CD  = $9F0D        ; Bonus Mystery Ship spawn timer (ticked every 2 frames)
VAR_BON_DIR = $9F0E        ; Bonus ship direction 0=right, 1=left
VAR_BON_CHM = $9F0F        ; Bonus chime timer (Voice 1 arpeggio)

; Formation alive grid (50 bytes: $9F30-$9F61)
FORM_ALIVE  = $9F30

; Diver slots (4 divers, sprites 2..5)
D_ACT       = $9F64
D_SLOT      = $9F68
D_TYPE      = $9F6C
D_COL       = $9F70
D_XLO       = $9F74
D_XHI       = $9F78
D_Y         = $9F7C
D_PH        = $9F80
D_DIR       = $9F84
D_EXP       = $9F88
D_SPD       = $9F8C

; Alien bombs (2 bombs, sprites 6..7)
B_ACT       = $9F90
B_XLO       = $9F92
B_XHI       = $9F94
B_Y         = $9F96
B_SPD       = $9F98

; Starfield (16 stars)
ST_COL      = $9FA0
ST_ROW      = $9FB0
ST_SUB      = $9FC0
ST_SPD      = $9FD0
ST_TMR      = $9FE0
ST_CLR      = $9FF0

; =============================================================================
; Fixed Entry Point Jump Table ($8000)
; =============================================================================
    .org $8000
    JMP ml_init            ; SYS 32768 ($8000)
    JMP ml_new_wave        ; SYS 32771 ($8003)
    JMP ml_play            ; SYS 32774 ($8006)
    JMP ml_wait_fire       ; SYS 32777 ($8009)
    JMP ml_draw_hud        ; SYS 32780 ($800C)
    JMP ml_wave_bonus      ; SYS 32783 ($800F)

; =============================================================================
; ml_init: Copy Char ROM 0..63, pre-shift alien chars 64..127, init VIC & SID
; =============================================================================
ml_init:
    SEI
    LDA $01
    PHA
    AND #$FB               ; Expose Char ROM at $D000
    STA $01
    LDX #$00
init_cp1:
    LDA $D000,X
    STA CHAR_RAM,X
    LDA $D100,X
    STA CHAR_RAM+$100,X
    INX
    BNE init_cp1
    PLA
    STA $01
    CLI

    ; Pre-shift 8 alien base frames x 4 shifts (0, 2, 4, 6 px) -> $3A00-$3BFF
    LDA #<alien_base_data
    STA PTR_LO
    LDA #>alien_base_data
    STA PTR_HI
    LDA #$00
    STA PTR2_LO
    LDA #$62               ; $6200 (char 64 in Bank 1)
    STA PTR2_HI

    LDA #$00
    STA VAR_SH_F
sh_frame_loop:
    LDA #$00
    STA VAR_SH_IDX
sh_shift_loop:
    LDY #$00
sh_row_loop:
    LDA (PTR_LO),Y
    STA VAR_TMP0
    TYA
    CLC
    ADC #$08
    TAY
    LDA (PTR_LO),Y
    STA VAR_TMP1
    TYA
    SEC
    SBC #$08
    TAY

    LDX VAR_SH_IDX
    BEQ sh_no_shift
sh_bit_loop:
    LSR VAR_TMP0
    ROR VAR_TMP1
    LSR VAR_TMP0
    ROR VAR_TMP1
    DEX
    BNE sh_bit_loop
sh_no_shift:
    LDA VAR_TMP0
    STA (PTR2_LO),Y
    TYA
    CLC
    ADC #$08
    TAY
    LDA VAR_TMP1
    STA (PTR2_LO),Y
    TYA
    SEC
    SBC #$08
    TAY

    INY
    CPY #$08
    BNE sh_row_loop

    LDA PTR2_LO
    CLC
    ADC #$10
    STA PTR2_LO
    BCC sh_p2nc
    INC PTR2_HI
sh_p2nc:
    INC VAR_SH_IDX
    LDA VAR_SH_IDX
    CMP #$04
    BNE sh_shift_loop

    LDA PTR_LO
    CLC
    ADC #$10
    STA PTR_LO
    BCC sh_p1nc
    INC PTR_HI
sh_p1nc:
    INC VAR_SH_F
    LDA VAR_SH_F
    CMP #$08
    BNE sh_frame_loop

    ; VIC-II setup: switch to Bank 1 ($4000-$7FFF), Screen $6C00, Charset $6000
    LDA $DD02
    ORA #$03               ; Ensure CIA2 Port A bits 0-1 are outputs
    STA $DD02
    LDA CIA2_PA
    AND #$FC
    ORA #$02               ; %10 = VIC-II Bank 1 ($4000-$7FFF)
    STA CIA2_PA
    LDA #$6C               ; Tell KERNAL PRINT to write to $6C00
    STA $0288
    LDA #$00
    STA VIC_BORDER
    STA VIC_BG
    STA VIC_SPENA
    LDA #$1B
    STA VIC_CTRL1
    LDA #$08
    STA VIC_CTRL2
    LDA #$B8               ; Screen $6C00 (+0x2C00), Charset $6000 (+0x2000)
    STA VIC_MEMPTR

    ; Sprite multicolor setup (ONLY sprite 0 = player ship)
    LDA #$01
    STA VIC_SPMC
    LDA #$03               ; Cyan wings
    STA VIC_SPMC0
    LDA #$0A               ; Lt.Red cockpit/fins
    STA VIC_SPMC1
    LDA #$01               ; White body
    STA VIC_SP0COL
    LDA #$07               ; Yellow missile
    STA VIC_SP0COL+1
    LDA #$01               ; White bombs
    STA VIC_SP0COL+6
    STA VIC_SP0COL+7

    JSR sid_clear
    LDA #$0F
    STA SID_VOL
    LDA #$00
    STA $D402              ; Pulse width lo (Voice 1)
    LDA #$08
    STA $D403              ; Pulse width hi = $0800 (50% square!)

    LDA #$A7
    STA VAR_RNG

    ; Default Hi-Score = 001000, title music ON
    LDA #$00
    STA MB_HI0
    LDA #$10
    STA MB_HI1
    LDA #$00
    STA MB_HI2
    STA MB_NEW_HI
    LDA #$01
    STA MB_MUS_MODE

    JSR init_stars
    RTS

; =============================================================================
; init_stars: seed 16 colorful parallax stars
; =============================================================================
init_stars:
    LDX #$0F
ist_loop:
    LDA star_init_col,X
    STA ST_COL,X
    LDA star_init_row,X
    STA ST_ROW,X
    TXA
    AND #$03
    STA ST_SUB,X
    LDA star_init_spd,X
    STA ST_SPD,X
    STA ST_TMR,X
    LDA star_init_clr,X
    STA ST_CLR,X
    DEX
    BPL ist_loop
    RTS

; =============================================================================
; ml_new_wave: build 36-alien formation, reset sprites, draw HUD & playfield
; =============================================================================
ml_new_wave:
    LDX #49
    LDA #$00
nw_clr:
    STA FORM_ALIVE,X
    DEX
    BPL nw_clr

    LDA #$01
    STA FORM_ALIVE+4
    STA FORM_ALIVE+5
    LDX #2
nw_r1:
    STA FORM_ALIVE+10,X
    INX
    CPX #8
    BNE nw_r1
    LDX #1
nw_r2:
    STA FORM_ALIVE+20,X
    INX
    CPX #9
    BNE nw_r2
    LDX #0
nw_r3:
    STA FORM_ALIVE+30,X
    STA FORM_ALIVE+40,X
    INX
    CPX #10
    BNE nw_r3

    LDA #36
    STA MB_ALIENS

    LDA #10
    STA VAR_FX
    LDA #$00
    STA VAR_FPX
    STA VAR_FDIR
    STA VAR_FANIM
    STA VAR_FTMR
    STA VAR_FATMR
    STA VAR_FMINC
    LDA #$09
    STA VAR_FMAXC

    ; Wave-scaled formation speed (frames per 2px step)
    LDA MB_WAVE
    CMP #$02
    BCC nw_s4
    CMP #$04
    BCC nw_s3
    CMP #$07
    BCC nw_s2
    LDA #$01
    BNE nw_s_st
nw_s4:
    LDA #$04
    BNE nw_s_st
nw_s3:
    LDA #$03
    BNE nw_s_st
nw_s2:
    LDA #$02
nw_s_st:
    STA VAR_FSPD

    ; Wave-scaled max simultaneous divers
    LDA MB_WAVE
    CMP #$02
    BCC nw_dm2
    CMP #$04
    BCC nw_dm3
    LDA #$04
    BNE nw_dm_st
nw_dm2:
    LDA #$02
    BNE nw_dm_st
nw_dm3:
    LDA #$03
nw_dm_st:
    STA VAR_DIVE_MX

    LDA #50
    STA VAR_DIVE_CD
    LDA #42
    STA VAR_BOMB_CD
    LDA #160               ; ~6.4s until first Bonus Mystery Ship!
    STA VAR_BON_CD
    LDA #$00
    STA VAR_BON_CHM
    STA VAR_MUS_IDX
    LDA #$08
    STA VAR_MUS_TMR

    ; CRITICAL FIX: restore SID master volume ($D418) and Pulse Width every wave!
    JSR sid_clear
    LDA #$0F
    STA SID_VOL
    LDA #$00
    STA $D402
    LDA #$08
    STA $D403

    LDX #$03
    LDA #$00
nw_cd:
    STA D_ACT,X
    DEX
    BPL nw_cd
    LDX #$01
nw_cb:
    STA B_ACT,X
    DEX
    BPL nw_cb

    LDA #168
    STA VAR_PL_XLO
    LDA #$00
    STA VAR_PL_XHI
    LDA #216
    STA VAR_PL_Y
    LDA #$00
    STA VAR_PL_STA
    STA VAR_PL_TMR
    STA VAR_MS_ACT
    STA VAR_SND1_T
    STA VAR_SND2_T
    STA VAR_SND3_T
    STA MB_STATUS

    LDA #$01
    STA VIC_SPMC
    LDA #$01
    STA VIC_SP0COL
    LDA #SPR_BASE
    STA SPR_PTRS+0
    LDA #SPR_BASE+1
    STA SPR_PTRS+1
    LDA #SPR_BASE+10
    STA SPR_PTRS+6
    STA SPR_PTRS+7
    LDA #$01
    STA VIC_SPENA
    JSR sync_player_sprite

    JSR clear_playfield
    JSR draw_divider
    JSR ml_draw_hud
    JSR draw_stars_all
    JSR draw_formation_full
    RTS

; =============================================================================
; ml_play: main 50fps PAL game loop
; =============================================================================
ml_play:
    SEI
    LDA #$7F
    STA CIA1_ICR
    LDA CIA1_ICR
    LDA #$00
    STA MB_STATUS

    ; Ensure SID volume & pulse width are active + play Wave Start Fanfare!
    LDA #$0F
    STA SID_VOL
    LDA #$00
    STA $D402
    LDA #$08
    STA $D403
    LDA #<jingle_start
    STA PTR_LO
    LDA #>jingle_start
    STA PTR_HI
    JSR play_jingle_sync

play_loop:
    JSR wait_vbl
    INC VAR_FRAME
    JSR rng_next

    JSR read_input
    LDA VAR_INPUT
    AND #$08               ; RUN/STOP
    BEQ no_stop
    LDA #$03
    STA MB_STATUS
    JMP play_exit
no_stop:

    JSR update_stars
    JSR update_formation
    JSR update_player
    JSR update_missile
    JSR update_bonus_spawner
    JSR update_diver_spawner
    JSR update_divers
    JSR update_bombs
    JSR update_game_music
    JSR update_sound

    LDA MB_ALIENS
    BNE check_status
    LDA #$01
    STA MB_STATUS
    ; Wave Cleared victory jingle!
    LDA #<jingle_clear
    STA PTR_LO
    LDA #>jingle_clear
    STA PTR_HI
    JSR play_jingle_sync
    JMP play_exit

check_status:
    LDA MB_STATUS
    BEQ play_loop
    CMP #$02               ; Game Over sting!
    BNE play_exit
    LDA #<jingle_over
    STA PTR_LO
    LDA #>jingle_over
    STA PTR_HI
    JSR play_jingle_sync
    LDA #$00
    STA MB_MUS_MODE        ; keep Game Over screen calm after sting

play_exit:
    LDA #$00
    STA VIC_SPENA
    JSR sid_clear
    LDA #$FF
    STA CIA1_DDRA
    LDA #$00
    STA CIA1_DDRB
    LDA #$81
    STA CIA1_ICR
    CLI
    RTS

; =============================================================================
; ml_wave_bonus: awards +200 * wave (capped at +1000 BCD) on wave clear
; =============================================================================
ml_wave_bonus:
    LDA MB_WAVE
    CMP #$05
    BCC mwb_ok
    LDA #$05
mwb_ok:
    ASL A                  ; 2, 4, 6, 8, 10 (in hundreds -> $02..$10 BCD!)
    CMP #10
    BNE mwb_bcd
    LDA #$10               ; 1000 BCD!
mwb_bcd:
    STA MB_WBON_MID
    LDA #$00
    STA MB_WBON_LO
    LDX MB_WBON_MID
    JSR add_score
    RTS

; =============================================================================
; ml_wait_fire: smooth starfield + optional Title Music until Fire pressed
; =============================================================================
ml_wait_fire:
    SEI
    LDA #$7F
    STA CIA1_ICR
    LDA CIA1_ICR
    ; Prepare SID for Title Music (only if MB_MUS_MODE == 1)
    LDA MB_MUS_MODE
    BEQ wf_rel
    JSR sid_clear
    LDA #$0F
    STA SID_VOL
    LDA #$00
    STA $D402
    LDA #$06
    STA $D403
    LDA #$00
    STA VAR_MUS_IDX
    LDA #$01
    STA VAR_MUS_TMR
wf_rel:
    JSR wait_vbl
    JSR update_stars_title
    JSR update_title_music
    JSR read_input
    LDA VAR_INPUT
    AND #$04
    BNE wf_rel
wf_wait:
    JSR wait_vbl
    JSR update_stars_title
    JSR update_title_music
    JSR read_input
    LDA VAR_INPUT
    AND #$04
    BEQ wf_wait
    JSR sid_clear
    LDA #$0F
    STA SID_VOL
    LDA #$FF
    STA CIA1_DDRA
    LDA #$00
    STA CIA1_DDRB
    LDA #$81
    STA CIA1_ICR
    CLI
    RTS

wait_vbl:
wv1:
    LDA VIC_RASTER
    CMP #250
    BEQ wv1
wv2:
    LDA VIC_RASTER
    CMP #250
    BNE wv2
    RTS

; =============================================================================
; read_input: Joystick Port 2 + Keyboard Z / X / SPACE + RUN/STOP
; =============================================================================
read_input:
    LDA #$00
    STA VAR_INPUT

    ; Read Joystick Port 2 cleanly
    LDA #$00
    STA CIA1_DDRA
    LDA CIA1_PA
    TAX
    LDA #$FF
    STA CIA1_DDRA
    LDA #$00
    STA CIA1_DDRB

    TXA
    AND #$04               ; Joy2 Left
    BNE ri_j_nr
    LDA VAR_INPUT
    ORA #$01
    STA VAR_INPUT
ri_j_nr:
    TXA
    AND #$08               ; Joy2 Right
    BNE ri_j_nf
    LDA VAR_INPUT
    ORA #$02
    STA VAR_INPUT
ri_j_nf:
    TXA
    AND #$10               ; Joy2 Fire
    BNE ri_kb
    LDA VAR_INPUT
    ORA #$04
    STA VAR_INPUT

ri_kb:
    ; Z = row 1 ($FD), col 4 ($10)
    LDA #$FD
    STA CIA1_PA
    LDA CIA1_PB
    AND #$10
    BNE ri_no_z
    LDA VAR_INPUT
    ORA #$01
    STA VAR_INPUT
ri_no_z:
    ; X = row 2 ($FB), col 7 ($80)
    LDA #$FB
    STA CIA1_PA
    LDA CIA1_PB
    AND #$80
    BNE ri_no_x
    LDA VAR_INPUT
    ORA #$02
    STA VAR_INPUT
ri_no_x:
    ; SPACE = row 7 ($7F), col 4 ($10), RUN/STOP = col 7 ($80)
    LDA #$7F
    STA CIA1_PA
    LDA CIA1_PB
    TAY
    AND #$10
    BNE ri_no_sp
    LDA VAR_INPUT
    ORA #$04
    STA VAR_INPUT
ri_no_sp:
    TYA
    AND #$80
    BNE ri_no_rs
    LDA VAR_INPUT
    ORA #$08
    STA VAR_INPUT
ri_no_rs:
    LDA #$FF
    STA CIA1_PA
    RTS

rng_next:
    LDA VAR_RNG
    ASL A
    BCC rn_ok
    EOR #$1D
rn_ok:
    STA VAR_RNG
    RTS

; =============================================================================
; Player Ship Update
; =============================================================================
update_player:
    LDA VAR_PL_STA
    CMP #$02
    BNE up_not_exp
    JMP up_exploding
up_not_exp:
    CMP #$03
    BNE up_not_wait
    JMP up_wait
up_not_wait:

    CMP #$01
    BNE up_move
    DEC VAR_PL_TMR
    BNE up_blink
    LDA #$00
    STA VAR_PL_STA
    LDA VIC_SPENA
    ORA #$01
    STA VIC_SPENA
    JMP up_move
up_blink:
    LDA VAR_PL_TMR
    AND #$04
    BEQ up_hide
    LDA VIC_SPENA
    ORA #$01
    STA VIC_SPENA
    JMP up_move
up_hide:
    LDA VIC_SPENA
    AND #$FE
    STA VIC_SPENA

up_move:
    ; Move Left (3 px/frame)
    LDA VAR_INPUT
    AND #$01
    BEQ up_chk_r
    LDA VAR_PL_XLO
    SEC
    SBC #$03
    STA VAR_PL_XLO
    BCS up_clamp_l
    DEC VAR_PL_XHI
up_clamp_l:
    LDA VAR_PL_XHI
    BNE up_chk_r
    LDA VAR_PL_XLO
    CMP #30
    BCS up_chk_r
    LDA #30
    STA VAR_PL_XLO

up_chk_r:
    ; Move Right (3 px/frame)
    LDA VAR_INPUT
    AND #$02
    BEQ up_chk_fire
    LDA VAR_PL_XLO
    CLC
    ADC #$03
    STA VAR_PL_XLO
    BCC up_clamp_r
    INC VAR_PL_XHI
up_clamp_r:
    LDA VAR_PL_XHI
    BEQ up_chk_fire
    LDA VAR_PL_XLO
    CMP #54                ; 256+54 = 310
    BCC up_chk_fire
    LDA #54
    STA VAR_PL_XLO

up_chk_fire:
    JSR sync_player_sprite

    LDA VAR_INPUT
    AND #$04
    BEQ up_done
    LDA VAR_MS_ACT
    BNE up_done
    LDA #$01
    STA VAR_MS_ACT
    LDA VAR_PL_XLO
    STA VAR_MS_XLO
    LDA VAR_PL_XHI
    STA VAR_MS_XHI
    LDA VAR_PL_Y
    SEC
    SBC #$08
    STA VAR_MS_Y
    LDA #SPR_BASE+1
    STA SPR_PTRS+1
    LDA #$07
    STA VIC_SP0COL+1
    LDA VIC_SPENA
    ORA #$02
    STA VIC_SPENA
    JSR sync_missile_sprite
    JSR sfx_laser
up_done:
    RTS

up_exploding:
    DEC VAR_PL_TMR
    BEQ up_exp_done
    LDA VAR_PL_TMR
    CMP #24
    BCS up_ef0
    CMP #12
    BCS up_ef1
    LDA #SPR_BASE+14
    BNE up_ef_st
up_ef0:
    LDA #SPR_BASE+12
    BNE up_ef_st
up_ef1:
    LDA #SPR_BASE+13
up_ef_st:
    STA SPR_PTRS+0
    RTS
up_exp_done:
    LDA VIC_SPENA
    AND #$FE
    STA VIC_SPENA
    LDA #$03
    STA VAR_PL_STA
    LDA #55
    STA VAR_PL_TMR
    RTS

up_wait:
    DEC VAR_PL_TMR
    BNE up_wait_rts
    LDA MB_LIVES
    BNE up_respawn
    LDA #$02
    STA MB_STATUS
    RTS
up_respawn:
    LDA #168
    STA VAR_PL_XLO
    LDA #$00
    STA VAR_PL_XHI
    LDA #SPR_BASE
    STA SPR_PTRS+0
    LDA #$01
    STA VIC_SPMC
    LDA #$01
    STA VIC_SP0COL
    LDA #$01
    STA VAR_PL_STA
    LDA #90
    STA VAR_PL_TMR
    LDA VIC_SPENA
    ORA #$01
    STA VIC_SPENA
    JSR sync_player_sprite
up_wait_rts:
    RTS

kill_player:
    LDA VAR_PL_STA
    BNE kp_rts
    DEC MB_LIVES
    JSR ml_draw_hud
    LDA #$00
    STA B_ACT
    STA B_ACT+1
    LDA VIC_SPENA
    AND #$3F
    STA VIC_SPENA
    LDA #$02
    STA VAR_PL_STA
    LDA #36
    STA VAR_PL_TMR
    LDA #$00
    STA VIC_SPMC
    LDA #$0A
    STA VIC_SP0COL
    LDA #SPR_BASE+12
    STA SPR_PTRS+0
    JSR sfx_big_explosion
kp_rts:
    RTS

sync_player_sprite:
    LDX #$00
    LDA VAR_PL_XLO
    LDY VAR_PL_XHI
    JSR set_sprite_x
    LDA VAR_PL_Y
    STA VIC_SP0Y
    RTS

sync_missile_sprite:
    LDX #$01
    LDA VAR_MS_XLO
    LDY VAR_MS_XHI
    JSR set_sprite_x
    LDA VAR_MS_Y
    STA VIC_SP0Y+2
    RTS

set_sprite_x:
    STA VAR_TMP0
    TXA
    ASL A
    TAX
    LDA VAR_TMP0
    STA VIC_SP0X,X
    TXA
    LSR A
    TAX
    CPY #$00
    BEQ ssx_clr
    LDA VIC_MSBX
    ORA bit_mask,X
    STA VIC_MSBX
    RTS
ssx_clr:
    LDA VIC_MSBX
    AND inv_mask,X
    STA VIC_MSBX
    RTS

; =============================================================================
; Missile Update & Collisions
; =============================================================================
update_missile:
    LDA VAR_MS_ACT
    BNE um_active
    RTS
um_active:
    CMP #$02
    BNE um_fly
    JMP um_exp
um_fly:

    LDA VAR_MS_Y
    SEC
    SBC #$06
    STA VAR_MS_Y
    CMP #56
    BCS um_chk_col
    LDA #$00
    STA VAR_MS_ACT
    LDA VIC_SPENA
    AND #$FD
    STA VIC_SPENA
    RTS

um_chk_col:
    JSR sync_missile_sprite
    LDA VAR_MS_XLO
    CLC
    ADC #12
    STA VAR_TMP2           ; cx lo
    LDA VAR_MS_XHI
    ADC #$00
    STA VAR_TMP3           ; cx hi
    LDA VAR_MS_Y
    CLC
    ADC #9
    STA VAR_TMP4           ; cy

    ; 1. Check diving aliens & bonus UFO (sprites 2..5, D_ACT == 1 or 3)
    LDX #$03
um_div_loop:
    LDA D_ACT,X
    CMP #$01
    BEQ um_div_chk
    CMP #$03
    BNE um_div_next
um_div_chk:

    LDA D_Y,X
    CLC
    ADC #10
    SEC
    SBC VAR_TMP4
    BCS um_dy_pos
    EOR #$FF
    ADC #$01
um_dy_pos:
    CMP #11
    BCS um_div_next

    LDA D_XLO,X
    CLC
    ADC #12
    STA VAR_TMP0
    LDA D_XHI,X
    ADC #$00
    STA VAR_TMP1

    LDA VAR_TMP0
    SEC
    SBC VAR_TMP2
    STA VAR_TMP5
    LDA VAR_TMP1
    SBC VAR_TMP3
    BEQ um_dx_chk
    CMP #$FF
    BNE um_div_next
    LDA VAR_TMP5
    EOR #$FF
    CLC
    ADC #$01
    STA VAR_TMP5
um_dx_chk:
    LDA VAR_TMP5
    CMP #12
    BCS um_div_next

    JSR hit_diver
    RTS

um_div_next:
    DEX
    BPL um_div_loop

    ; 2. Check formation grid (rows 3, 5, 7, 9, 11)
    LDY #$04
um_frow_loop:
    LDA form_screen_row,Y
    ASL A
    ASL A
    ASL A
    CLC
    ADC #54
    SEC
    SBC VAR_TMP4
    BCS um_fry_pos
    EOR #$FF
    ADC #$01
um_fry_pos:
    CMP #7
    BCC um_fry_ok
    JMP um_frow_next
um_fry_ok:

    ; origin_x = 24 + form_x*8 + form_px*2
    LDA VAR_FX
    STA VAR_TMP0
    LDA #$00
    STA VAR_TMP1
    ASL VAR_TMP0
    ROL VAR_TMP1
    ASL VAR_TMP0
    ROL VAR_TMP1
    ASL VAR_TMP0
    ROL VAR_TMP1
    LDA VAR_FPX
    ASL A
    CLC
    ADC #24
    ADC VAR_TMP0
    STA VAR_TMP0
    BCC um_fpx_nc
    INC VAR_TMP1
um_fpx_nc:
    LDA VAR_TMP2
    SEC
    SBC VAR_TMP0
    STA VAR_TMP5
    LDA VAR_TMP3
    SBC VAR_TMP1
    BNE um_frow_next
    LDA VAR_TMP5
    CMP #160
    BCS um_frow_next
    AND #$0F
    CMP #12
    BCS um_frow_next

    LDA VAR_TMP5
    LSR A
    LSR A
    LSR A
    LSR A
    STA VAR_TMP6           ; col 0..9

    LDA row_mul10,Y
    CLC
    ADC VAR_TMP6
    TAX
    LDA FORM_ALIVE,X
    CMP #$01
    BNE um_frow_next

    ; HIT!
    LDA #$00
    STA FORM_ALIVE,X
    DEC MB_ALIENS

    ; Erase pair on screen
    STY VAR_SAVE_Y
    LDA VAR_TMP6
    ASL A
    CLC
    ADC VAR_FX
    TAX
    LDA form_screen_row,Y
    JSR erase_alien_pair
    LDY VAR_SAVE_Y

    ; Add single points
    LDA row_score_lo,Y
    LDX row_score_mid,Y
    JSR add_score

    LDY VAR_SAVE_Y
    LDA #$02
    STA VAR_MS_ACT
    LDA #10
    STA VAR_MS_EXP
    LDA row_color,Y
    STA VIC_SP0COL+1
    LDA #SPR_BASE+12
    STA SPR_PTRS+1
    JSR sfx_explosion
    RTS

um_frow_next:
    DEY
    BMI um_rts
    JMP um_frow_loop
um_rts:
    RTS

um_exp:
    DEC VAR_MS_EXP
    BEQ um_exp_end
    LDA VAR_MS_EXP
    CMP #5
    BCS um_ef0
    LDA #SPR_BASE+13
    BNE um_ef_s
um_ef0:
    LDA #SPR_BASE+12
um_ef_s:
    STA SPR_PTRS+1
    RTS
um_exp_end:
    LDA #$00
    STA VAR_MS_ACT
    LDA VIC_SPENA
    AND #$FD
    STA VIC_SPENA
    RTS

hit_diver:
    STX VAR_TMP7
    ; Special case: Bonus Mystery Ship (D_ACT == 3) -> +500 BCD, NO alien count change!
    LDA D_ACT,X
    CMP #$03
    BNE hd_normal
    LDA #$00
    LDX #$05               ; +500 BCD!
    JSR add_score
    LDX VAR_TMP7
    LDA #$02
    STA D_ACT,X
    LDA #18
    STA D_EXP,X
    TXA
    CLC
    ADC #$02
    TAX
    LDA #SPR_BASE+12
    STA SPR_PTRS,X
    LDA #$00
    STA VAR_MS_ACT
    LDA VIC_SPENA
    AND #$FD
    STA VIC_SPENA
    JSR sfx_bonus
    RTS

hd_normal:
    LDA D_SLOT,X
    TAY
    LDA #$00
    STA FORM_ALIVE,Y
    DEC MB_ALIENS

    LDA D_TYPE,X
    TAY
    LDA dive_score_lo,Y
    LDX dive_score_mid,Y
    JSR add_score

    LDX VAR_TMP7
    LDA #$02
    STA D_ACT,X
    LDA #14
    STA D_EXP,X
    TXA
    CLC
    ADC #$02
    TAX
    LDA #SPR_BASE+12
    STA SPR_PTRS,X

    LDA #$00
    STA VAR_MS_ACT
    LDA VIC_SPENA
    AND #$FD
    STA VIC_SPENA
    JSR sfx_big_explosion
    RTS

; =============================================================================
; BCD Score + Hi-Score + Extra Life
; =============================================================================
add_score:
    SED
    CLC
    ADC MB_SCORE0
    STA MB_SCORE0
    TXA
    ADC MB_SCORE1
    STA MB_SCORE1
    LDA MB_SCORE2
    ADC #$00
    STA MB_SCORE2
    CLD

    LDA MB_SCORE2
    CMP MB_HI2
    BCC as_no_hi
    BNE as_set_hi
    LDA MB_SCORE1
    CMP MB_HI1
    BCC as_no_hi
    BNE as_set_hi
    LDA MB_SCORE0
    CMP MB_HI0
    BCC as_no_hi
    BEQ as_no_hi
as_set_hi:
    LDA MB_SCORE0
    STA MB_HI0
    LDA MB_SCORE1
    STA MB_HI1
    LDA MB_SCORE2
    STA MB_HI2
    LDA #$01
    STA MB_NEW_HI
as_no_hi:
    LDA MB_SCORE1
    LSR A
    LSR A
    LSR A
    LSR A
    STA VAR_TMP0
    LDA MB_SCORE2
    ASL A
    ASL A
    ASL A
    ASL A
    ORA VAR_TMP0
    CMP MB_BONUS_TH
    BCC as_draw
    LDA MB_LIVES
    CMP #$05
    BCS as_bump
    INC MB_LIVES
as_bump:
    SED
    LDA MB_BONUS_TH
    CLC
    ADC #$05
    STA MB_BONUS_TH
    CLD
as_draw:
    JSR ml_draw_hud
    RTS

; =============================================================================
; Formation Movement & Drawing
; =============================================================================
update_formation:
    INC VAR_FATMR
    LDA VAR_FATMR
    CMP #18
    BCC uf_no_anim
    LDA #$00
    STA VAR_FATMR
    LDA VAR_FANIM
    EOR #$01
    STA VAR_FANIM
    JSR draw_formation_full
uf_no_anim:

    INC VAR_FTMR
    LDA VAR_FTMR
    CMP VAR_FSPD
    BCS uf_step
    RTS
uf_step:
    LDA #$00
    STA VAR_FTMR
    JSR sfx_march
    JSR calc_form_bounds

    LDA VAR_FDIR
    BNE uf_left

    ; March RIGHT
    INC VAR_FPX
    LDA VAR_FPX
    CMP #$04
    BCC uf_redraw
    LDA #$00
    STA VAR_FPX
    LDA VAR_FMAXC
    ASL A
    CLC
    ADC VAR_FX
    ADC #$02
    CMP #39
    BCC uf_do_r
    LDA #$03
    STA VAR_FPX
    LDA #$01
    STA VAR_FDIR
    JMP uf_redraw
uf_do_r:
    LDA VAR_FX
    STA VAR_OLD_FX
    INC VAR_FX
    JSR clear_form_rows
    JSR draw_formation_full
    RTS

uf_left:
    DEC VAR_FPX
    BPL uf_redraw
    LDA #$03
    STA VAR_FPX
    LDA VAR_FMINC
    ASL A
    CLC
    ADC VAR_FX
    CMP #$02
    BCS uf_do_l
    LDA #$00
    STA VAR_FPX
    STA VAR_FDIR
    JMP uf_redraw
uf_do_l:
    LDA VAR_FX
    STA VAR_OLD_FX
    DEC VAR_FX
    JSR clear_form_rows
    JSR draw_formation_full
    RTS

uf_redraw:
    JSR draw_formation_full
    RTS

calc_form_bounds:
    LDA #$09
    STA VAR_FMINC
    LDA #$00
    STA VAR_FMAXC
    LDX #49
cfb_loop:
    LDA FORM_ALIVE,X
    BEQ cfb_next
    LDA slot_to_col,X
    CMP VAR_FMINC
    BCS cfb_chk_max
    STA VAR_FMINC
cfb_chk_max:
    CMP VAR_FMAXC
    BCC cfb_next
    STA VAR_FMAXC
cfb_next:
    DEX
    BPL cfb_loop
    RTS

clear_form_rows:
    LDY #$04
cfr_row:
    LDA form_screen_row,Y
    TAX
    LDA row_scr_lo,X
    STA PTR_LO
    LDA row_scr_hi,X
    STA PTR_HI
    STY VAR_SAVE_Y
    LDA #$20
    LDY #39
cfr_col:
    STA (PTR_LO),Y
    DEY
    BPL cfr_col
    LDY VAR_SAVE_Y
    DEY
    BPL cfr_row
    RTS

draw_formation_full:
    LDY #$00               ; row_idx 0..4
dff_row:
    LDA form_screen_row,Y
    TAX
    LDA row_scr_lo,X
    STA PTR_LO
    LDA row_scr_hi,X
    STA PTR_HI
    LDA row_scr_lo,X
    STA PTR2_LO
    LDA row_col_hi,X
    STA PTR2_HI

    ; Base char = 64 + type*16 + anim*8 + shift*2
    LDA row_type,Y
    ASL A
    ASL A
    ASL A
    ASL A
    CLC
    ADC #64
    STA VAR_TMP0
    LDA VAR_FANIM
    ASL A
    ASL A
    ASL A
    CLC
    ADC VAR_TMP0
    STA VAR_TMP0
    LDA VAR_FPX
    ASL A
    CLC
    ADC VAR_TMP0
    STA VAR_TMP0           ; left char code

    LDA row_color,Y
    STA VAR_TMP1           ; VIC color

    LDA row_mul10,Y
    STA VAR_TMP2           ; slot base index
    LDA VAR_FX
    STA VAR_TMP3           ; current screen col

    STY VAR_SAVE_Y
    LDX #$00               ; col 0..9
dff_col:
    STX VAR_SAVE_X
    LDA VAR_TMP2
    CLC
    ADC VAR_SAVE_X
    TAX
    LDA FORM_ALIVE,X
    CMP #$01
    BNE dff_empty

    LDY VAR_TMP3
    LDA VAR_TMP0
    STA (PTR_LO),Y
    LDA VAR_TMP1
    STA (PTR2_LO),Y
    INY
    LDA VAR_TMP0
    CLC
    ADC #$01
    STA (PTR_LO),Y
    LDA VAR_TMP1
    STA (PTR2_LO),Y
    JMP dff_next

dff_empty:
    LDY VAR_TMP3
    LDA #$20
    STA (PTR_LO),Y
    INY
    STA (PTR_LO),Y

dff_next:
    INC VAR_TMP3
    INC VAR_TMP3
    LDX VAR_SAVE_X
    INX
    CPX #10
    BNE dff_col

    LDY VAR_SAVE_Y
    INY
    CPY #$05
    BEQ dff_done
    JMP dff_row
dff_done:
    RTS

; A = screen row, X = left screen col
erase_alien_pair:
    STX VAR_TMP0
    TAX
    LDA row_scr_lo,X
    STA PTR_LO
    LDA row_scr_hi,X
    STA PTR_HI
    LDY VAR_TMP0
    LDA #$20
    STA (PTR_LO),Y
    INY
    STA (PTR_LO),Y
    RTS

; =============================================================================
; Diving Alien Spawner & Flight Engine (sprites 2..5)
; =============================================================================
update_diver_spawner:
    LDA VAR_PL_STA
    CMP #$02
    BCS uds_rts
    DEC VAR_DIVE_CD
    BEQ uds_try
    RTS
uds_try:
    ; Reset cooldown (faster on higher waves)
    LDA MB_WAVE
    ASL A
    ASL A
    STA VAR_TMP0
    LDA #68
    SEC
    SBC VAR_TMP0
    CMP #22
    BCS uds_cd_ok
    LDA #22
uds_cd_ok:
    STA VAR_DIVE_CD

    ; Count active divers & find free slot
    LDA #$00
    STA VAR_TMP0           ; active count
    LDA #$FF
    STA VAR_TMP1           ; free index
    LDX #$03
uds_cnt:
    LDA D_ACT,X
    BEQ uds_free
    INC VAR_TMP0
    BNE uds_nx
uds_free:
    STX VAR_TMP1
uds_nx:
    DEX
    BPL uds_cnt

    LDA VAR_TMP1
    BMI uds_rts            ; no free sprite slot
    LDA VAR_TMP0
    CMP VAR_DIVE_MX
    BCS uds_rts            ; already at max divers

    ; Pick a random alive-in-formation alien (up to 16 attempts)
    LDY #16
uds_pick:
    JSR rng_next
    AND #$3F               ; 0..63
    CMP #50
    BCS uds_pick_next
    TAX
    LDA FORM_ALIVE,X
    CMP #$01
    BEQ uds_found
uds_pick_next:
    DEY
    BNE uds_pick
uds_rts:
    RTS

uds_found:
    ; X = formation slot (0..49), VAR_TMP1 = diver slot (0..3)
    STX VAR_TMP2
    LDA #$02
    STA FORM_ALIVE,X       ; mark as diving

    ; Erase from formation screen RAM
    LDA slot_to_col,X
    STA VAR_TMP3           ; col 0..9
    LDA slot_to_row,X
    STA VAR_TMP4           ; row_idx 0..4
    TAX
    LDA form_screen_row,X
    STA VAR_TMP5           ; screen row
    LDA VAR_TMP3
    ASL A
    CLC
    ADC VAR_FX
    TAX
    LDA VAR_TMP5
    JSR erase_alien_pair

    ; Populate diver struct
    LDX VAR_TMP1
    LDA #$01
    STA D_ACT,X
    LDA VAR_TMP2
    STA D_SLOT,X
    LDY VAR_TMP4
    LDA row_type,Y
    STA D_TYPE,X
    LDA row_color,Y
    STA D_COL,X
    LDA #$00
    STA D_PH,X

    ; Initial sprite X = 17 + (FX + col*2)*8 + FPX*2
    LDA VAR_TMP3
    ASL A
    CLC
    ADC VAR_FX
    STA VAR_TMP6
    LDA #$00
    STA VAR_TMP7
    ASL VAR_TMP6
    ROL VAR_TMP7
    ASL VAR_TMP6
    ROL VAR_TMP7
    ASL VAR_TMP6
    ROL VAR_TMP7
    LDA VAR_FPX
    ASL A
    CLC
    ADC #17
    ADC VAR_TMP6
    STA D_XLO,X
    LDA VAR_TMP7
    ADC #$00
    STA D_XHI,X

    ; Initial sprite Y = 45 + screen_row*8
    LDA VAR_TMP5
    ASL A
    ASL A
    ASL A
    CLC
    ADC #45
    STA D_Y,X

    ; Direction: peel left if right of center, right if left
    LDA D_XHI,X
    BNE uds_dl
    LDA D_XLO,X
    CMP #168
    BCS uds_dl
    LDA #$00
    BNE uds_ds
uds_dl:
    LDA #$01
uds_ds:
    STA D_DIR,X

    ; Vertical speed: 2 (w1-2), 3 (w3+)
    LDA MB_WAVE
    CMP #$03
    BCC uds_sp2
    LDA #$03
    BNE uds_sp_s
uds_sp2:
    LDA #$02
uds_sp_s:
    STA D_SPD,X

    ; Choose diving attack pattern (0=Sine Arc, 1=Loop-de-Loop, 2=Zig-Zag, 3=Kamikaze)
    ; Flagships favor Loop (1) or Kamikaze (3); others mix all 4 patterns!
    LDA D_TYPE,X
    BNE uds_pat_mix
    JSR rng_next
    AND #$01
    ASL A
    ORA #$01               ; 1 or 3!
    BNE uds_pat_st
uds_pat_mix:
    JSR rng_next
    AND #$03               ; 0, 1, 2, or 3
uds_pat_st:
    STA D_PAT,X

    ; Set sprite color & enable
    TXA
    CLC
    ADC #$02
    TAY
    LDA D_COL,X
    STA VIC_SP0COL,Y
    LDA VIC_SPENA
    ORA bit_mask,Y
    STA VIC_SPENA
    JSR sfx_dive
    RTS

; =============================================================================
; Bonus Mystery Ship Spawner (uses any free diver slot with D_ACT = 3!)
; =============================================================================
update_bonus_spawner:
    LDA VAR_PL_STA
    CMP #$02
    BCS ubs_rts
    LDA VAR_FRAME
    AND #$01
    BNE ubs_rts            ; tick every 2 frames for longer interval
    DEC VAR_BON_CD
    BNE ubs_rts
    LDA #210               ; ~8.4s between bonus UFOs
    STA VAR_BON_CD

    ; Only one bonus UFO at a time
    LDX #$03
ubs_chk:
    LDA D_ACT,X
    CMP #$03
    BEQ ubs_rts
    DEX
    BPL ubs_chk

    ; Find a free slot
    LDX #$03
ubs_free:
    LDA D_ACT,X
    BEQ ubs_spawn
    DEX
    BPL ubs_free
ubs_rts:
    RTS

ubs_spawn:
    LDA #$03
    STA D_ACT,X
    LDA #152               ; clear open combat lane below formation!
    STA D_Y,X
    LDA #$00
    STA D_PH,X
    JSR rng_next
    AND #$01
    STA VAR_BON_DIR
    BNE ubs_from_r
    ; Start left -> fly right
    LDA #26
    STA D_XLO,X
    LDA #$00
    STA D_XHI,X
    LDA #$00
    STA D_DIR,X
    JMP ubs_en
ubs_from_r:
    ; Start right -> fly left (256+52 = 308)
    LDA #52
    STA D_XLO,X
    LDA #$01
    STA D_XHI,X
    LDA #$01
    STA D_DIR,X
ubs_en:
    TXA
    CLC
    ADC #$02
    TAY
    LDA #SPR_BASE+15
    STA SPR_PTRS,Y
    LDA #$07
    STA VIC_SP0COL,Y
    LDA VIC_SPENA
    ORA bit_mask,Y
    STA VIC_SPENA
    RTS

update_divers:
    LDX #$03
ud_loop:
    LDA D_ACT,X
    BNE ud_not_free
    JMP ud_next
ud_not_free:
    CMP #$02
    BNE ud_not_exp
    JMP ud_exp
ud_not_exp:
    CMP #$03
    BNE ud_is_diver
    JMP ud_bonus

ud_is_diver:
    ; Increment dive phase
    INC D_PH,X
    LDA D_PAT,X
    CMP #$01
    BEQ ud_pat_loop
    CMP #$02
    BEQ ud_pat_zig
    CMP #$03
    BNE ud_pat_sine
    JMP ud_pat_kami

ud_pat_sine:
    ; --- Pattern 0: Classic Galaxian Sine Arc ---
    LDA D_PH,X
    CMP #16
    BCC ud_sin_peel
    JMP ud_plunge
ud_sin_peel:

    ; Peel-out loop: arc slightly up & outward
    DEC D_Y,X
    JMP ud_peel_move

ud_pat_loop:
    ; --- Pattern 1: Loop-de-Loop Spiral ---
    LDA D_PH,X
    CMP #24
    BCC ud_lp_go
    JMP ud_plunge
ud_lp_go:
    TAY
    LDA loop_dy,Y
    CLC
    ADC D_Y,X
    STA D_Y,X
    LDA loop_dx,Y
    LDY D_DIR,X
    BEQ ud_lp_dx_ok
    EOR #$FF
    CLC
    ADC #$01
ud_lp_dx_ok:
    BPL ud_lp_pos
    EOR #$FF
    CLC
    ADC #$01
    STA VAR_TMP0
    LDA D_XLO,X
    SEC
    SBC VAR_TMP0
    STA D_XLO,X
    BCS ud_lp_sync
    DEC D_XHI,X
ud_lp_sync:
    JMP ud_clamp_x
ud_lp_pos:
    CLC
    ADC D_XLO,X
    STA D_XLO,X
    BCC ud_lp_sync
    INC D_XHI,X
    JMP ud_clamp_x

ud_pat_zig:
    ; --- Pattern 2: Aggressive Zig-Zag ---
    LDA D_PH,X
    CMP #8
    BCS ud_zig_go
    DEC D_Y,X
    JMP ud_peel_move
ud_zig_go:
    LDA D_Y,X
    CLC
    ADC D_SPD,X
    STA D_Y,X
    CMP #248
    BCC ud_zig_nr
    JMP ud_redock
ud_zig_nr:
    LDA D_PH,X
    AND #$10
    BEQ ud_zig_r
    LDA D_XLO,X
    SEC
    SBC #$03
    STA D_XLO,X
    BCS ud_zg_s1
    DEC D_XHI,X
ud_zg_s1:
    JMP ud_clamp_x
ud_zig_r:
    LDA D_XLO,X
    CLC
    ADC #$03
    STA D_XLO,X
    BCC ud_zg_s2
    INC D_XHI,X
ud_zg_s2:
    JMP ud_clamp_x

ud_pat_kami:
    ; --- Pattern 3: Kamikaze Swoop (fast direct aim at player!) ---
    LDA D_PH,X
    CMP #10
    BCS ud_kami_go
    DEC D_Y,X
    JMP ud_peel_move
ud_kami_go:
    LDA D_Y,X
    CLC
    ADC D_SPD,X
    ADC #$01               ; faster kamikaze dive!
    STA D_Y,X
    CMP #248
    BCC ud_kami_nr
    JMP ud_redock
ud_kami_nr:
    LDA D_Y,X
    CMP #168
    BCS ud_kami_done       ; lock trajectory past Y=168 so player can dodge!
    LDA D_XHI,X
    CMP VAR_PL_XHI
    BCC ud_km_r
    BNE ud_km_l
    LDA D_XLO,X
    CMP VAR_PL_XLO
    BCC ud_km_r
    BEQ ud_kami_done
ud_km_l:
    LDA D_XLO,X
    SEC
    SBC #$02
    STA D_XLO,X
    BCS ud_kami_done
    DEC D_XHI,X
    JMP ud_kami_done
ud_km_r:
    LDA D_XLO,X
    CLC
    ADC #$02
    STA D_XLO,X
    BCC ud_kami_done
    INC D_XHI,X
ud_kami_done:
    JMP ud_clamp_x

ud_plunge_tramp:
    JMP ud_plunge

ud_peel_move:
    LDA D_DIR,X
    BNE ud_peel_l
    LDA D_XLO,X
    CLC
    ADC #$02
    STA D_XLO,X
    BCC ud_peel_s1
    INC D_XHI,X
ud_peel_s1:
    JMP ud_sync
ud_peel_l:
    LDA D_XLO,X
    SEC
    SBC #$02
    STA D_XLO,X
    BCS ud_peel_s2
    DEC D_XHI,X
ud_peel_s2:
    JMP ud_sync

ud_bonus:
    ; Bonus Mystery Ship: cruises horizontally across Y=152 flashing rainbow colors!
    LDA D_DIR,X
    BNE ub_go_l
    LDA D_XLO,X
    CLC
    ADC #$02
    STA D_XLO,X
    BCC ub_chk_re
    INC D_XHI,X
ub_chk_re:
    LDA D_XHI,X
    BEQ ub_b_sync
    LDA D_XLO,X
    CMP #60                ; past right edge -> despawn
    BCC ub_b_sync
    JMP ub_b_off
ub_go_l:
    LDA D_XLO,X
    SEC
    SBC #$02
    STA D_XLO,X
    BCS ub_chk_le
    DEC D_XHI,X
ub_chk_le:
    LDA D_XHI,X
    BMI ub_b_off
    BNE ub_b_sync
    LDA D_XLO,X
    CMP #22
    BCS ub_b_sync
ub_b_off:
    LDA #$00
    STA D_ACT,X
    TXA
    CLC
    ADC #$02
    TAY
    LDA VIC_SPENA
    AND inv_mask,Y
    STA VIC_SPENA
    JMP ud_next
ub_b_sync:
    STX VAR_SAVE_X
    TXA
    CLC
    ADC #$02
    TAY
    LDA #SPR_BASE+15
    STA SPR_PTRS,Y
    ; Flash vibrant Yellow / White / Cyan / LtRed
    LDA VAR_FRAME
    LSR A
    LSR A
    AND #$03
    TAX
    LDA bonus_colors,X
    STA VIC_SP0COL,Y
    LDX VAR_SAVE_X
    LDA D_XLO,X
    STA VAR_TMP2
    LDA D_XHI,X
    STA VAR_TMP3
    LDA D_Y,X
    STA VAR_TMP4
    TYA
    TAX
    ASL A
    TAY
    LDA VAR_TMP4
    STA VIC_SP0Y,Y
    LDA VAR_TMP2
    LDY VAR_TMP3
    JSR set_sprite_x
    LDX VAR_SAVE_X
    JMP ud_next

ud_next_tramp:
    JMP ud_next

ud_exp:
    DEC D_EXP,X
    BEQ ud_exp_done
    TXA
    CLC
    ADC #$02
    TAY
    LDA D_EXP,X
    CMP #9
    BCS ud_ef0
    CMP #4
    BCS ud_ef1
    LDA #SPR_BASE+14
    BNE ud_ef_st
ud_ef0:
    LDA #SPR_BASE+12
    BNE ud_ef_st
ud_ef1:
    LDA #SPR_BASE+13
ud_ef_st:
    STA SPR_PTRS,Y
    JMP ud_next
ud_exp_done:
    LDA #$00
    STA D_ACT,X
    TXA
    CLC
    ADC #$02
    TAY
    LDA VIC_SPENA
    AND inv_mask,Y
    STA VIC_SPENA
    JMP ud_next

ud_plunge:
    ; Downward plunge with sine curve + gentle homing toward player!
    LDA D_Y,X
    CLC
    ADC D_SPD,X
    STA D_Y,X

    ; Wrap back into formation if past bottom of screen
    CMP #248
    BCC ud_no_redock
    JMP ud_redock
ud_no_redock:

    ; Sine offset delta-X
    LDA D_PH,X
    AND #$1F
    TAY
    LDA sine_dx,Y
    BPL ud_sin_pos
    ; negative signed dx
    EOR #$FF
    CLC
    ADC #$01
    STA VAR_TMP0
    LDA D_XLO,X
    SEC
    SBC VAR_TMP0
    STA D_XLO,X
    BCS ud_homing
    DEC D_XHI,X
    JMP ud_homing
ud_sin_pos:
    CLC
    ADC D_XLO,X
    STA D_XLO,X
    BCC ud_homing
    INC D_XHI,X

ud_homing:
    ; Every other frame, nudge 1px toward player X
    LDA VAR_FRAME
    AND #$01
    BNE ud_clamp_x
    LDA D_XHI,X
    CMP VAR_PL_XHI
    BCC ud_h_right
    BNE ud_h_left
    LDA D_XLO,X
    CMP VAR_PL_XLO
    BCC ud_h_right
    BEQ ud_clamp_x
ud_h_left:
    LDA D_XLO,X
    SEC
    SBC #$01
    STA D_XLO,X
    BCS ud_clamp_x
    DEC D_XHI,X
    JMP ud_clamp_x
ud_h_right:
    LDA D_XLO,X
    CLC
    ADC #$01
    STA D_XLO,X
    BCC ud_clamp_x
    INC D_XHI,X

ud_clamp_x:
    ; Keep X safely inside visible screen (26..312)
    LDA D_XHI,X
    BMI ud_fix_l
    BNE ud_chk_r
    LDA D_XLO,X
    CMP #26
    BCS ud_sync
ud_fix_l:
    LDA #26
    STA D_XLO,X
    LDA #$00
    STA D_XHI,X
    JMP ud_sync
ud_chk_r:
    LDA D_XLO,X
    CMP #56
    BCC ud_sync
    LDA #56
    STA D_XLO,X

ud_sync:
    ; Update sprite pointer (animated wing frame!) & coordinates
    STX VAR_SAVE_X
    LDA D_TYPE,X
    ASL A
    CLC
    ADC #SPR_BASE+2
    STA VAR_TMP0
    LDA VAR_FRAME
    AND #$08
    BEQ ud_f0
    INC VAR_TMP0
ud_f0:
    TXA
    CLC
    ADC #$02
    TAY
    LDA VAR_TMP0
    STA SPR_PTRS,Y

    ; Set sprite X/Y
    LDA D_XLO,X
    STA VAR_TMP2
    LDA D_XHI,X
    STA VAR_TMP3
    LDA D_Y,X
    STA VAR_TMP4
    TYA
    TAX
    ASL A
    TAY
    LDA VAR_TMP4
    STA VIC_SP0Y,Y
    LDA VAR_TMP2
    LDY VAR_TMP3
    JSR set_sprite_x
    LDX VAR_SAVE_X

    ; Check collision with Player Ship!
    LDA VAR_PL_STA
    BNE ud_next
    LDA D_Y,X
    SEC
    SBC VAR_PL_Y
    BCS ud_py_pos
    EOR #$FF
    ADC #$01
ud_py_pos:
    CMP #12
    BCS ud_next
    LDA D_XLO,X
    SEC
    SBC VAR_PL_XLO
    STA VAR_TMP5
    LDA D_XHI,X
    SBC VAR_PL_XHI
    BEQ ud_px_ok
    CMP #$FF
    BNE ud_next
    LDA VAR_TMP5
    EOR #$FF
    CLC
    ADC #$01
    STA VAR_TMP5
ud_px_ok:
    LDA VAR_TMP5
    CMP #12
    BCS ud_next
    ; Collision! Both player and diver explode!
    STX VAR_SAVE_X
    JSR kill_player
    LDX VAR_SAVE_X
    LDA D_SLOT,X
    TAY
    LDA #$00
    STA FORM_ALIVE,Y
    DEC MB_ALIENS
    LDA #$02
    STA D_ACT,X
    LDA #14
    STA D_EXP,X
    JMP ud_next

ud_redock:
    ; Return surviving diver cleanly to formation!
    LDA D_SLOT,X
    TAY
    LDA #$01
    STA FORM_ALIVE,Y
    LDA #$00
    STA D_ACT,X
    TXA
    CLC
    ADC #$02
    TAY
    LDA VIC_SPENA
    AND inv_mask,Y
    STA VIC_SPENA

ud_next:
    DEX
    BMI ud_done
    JMP ud_loop
ud_done:
    RTS

; =============================================================================
; Alien Bombs (sprites 6..7)
; =============================================================================
update_bombs:
    ; Try spawning a bomb from an active diver
    DEC VAR_BOMB_CD
    BNE ub_move
    LDA #44
    STA VAR_BOMB_CD
    LDA VAR_PL_STA
    CMP #$02
    BCS ub_move

    ; Find free bomb slot
    LDY #$01
ub_ff:
    LDA B_ACT,Y
    BEQ ub_have_b
    DEY
    BPL ub_ff
    JMP ub_move
ub_have_b:
    ; Pick an active diver that is in the upper/mid combat zone
    LDX #$03
ub_fd:
    LDA D_ACT,X
    CMP #$01
    BNE ub_fd_n
    LDA D_Y,X
    CMP #80
    BCC ub_fd_n
    CMP #175
    BCS ub_fd_n
    ; Spawn bomb!
    LDA #$01
    STA B_ACT,Y
    LDA D_XLO,X
    STA B_XLO,Y
    LDA D_XHI,X
    STA B_XHI,Y
    LDA D_Y,X
    CLC
    ADC #8
    STA B_Y,Y
    LDA MB_WAVE
    CMP #$04
    BCC ub_sp3
    LDA #$04
    BNE ub_sp_s
ub_sp3:
    LDA #$03
ub_sp_s:
    STA B_SPD,Y
    TYA
    CLC
    ADC #$06
    TAX
    LDA VIC_SPENA
    ORA bit_mask,X
    STA VIC_SPENA
    JMP ub_move
ub_fd_n:
    DEX
    BPL ub_fd

ub_move:
    LDX #$01
ub_ml:
    LDA B_ACT,X
    BNE ub_ml_act
    JMP ub_mn
ub_ml_act:
    LDA B_Y,X
    CLC
    ADC B_SPD,X
    STA B_Y,X
    CMP #240
    BCC ub_sync
    ; Off bottom
    LDA #$00
    STA B_ACT,X
    TXA
    CLC
    ADC #$06
    TAY
    LDA VIC_SPENA
    AND inv_mask,Y
    STA VIC_SPENA
    JMP ub_mn

ub_sync:
    STX VAR_SAVE_X
    TXA
    CLC
    ADC #$06
    TAY
    LDA #SPR_BASE+10
    STA VAR_TMP0
    LDA VAR_FRAME
    AND #$04
    BEQ ub_bf0
    INC VAR_TMP0
ub_bf0:
    LDA VAR_TMP0
    STA SPR_PTRS,Y
    LDA B_XLO,X
    STA VAR_TMP2
    LDA B_XHI,X
    STA VAR_TMP3
    LDA B_Y,X
    STA VAR_TMP4
    TYA
    TAX
    ASL A
    TAY
    LDA VAR_TMP4
    STA VIC_SP0Y,Y
    LDA VAR_TMP2
    LDY VAR_TMP3
    JSR set_sprite_x
    LDX VAR_SAVE_X

    ; Check bomb vs Player Ship collision
    LDA VAR_PL_STA
    BNE ub_mn
    LDA B_Y,X
    SEC
    SBC VAR_PL_Y
    BCS ub_dy
    EOR #$FF
    ADC #$01
ub_dy:
    CMP #10
    BCS ub_mn
    LDA B_XLO,X
    SEC
    SBC VAR_PL_XLO
    STA VAR_TMP5
    LDA B_XHI,X
    SBC VAR_PL_XHI
    BEQ ub_dx_ok
    CMP #$FF
    BNE ub_mn
    LDA VAR_TMP5
    EOR #$FF
    CLC
    ADC #$01
    STA VAR_TMP5
ub_dx_ok:
    LDA VAR_TMP5
    CMP #10
    BCS ub_mn
    ; HIT PLAYER!
    STX VAR_SAVE_X
    JSR kill_player
    LDX VAR_SAVE_X
    LDA #$00
    STA B_ACT,X
ub_mn:
    DEX
    BMI ub_done
    JMP ub_ml
ub_done:
    RTS

; =============================================================================
; Parallax Starfield (skips alien rows 3,5,7,9,11 during play)
; =============================================================================
draw_stars_all:
    LDX #$0F
dsa_loop:
    LDA ST_ROW,X
    JSR is_alien_row
    BCS dsa_next
    JSR draw_one_star
dsa_next:
    DEX
    BPL dsa_loop
    RTS

update_stars:
    LDX #$0F
ust_loop:
    DEC ST_TMR,X
    BNE ust_next
    LDA ST_SPD,X
    STA ST_TMR,X

    ; Erase old char if not on alien row
    LDA ST_ROW,X
    JSR is_alien_row
    BCS ust_adv
    JSR erase_one_star
ust_adv:
    INC ST_SUB,X
    LDA ST_SUB,X
    CMP #$04
    BCC ust_draw
    LDA #$00
    STA ST_SUB,X
    INC ST_ROW,X
    LDA ST_ROW,X
    CMP #24
    BCC ust_draw
    LDA #$02
    STA ST_ROW,X
ust_draw:
    LDA ST_ROW,X
    JSR is_alien_row
    BCS ust_next
    JSR draw_one_star
ust_next:
    DEX
    BPL ust_loop
    RTS

update_stars_title:
    ; Only scroll side margins (cols 0..3 and 36..39) on title screen!
    LDX #$0F
ustt_loop:
    LDA ST_COL,X
    CMP #$04
    BCC ustt_ok
    CMP #36
    BCC ustt_next
ustt_ok:
    DEC ST_TMR,X
    BNE ustt_next
    LDA ST_SPD,X
    STA ST_TMR,X
    JSR erase_one_star
    INC ST_SUB,X
    LDA ST_SUB,X
    CMP #$04
    BCC ustt_dr
    LDA #$00
    STA ST_SUB,X
    INC ST_ROW,X
    LDA ST_ROW,X
    CMP #24
    BCC ustt_dr
    LDA #$01
    STA ST_ROW,X
ustt_dr:
    JSR draw_one_star
ustt_next:
    DEX
    BPL ustt_loop
    RTS

; Carry set if A is one of 3,5,7,9,11
is_alien_row:
    CMP #3
    BEQ iar_y
    CMP #5
    BEQ iar_y
    CMP #7
    BEQ iar_y
    CMP #9
    BEQ iar_y
    CMP #11
    BEQ iar_y
    CLC
    RTS
iar_y:
    SEC
    RTS

erase_one_star:
    LDA ST_ROW,X
    TAY
    LDA row_scr_lo,Y
    STA PTR_LO
    LDA row_scr_hi,Y
    STA PTR_HI
    LDA ST_COL,X
    TAY
    LDA #$20
    STA (PTR_LO),Y
    RTS

draw_one_star:
    LDA ST_ROW,X
    TAY
    LDA row_scr_lo,Y
    STA PTR_LO
    LDA row_scr_hi,Y
    STA PTR_HI
    LDA row_scr_lo,Y
    STA PTR2_LO
    LDA row_col_hi,Y
    STA PTR2_HI
    LDA ST_COL,X
    TAY
    LDA ST_SUB,X
    CLC
    ADC #128
    STA (PTR_LO),Y
    LDA ST_CLR,X
    STA (PTR2_LO),Y
    RTS

; =============================================================================
; Screen & HUD Helpers
; =============================================================================
clear_playfield:
    LDY #$02
cp_row:
    LDA row_scr_lo,Y
    STA PTR_LO
    LDA row_scr_hi,Y
    STA PTR_HI
    STY VAR_SAVE_Y
    LDA #$20
    LDY #39
cp_col:
    STA (PTR_LO),Y
    DEY
    BPL cp_col
    LDY VAR_SAVE_Y
    INY
    CPY #25
    BNE cp_row
    RTS

draw_divider:
    LDX #39
dd_loop:
    LDA #135
    STA SCREEN+80,X        ; row 2 subtle line
    LDA #$0B               ; dark grey
    STA COLOR_RAM+80,X
    DEX
    BPL dd_loop
    RTS

; ml_draw_hud: writes SCORE (row 1 col 2), HI (row 1 col 17), WAVE (row 1 col 32), LIVES (row 24 col 2)
ml_draw_hud:
    ; Header row 0 (only static labels)
    LDX #39
mdh_lbl:
    LDA hud_row0,X
    STA SCREEN,X
    LDA hud_col0,X
    STA COLOR_RAM,X
    DEX
    BPL mdh_lbl

    ; 6-digit BCD score at SCREEN+42
    LDA MB_SCORE2
    LDX #42
    JSR put_bcd_pair
    LDA MB_SCORE1
    LDX #44
    JSR put_bcd_pair
    LDA MB_SCORE0
    LDX #46
    JSR put_bcd_pair
    LDX #5
mdh_sc_c:
    LDA #$01               ; White score digits
    STA COLOR_RAM+42,X
    DEX
    BPL mdh_sc_c

    ; 6-digit BCD hi-score at SCREEN+57
    LDA MB_HI2
    LDX #57
    JSR put_bcd_pair
    LDA MB_HI1
    LDX #59
    JSR put_bcd_pair
    LDA MB_HI0
    LDX #61
    JSR put_bcd_pair
    LDX #5
mdh_hi_c:
    LDA #$07               ; Yellow hi-score digits
    STA COLOR_RAM+57,X
    DEX
    BPL mdh_hi_c

    ; Wave number (2 decimal digits at SCREEN+72)
    LDA MB_WAVE
    LDY #$00
mdh_wdiv:
    CMP #10
    BCC mdh_wput
    SEC
    SBC #10
    INY
    BNE mdh_wdiv
mdh_wput:
    PHA
    TYA
    CLC
    ADC #48
    STA SCREEN+72
    PLA
    CLC
    ADC #48
    STA SCREEN+73
    LDA #$03               ; Cyan wave digits
    STA COLOR_RAM+72
    STA COLOR_RAM+73

    ; Bottom row 24: lives ship icons (col 2..6) and wave flags (col 34..37)
    LDX #0
mdh_lv:
    CPX MB_LIVES
    BCS mdh_lv_sp
    LDA #132               ; life ship char
    STA SCREEN+962,X
    LDA #$03               ; cyan ship icon
    STA COLOR_RAM+962,X
    JMP mdh_lv_n
mdh_lv_sp:
    LDA #$20
    STA SCREEN+962,X
mdh_lv_n:
    INX
    CPX #5
    BNE mdh_lv

    ; Wave flags bottom right
    LDA MB_WAVE
    CMP #6
    BCC mdh_wf_ok
    LDA #5
mdh_wf_ok:
    STA VAR_TMP0
    LDX #0
mdh_wf:
    CPX VAR_TMP0
    BCS mdh_wf_sp
    LDA #133               ; wave flag char
    STA SCREEN+993,X
    LDA #$07               ; yellow flag
    STA COLOR_RAM+993,X
    JMP mdh_wf_n
mdh_wf_sp:
    LDA #$20
    STA SCREEN+993,X
mdh_wf_n:
    INX
    CPX #5
    BNE mdh_wf
    RTS

; A=BCD byte, X=offset in row 0..1 of SCREEN
put_bcd_pair:
    PHA
    LSR A
    LSR A
    LSR A
    LSR A
    CLC
    ADC #48
    STA SCREEN,X
    PLA
    AND #$0F
    CLC
    ADC #48
    STA SCREEN+1,X
    RTS

; =============================================================================
; SID Sound Effects Engine
; =============================================================================
sid_clear:
    LDX #24
    LDA #$00
sc_l:
    STA $D400,X
    DEX
    BPL sc_l
    RTS

sfx_laser:
    LDA #$00
    STA SID_V1CR
    LDA #$00
    STA SID_V1FL
    LDA #$68
    STA VAR_SND1_F
    STA SID_V1FH
    LDA #$08
    STA SID_V1AD
    LDA #$00
    STA SID_V1SR
    LDA #$21               ; Sawtooth gate on
    STA SID_V1CR
    LDA #$09
    STA VAR_SND1_T
    RTS

sfx_explosion:
    LDA #$00
    STA SID_V2CR
    LDA #$00
    STA SID_V2FL
    LDA #$26
    STA VAR_SND2_F
    STA SID_V2FH
    LDA #$09
    STA SID_V2AD
    LDA #$00
    STA SID_V2SR
    LDA #$81               ; Noise gate on
    STA SID_V2CR
    LDA #14
    STA VAR_SND2_T
    RTS

sfx_big_explosion:
    LDA #$00
    STA SID_V2CR
    LDA #$00
    STA SID_V2FL
    LDA #$1C
    STA VAR_SND2_F
    STA SID_V2FH
    LDA #$0B
    STA SID_V2AD
    LDA #$00
    STA SID_V2SR
    LDA #$81
    STA SID_V2CR
    LDA #24
    STA VAR_SND2_T
    RTS

sfx_dive:
    LDA #$00
    STA SID_V3CR
    LDA #$00
    STA SID_V3FL
    LDA #$38
    STA VAR_SND3_F
    STA SID_V3FH
    LDA #$08
    STA SID_V3AD
    LDA #$00
    STA SID_V3SR
    LDA #$11               ; Triangle dive whistle
    STA SID_V3CR
    LDA #12
    STA VAR_SND3_T
    RTS

sfx_march:
    LDA VAR_SND3_T
    BNE sm_rts
    LDA VAR_SND3_PH
    EOR #$01
    STA VAR_SND3_PH
    BNE sm_hi
    LDA #$06
    BNE sm_go
sm_hi:
    LDA #$08
sm_go:
    STA VAR_SND3_F
    STA SID_V3FH
    LDA #$00
    STA SID_V3FL
    LDA #$04
    STA SID_V3AD
    LDA #$00
    STA SID_V3SR
    LDA #$11
    STA SID_V3CR
    LDA #$04
    STA VAR_SND3_T
sm_rts:
    RTS

sfx_bonus:
    ; Joyful rising 4-note arpeggio on Voice 1 (non-blocking via VAR_BON_CHM!)
    LDA #16
    STA VAR_BON_CHM
    LDA #$00
    STA VAR_SND1_T
    STA SID_V1CR
    LDA #$00
    STA $D402
    LDA #$08
    STA $D403
    LDA #$06
    STA SID_V1AD
    LDA #$20
    STA SID_V1SR
    RTS

; =============================================================================
; SID Music Engine (Title loop, Dynamic Gameplay Bassline, Sync Jingles)
; =============================================================================
play_jingle_sync:
    ; PTR_LO/PTR_HI points to (note_idx, frames)..., $FF terminator
    LDA #$0F
    STA SID_VOL
    LDA #$00
    STA $D402
    LDA #$08
    STA $D403
    LDA #$08
    STA SID_V1AD
    LDA #$30
    STA SID_V1SR
    LDY #$00
pjs_loop:
    LDA (PTR_LO),Y
    CMP #$FF
    BEQ pjs_done
    TAX                    ; note index
    INY
    LDA (PTR_LO),Y         ; duration in frames
    STA VAR_TMP6
    INY
    STY VAR_SAVE_Y
    CPX #$00
    BEQ pjs_rest
    LDA note_lo,X
    STA SID_V1FL
    LDA note_hi,X
    STA SID_V1FH
    LDA #$41               ; Crisp pulse wave gate ON
    STA SID_V1CR
    JMP pjs_hold
pjs_rest:
    LDA #$40
    STA SID_V1CR
pjs_hold:
    JSR wait_vbl
    DEC VAR_TMP6
    BEQ pjs_next
    LDA VAR_TMP6
    CMP #$02
    BNE pjs_hold
    LDA #$40               ; brief release for punchy note separation
    STA SID_V1CR
    JMP pjs_hold
pjs_next:
    LDY VAR_SAVE_Y
    JMP pjs_loop
pjs_done:
    LDA #$40
    STA SID_V1CR
    RTS

update_title_music:
    LDA MB_MUS_MODE
    BEQ utm_rts
    DEC VAR_MUS_TMR
    BEQ utm_step
    LDA VAR_MUS_TMR
    CMP #$02
    BNE utm_rts
    LDA #$40
    STA SID_V1CR
    LDA #$10
    STA SID_V3CR
    RTS
utm_step:
    LDA #11                ; upbeat arcade tempo
    STA VAR_MUS_TMR
    LDA VAR_MUS_IDX
    AND #$0F
    TAX
    INC VAR_MUS_IDX
    ; Melody (Voice 1 pulse)
    LDY title_mel,X
    BEQ utm_bass
    LDA note_lo,Y
    STA SID_V1FL
    LDA note_hi,Y
    STA SID_V1FH
    LDA #$08
    STA SID_V1AD
    LDA #$40
    STA SID_V1SR
    LDA #$41
    STA SID_V1CR
utm_bass:
    ; Bass (Voice 3 triangle)
    LDY title_bas,X
    LDA note_lo,Y
    STA SID_V3FL
    LDA note_hi,Y
    STA SID_V3FH
    LDA #$07
    STA SID_V3AD
    LDA #$30
    STA SID_V3SR
    LDA #$11
    STA SID_V3CR
utm_rts:
    RTS

update_game_music:
    ; Dynamic Voice 3 bassline that accelerates as fewer aliens remain!
    LDA VAR_SND3_T
    BNE ugm_rts            ; yield cleanly while dive whistle plays
    DEC VAR_MUS_TMR
    BEQ ugm_step
    LDA VAR_MUS_TMR
    CMP #$01
    BNE ugm_rts
    LDA #$10
    STA SID_V3CR
    RTS
ugm_step:
    ; Tempo from MB_ALIENS
    LDA MB_ALIENS
    CMP #25
    BCS ugm_t10
    CMP #13
    BCS ugm_t7
    CMP #6
    BCS ugm_t5
    LDA #3
    BNE ugm_tst
ugm_t10:
    LDA #10
    BNE ugm_tst
ugm_t7:
    LDA #7
    BNE ugm_tst
ugm_t5:
    LDA #5
ugm_tst:
    STA VAR_MUS_TMR
    LDA VAR_MUS_IDX
    AND #$07
    TAX
    INC VAR_MUS_IDX
    LDY game_bas,X
    LDA note_lo,Y
    STA SID_V3FL
    LDA note_hi,Y
    STA SID_V3FH
    LDA #$05
    STA SID_V3AD
    LDA #$10
    STA SID_V3SR
    LDA #$11
    STA SID_V3CR
ugm_rts:
    RTS

update_sound:
    ; Priority: Bonus Mystery Ship rising arpeggio on Voice 1
    LDA VAR_BON_CHM
    BEQ us_v1_laser
    DEC VAR_BON_CHM
    BEQ us_bc_off
    LDA VAR_BON_CHM
    LSR A
    LSR A
    TAX
    LDY bon_chm_notes,X
    LDA note_lo,Y
    STA SID_V1FL
    LDA note_hi,Y
    STA SID_V1FH
    LDA #$41
    STA SID_V1CR
    JMP us_v2
us_bc_off:
    LDA #$40
    STA SID_V1CR
    JMP us_v2

us_v1_laser:
    ; Voice 1 laser sweep down
    LDA VAR_SND1_T
    BEQ us_v2
    DEC VAR_SND1_T
    BEQ us_v1_off
    LDA VAR_SND1_F
    SEC
    SBC #$09
    STA VAR_SND1_F
    STA SID_V1FH
    JMP us_v2
us_v1_off:
    LDA #$20
    STA SID_V1CR

us_v2:
    ; Voice 2 explosion sweep down
    LDA VAR_SND2_T
    BEQ us_v3
    DEC VAR_SND2_T
    BEQ us_v2_off
    LDA VAR_SND2_F
    CMP #$03
    BCC us_v3
    DEC VAR_SND2_F
    LDA VAR_SND2_F
    STA SID_V2FH
    JMP us_v3
us_v2_off:
    LDA #$80
    STA SID_V2CR

us_v3:
    ; Voice 3 march/dive whistle
    LDA VAR_SND3_T
    BEQ us_rts
    DEC VAR_SND3_T
    BNE us_v3_sw
    LDA #$10
    STA SID_V3CR
    RTS
us_v3_sw:
    LDA VAR_SND3_F
    SEC
    SBC #$02
    CMP #$06
    BCC us_rts
    STA VAR_SND3_F
    STA SID_V3FH
us_rts:
    RTS

; =============================================================================
; Static Tables & Embedded Alien Base Frames
; =============================================================================
bit_mask:
    .byte $01, $02, $04, $08, $10, $20, $40, $80
inv_mask:
    .byte $FE, $FD, $FB, $F7, $EF, $DF, $BF, $7F

form_screen_row:
    .byte 3, 5, 7, 9, 11
row_type:
    .byte 0, 1, 2, 3, 3
row_color:
    .byte 7, 10, 4, 3, 13    ; Yellow, LtRed, Purple, Cyan, LtGreen
row_mul10:
    .byte 0, 10, 20, 30, 40

; Formation hit scores (BCD lo, mid): 150, 50, 40, 30, 30
row_score_lo:
    .byte $50, $50, $40, $30, $30
row_score_mid:
    .byte $01, $00, $00, $00, $00

; Diving hit scores by type (BCD lo, mid): 300, 100, 80, 60
dive_score_lo:
    .byte $00, $00, $80, $60
dive_score_mid:
    .byte $03, $01, $00, $00

sine_dx:
    .byte {sine_str}
loop_dx:
    .byte {loop_dx_str}
loop_dy:
    .byte {loop_dy_str}
bonus_colors:
    .byte 7, 1, 3, 10        ; Yellow, White, Cyan, LtRed

note_lo:
    .byte {note_lo_str}
note_hi:
    .byte {note_hi_str}
title_mel:
    .byte {title_mel_str}
title_bas:
    .byte {title_bas_str}
game_bas:
    .byte {game_bas_str}
bon_chm_notes:
    .byte {bon_chm}
jingle_start:
    .byte {j_start}
jingle_clear:
    .byte {j_clear}
jingle_over:
    .byte {j_over}

row_scr_lo:
    .byte {scr_lo}
row_scr_hi:
    .byte {scr_hi}
row_col_hi:
    .byte {col_hi}

slot_to_col:
    .byte {slot_col}
slot_to_row:
    .byte {slot_row}

star_init_col:
    .byte 1, 3, 7, 11, 14, 18, 22, 26, 29, 32, 35, 38, 2, 37, 16, 24
star_init_row:
    .byte 2, 8, 14, 20, 4, 10, 16, 22, 6, 12, 18, 23, 15, 5, 19, 13
star_init_spd:
    .byte 2, 3, 1, 2, 3, 2, 1, 3, 2, 1, 3, 2, 1, 2, 3, 1
star_init_clr:
    .byte 1, 15, 3, 10, 14, 7, 1, 15, 3, 14, 7, 10, 1, 3, 15, 7

; 40-char HUD Row 0 ("  SCORE          HI-SCORE       WAVE    ")
hud_row0:
    .byte 32,32,19,3,15,18,5,32,32,32,32,32,32,32,32,32,32,8,9,45,19,3,15,18,5,32,32,32,32,32,32,32,23,1,22,5,32,32,32,32
hud_col0:
    .byte 10,10,10,10,10,10,10,10,10,10,10,10,10,10,10,10,10,7,7,7,7,7,7,7,7,7,7,7,7,7,7,7,3,3,3,3,3,3,3,3

alien_base_data:
    .byte {alien_bytes}
"""


# =============================================================================
# 4. Commodore 64 BASIC V2 Tokenizer
# =============================================================================

BASIC_TOKENS: List[Tuple[str, int]] = [
    # Ordered longest-first so e.g. PRINT# / GOSUB / RESTORE match cleanly
    ("RESTORE", 0x8C), ("RETURN", 0x8E), ("VERIFY", 0x95),
    ("PRINT#", 0x98), ("INPUT#", 0x84), ("RIGHT$", 0xC9),
    ("CLOSE", 0xA0), ("GOSUB", 0x8D), ("INPUT", 0x85),
    ("LEFT$", 0xC8), ("PRINT", 0x99), ("CONT", 0x9A),
    ("DATA", 0x83), ("GOTO", 0x89), ("LIST", 0x9B),
    ("LOAD", 0x93), ("MID$", 0xCA), ("NEXT", 0x82),
    ("OPEN", 0x9F), ("PEEK", 0xC2), ("POKE", 0x97),
    ("READ", 0x87), ("SAVE", 0x94), ("STEP", 0xA9),
    ("STOP", 0x90), ("WAIT", 0x92), ("ABS", 0xB6),
    ("AND", 0xAF), ("ASC", 0xC6), ("ATN", 0xC1),
    ("CHR$", 0xC7), ("CLR", 0x9C), ("CMD", 0x9D),
    ("COS", 0xBE), ("DEF", 0x96), ("DIM", 0x86),
    ("END", 0x80), ("EXP", 0xBD), ("FOR", 0x81),
    ("FRE", 0xB8), ("GET", 0xA1), ("INT", 0xB5),
    ("LEN", 0xC3), ("LET", 0x88), ("LOG", 0xBC),
    ("NEW", 0xA2), ("NOT", 0xA8), ("POS", 0xB9),
    ("REM", 0x8F), ("RND", 0xBB), ("RUN", 0x8A),
    ("SGN", 0xB4), ("SIN", 0xBF), ("SPC(", 0xA6),
    ("SQR", 0xBA), ("STR$", 0xC4), ("SYS", 0x9E),
    ("TAB(", 0xA3), ("TAN", 0xC0), ("USR", 0xB7),
    ("VAL", 0xC5), ("FN", 0xA5), ("GO", 0xCB),
    ("IF", 0x8B), ("ON", 0x91), ("OR", 0xB0),
    ("PI", 0xFF), ("TO", 0xA4), ("THEN", 0xA7),
    ("+", 0xAA), ("-", 0xAB), ("*", 0xAC), ("/", 0xAD),
    ("^", 0xAE), (">", 0xB1), ("=", 0xB2), ("<", 0xB3),
]


def tokenize_basic_line(text: str) -> bytes:
    """Convert ASCII/PETSCII BASIC V2 line body (no line number) to token bytes."""
    out = bytearray()
    i = 0
    n = len(text)
    in_quote = False
    in_rem = False
    in_data = False

    while i < n:
        ch = text[i]
        if in_rem:
            out.append(ord(ch))
            i += 1
            continue
        if in_quote:
            out.append(ord(ch))
            if ch == '"':
                in_quote = False
            i += 1
            continue
        if ch == '"':
            out.append(ord(ch))
            in_quote = True
            i += 1
            continue
        if in_data:
            if ch == ":":
                in_data = False
            out.append(ord(ch))
            i += 1
            continue

        # Try matching BASIC keyword/operator (case-insensitive)
        matched = False
        upper_slice = text[i:]
        for kw, tok in BASIC_TOKENS:
            if upper_slice.upper().startswith(kw):
                out.append(tok)
                i += len(kw)
                if kw == "REM":
                    in_rem = True
                elif kw == "DATA":
                    in_data = True
                matched = True
                break
        if matched:
            continue

        out.append(ord(ch))
        i += 1

    return bytes(out)


def build_prg(basic_lines: List[Tuple[int, str]], load_addr: int = 0x0801) -> bytes:
    out = bytearray([load_addr & 0xFF, (load_addr >> 8) & 0xFF])
    addr = load_addr
    for lineno, body in basic_lines:
        tok = tokenize_basic_line(body)
        line_len = 2 + 2 + len(tok) + 1
        next_addr = addr + line_len
        out.append(next_addr & 0xFF)
        out.append((next_addr >> 8) & 0xFF)
        out.append(lineno & 0xFF)
        out.append((lineno >> 8) & 0xFF)
        out.extend(tok)
        out.append(0x00)
        addr = next_addr
    # End-of-program marker (two zero bytes)
    out.extend(b"\x00\x00")
    return bytes(out)


# =============================================================================
# 5. Generate Compact Hex DATA Blocks + Clean Hybrid BASIC V2 Game Wrapper
# =============================================================================

def hex_data_lines(blob: bytes, start_line: int, step: int = 10, bytes_per_line: int = 24) -> Tuple[List[Tuple[int, str]], int]:
    lines: List[Tuple[int, str]] = []
    ln = start_line
    for i in range(0, len(blob), bytes_per_line):
        chunk = blob[i:i + bytes_per_line]
        lines.append((ln, f'DATA "{chunk.hex().upper()}"'))
        ln += step
    return lines, ln


def build_basic_listing(ml_code: bytes, sprites: bytes, extra_chars: bytes) -> List[Tuple[int, str]]:
    ml_end = 0x8000 + len(ml_code)
    sp_end = 0x6800 + len(sprites)
    ch_end = 0x6400 + len(extra_chars)

    # Compact hex DATA blocks (40 bytes = 80 hex chars per line to maximize BASIC headroom)
    # Sentinel line: DATA "END"
    ml_lines, next_ln = hex_data_lines(ml_code, 1000, step=5, bytes_per_line=40)
    ml_lines.append((next_ln, 'DATA "END"'))

    sp_lines, next_ln = hex_data_lines(sprites, 3000, step=5, bytes_per_line=40)
    sp_lines.append((next_ln, 'DATA "END"'))

    ch_lines, next_ln = hex_data_lines(extra_chars, 5000, step=5, bytes_per_line=40)
    ch_lines.append((next_ln, 'DATA "END"'))

    # Note: Keep BASIC text clean ASCII uppercase (maps 1:1 to C64 uppercase screen/PETSCII!).
    # Color control via POKE 646, color (zero non-ASCII control codes in .bas file!).
    program: List[Tuple[int, str]] = [
        (10, 'REM GALAXIAN C64 - IBRIDO BASIC V2 + 6502 ML'),
        (15, 'POKE 55,0:POKE 56,96:CLR'),
        (20, 'POKE 53280,0:POKE 53281,0:POKE 53269,0:POKE 646,3'),
        (30, 'PRINT CHR$(147):PRINT:PRINT TAB(14);"GALAXIAN C64"'),
        (40, 'POKE 646,7:PRINT:PRINT TAB(7);"CARICAMENTO MOTORE 6502..."'),
        (50, 'POKE 646,15:PRINT TAB(6);'),
        # Load ML ($8000 = 32768), Sprites ($6800 = 26624), Extra Chars ($6400 = 25600)
        # Note: C64 BASIC V2 RESTORE takes NO line number; blocks are read sequentially!
        (60, 'A=32768:RESTORE:GOSUB 900'),
        (70, 'PRINT".";:A=26624:GOSUB 900'),
        (80, 'PRINT".";:A=25600:GOSUB 900'),
        # Init ML engine (copy Char ROM, pre-shift aliens, switch Bank 1, SID)
        (90, 'SYS 32768'),

        # --- Title Screen (100-270) ---
        (100, 'POKE 53269,0:POKE 40462,1:PRINT CHR$(147)'),
        (110, 'SYS 32780'),
        (120, 'POKE 646,7:PRINT CHR$(19);CHR$(17);CHR$(17);CHR$(17);CHR$(17);'),
        (130, 'POKE 646,7:PRINT TAB(12);"==============="'),
        (140, 'POKE 646,10:PRINT TAB(12);"G A L A X I A N"'),
        (150, 'POKE 646,7:PRINT TAB(12);"==============="'),
        (160, 'POKE 646,15:PRINT:PRINT TAB(6);"PUNTEGGIO (PIU IN PICCHIATA)"'),
        (170, 'POKE 646,7:PRINT:PRINT TAB(12);"FLAGSHIP    150 / 300"'),
        (180, 'POKE 646,10:PRINT TAB(12);"RED GUARD    50 / 100"'),
        (190, 'POKE 646,4:PRINT TAB(12);"PURPLE       40 /  80"'),
        (200, 'POKE 646,3:PRINT TAB(12);"CYAN DRONE   30 /  60"'),
        (210, 'POKE 646,13:PRINT TAB(12);"GREEN DRONE  30 /  60"'),
        (215, 'POKE 646,1:PRINT TAB(12);"BONUS UFO    500!"'),
        (220, 'POKE 646,1:PRINT:PRINT TAB(9);"TASTI: Z / X + SPAZIO"'),
        (230, 'POKE 646,14:PRINT TAB(8);"OPPURE JOYSTICK PORTA 2"'),
        (240, 'POKE 646,7:PRINT:PRINT TAB(9);"PREMI SPAZIO O FUOCO"'),
        (250, 'POKE 646,11:PRINT:PRINT TAB(12);"RUN/STOP = ESCI"'),
        # Draw alien glyphs aligned to rows 10..14 (Screen $6C00 = 27648)
        (260, 'POKE 27648+10*40+9,64:POKE 27648+10*40+10,65:POKE 55296+10*40+9,7:POKE 55296+10*40+10,7'),
        (262, 'POKE 27648+11*40+9,80:POKE 27648+11*40+10,81:POKE 55296+11*40+9,10:POKE 55296+11*40+10,10'),
        (264, 'POKE 27648+12*40+9,96:POKE 27648+12*40+10,97:POKE 55296+12*40+9,4:POKE 55296+12*40+10,4'),
        (266, 'POKE 27648+13*40+9,112:POKE 27648+13*40+10,113:POKE 55296+13*40+9,3:POKE 55296+13*40+10,3'),
        (268, 'POKE 27648+14*40+9,112:POKE 27648+14*40+10,113:POKE 55296+14*40+9,13:POKE 55296+14*40+10,13'),
        (270, 'SYS 32777'),

        # --- Start New Game (300-310) ---
        (300, 'POKE 40449,1:POKE 40450,3:POKE 40452,0:POKE 40453,0:POKE 40454,0'),
        (310, 'POKE 40458,3:POKE 40459,0'),

        # --- Wave Loop (400-450) ---
        (400, 'SYS 32771'),
        (410, 'SYS 32774'),
        (420, 'S=PEEK(40448)'),
        (430, 'IF S=1 THEN GOTO 500'),
        (440, 'IF S=2 THEN GOTO 600'),
        (450, 'POKE 53269,0:POKE 56576,(PEEK(56576) AND 252) OR 3:POKE 53272,21:POKE 648,4:POKE 646,14:PRINT CHR$(147);"GRAZIE PER AVER GIOCATO!":END'),

        # --- Wave Cleared Fanfare + Bonus (500-550) ---
        (500, 'WV=PEEK(40449):SYS 32783:POKE 646,7'),
        (505, 'BV=INT(PEEK(40461)/16)*1000+(PEEK(40461) AND 15)*100'),
        (510, 'PRINT CHR$(19);CHR$(17);CHR$(17);CHR$(17);CHR$(17);CHR$(17);CHR$(17);CHR$(17);CHR$(17);CHR$(17);CHR$(17);'),
        (520, 'PRINT TAB(10);"ONDATA";WV;"COMPLETATA!"'),
        (525, 'POKE 646,3:PRINT:PRINT TAB(11);"BONUS  +";BV;"PUNTI!"'),
        (530, 'FOR T=1 TO 1100:NEXT T'),
        (540, 'IF WV<99 THEN POKE 40449,WV+1'),
        (550, 'GOTO 400'),

        # --- Game Over Screen (600-660) ---
        (600, 'POKE 53269,0:POKE 646,10'),
        (610, 'PRINT CHR$(19);CHR$(17);CHR$(17);CHR$(17);CHR$(17);CHR$(17);CHR$(17);CHR$(17);CHR$(17);CHR$(17);'),
        (620, 'PRINT TAB(15);"GAME  OVER"'),
        (630, 'IF PEEK(40459)=1 THEN POKE 646,7:PRINT:PRINT TAB(13);"NUOVO  RECORD!"'),
        (640, 'POKE 646,1:PRINT:PRINT TAB(9);"PREMI SPAZIO O FUOCO"'),
        (650, 'SYS 32777'),
        (660, 'GOTO 100'),

        # --- Fast Hex DATA Loader Subroutine (900-950) ---
        (900, 'READ H$:IF H$="END" THEN RETURN'),
        (910, 'FOR I=1 TO LEN(H$) STEP 2'),
        (920, 'C=ASC(MID$(H$,I,1)):H=C-48+(C>64)*7'),
        (930, 'C=ASC(MID$(H$,I+1,1)):L=C-48+(C>64)*7'),
        (940, 'POKE A,H*16+L:A=A+1:NEXT I'),
        (950, 'PRINT".";:GOTO 900'),
    ]

    assert ml_end <= 0x9E00, f"ML code overflowed mailbox! End=${ml_end:04X} > $9E00"
    assert sp_end == 0x6C00, f"Sprite size mismatch: End=${sp_end:04X}"
    assert ch_end == 0x6440, f"Extra char size mismatch: End=${ch_end:04X}"

    program.extend(ml_lines)
    program.extend(sp_lines)
    program.extend(ch_lines)
    program.sort(key=lambda pair: pair[0])
    return program


def main() -> None:
    out_dir = os.path.dirname(os.path.abspath(__file__))

    alien_bases, extra_chars = build_base_chars()
    sprites = build_sprites()
    ml_src = build_ml_source(alien_bases)
    ml_code, symbols = assemble_6502(ml_src, org=0x8000)

    basic_lines = build_basic_listing(ml_code, sprites, extra_chars)
    prg = build_prg(basic_lines, load_addr=0x0801)

    prg_end = 0x0801 + len(prg) - 2
    print(f"ML engine size : {len(ml_code):4d} bytes ($8000 - ${0x8000 + len(ml_code):04X}) [limit $9E00]")
    print(f"Sprite data    : {len(sprites):4d} bytes ($6800 - ${0x6800 + len(sprites):04X})")
    print(f"Extra chars    : {len(extra_chars):4d} bytes ($6400 - ${0x6400 + len(extra_chars):04X})")
    print(f"BASIC PRG size : {len(prg):4d} bytes ($0801 - ${prg_end:04X}) [limit $6000]")

    if prg_end >= 0x6000:
        raise RuntimeError(
            f"PRG end address ${prg_end:04X} overlaps charset RAM at $6000! "
            f"Over by {prg_end - 0x6000} bytes."
        )

    # Sanity-check fixed entry points & mailbox symbols
    expected = {
        "MB_STATUS": 0x9E00,
        "MB_WAVE": 0x9E01,
        "MB_LIVES": 0x9E02,
        "MB_ALIENS": 0x9E03,
        "MB_SCORE0": 0x9E04,
        "MB_HI0": 0x9E07,
        "MB_BONUS_TH": 0x9E0A,
        "MB_NEW_HI": 0x9E0B,
        "MB_WBON_LO": 0x9E0C,
        "MB_WBON_MID": 0x9E0D,
        "MB_MUS_MODE": 0x9E0E,
    }
    for name, addr in expected.items():
        assert symbols[name] == addr, f"{name} mismatch: ${symbols[name]:04X} != ${addr:04X}"

    # Verify BASIC line link pointers integrity
    offset = 2
    addr = 0x0801
    count = 0
    while offset + 2 <= len(prg):
        next_ptr = prg[offset] | (prg[offset + 1] << 8)
        if next_ptr == 0:
            break
        delta = next_ptr - addr
        assert 5 <= delta <= 255, f"Bad BASIC line link at offset {offset}: delta={delta}"
        assert prg[offset + delta - 1] == 0x00, f"Missing EOL null at offset {offset + delta - 1}"
        offset += delta
        addr = next_ptr
        count += 1
    assert count == len(basic_lines), f"BASIC line count mismatch: {count} != {len(basic_lines)}"

    prg_path = os.path.join(out_dir, "galaxian.prg")
    with open(prg_path, "wb") as f:
        f.write(prg)

    bas_path = os.path.join(out_dir, "galaxian.bas")
    with open(bas_path, "w", encoding="ascii", newline="\r\n") as f:
        for ln, body in basic_lines:
            f.write(f"{ln} {body}\n")

    print(f"\nOK! Generated:\n  {prg_path}\n  {bas_path}")
    print(f"Headroom before $6000 charset RAM: {0x6000 - prg_end} bytes")


if __name__ == "__main__":
    main()
