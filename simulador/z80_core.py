"""
Montador (Assembler 2-pass) e Emulador de CPU Zilog Z80 em Python puro.
Projetado para compilar e executar diretamente o código `z80/dino_z80.asm`
no simulador da matriz de LEDs 32x8.
"""

from __future__ import annotations
import re
from typing import Callable, Dict, List, Optional, Tuple


# ==============================================================================
# MONTADOR Z80 (2 PASSAGENS)
# ==============================================================================

REG8 = {"B": 0, "C": 1, "D": 2, "E": 3, "H": 4, "L": 5, "(HL)": 6, "A": 7}
REG16 = {"BC": 0, "DE": 1, "HL": 2, "SP": 3}
REG16_PUSH = {"BC": 0, "DE": 1, "HL": 2, "AF": 3}
COND = {"NZ": 0, "Z": 1, "NC": 2, "C": 3}


def _strip_comment(line: str) -> str:
    in_str = False
    quote = ""
    for i, ch in enumerate(line):
        if ch in ("'", '"') and not in_str:
            in_str = True
            quote = ch
        elif ch == quote and in_str:
            in_str = False
        elif ch == ";" and not in_str:
            return line[:i]
    return line


def _split_operands(ops_str: str) -> List[str]:
    if not ops_str.strip():
        return []
    parts: List[str] = []
    cur: List[str] = []
    depth = 0
    for ch in ops_str:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())
    return parts


def _eval_expr(expr: str, symbols: Dict[str, int]) -> int:
    expr = expr.strip()
    # Substitui literais hexadecimais 0xNN ou NNH e binários 0bNN
    def repl_token(m: re.Match) -> str:
        tok = m.group(0)
        up = tok.upper()
        if up.startswith("0X"):
            return str(int(tok, 16))
        if up.startswith("0B"):
            return str(int(tok, 2))
        if up.endswith("H") and all(c in "0123456789ABCDEF" for c in up[:-1]):
            return str(int(up[:-1], 16))
        if tok in symbols:
            return str(symbols[tok])
        if up in symbols:
            return str(symbols[up])
        return tok

    replaced = re.sub(r"\b[A-Za-z_][A-Za-z0-9_]*\b|\b0[xXbB][0-9A-Fa-f]+\b|\b[0-9][0-9A-Fa-f]*[Hh]\b", repl_token, expr)
    return int(eval(replaced, {"__builtins__": {}}, {}))


class Z80Assembler:
    """Montador Z80 de duas passagens para gerar binário ROM a partir de .asm."""

    def assemble(self, source: str) -> Tuple[bytearray, Dict[str, int]]:
        lines = source.splitlines()
        symbols: Dict[str, int] = {}
        rom = bytearray(65536)
        max_addr = 0

        for pass_num in (1, 2):
            pc = 0
            for lineno, raw_line in enumerate(lines, 1):
                line = _strip_comment(raw_line).strip()
                if not line:
                    continue

                # Trata EQU antes de labels comuns: NAME EQU VAL
                m_equ = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s+EQU\s+(.+)$", line, re.IGNORECASE)
                if m_equ:
                    name, val_expr = m_equ.group(1), m_equ.group(2)
                    symbols[name] = _eval_expr(val_expr, symbols)
                    continue

                # Trata label opcional: LABEL: ...
                if ":" in line:
                    lbl_part, rest = line.split(":", 1)
                    lbl = lbl_part.strip()
                    if lbl:
                        symbols[lbl] = pc
                    line = rest.strip()
                    if not line:
                        continue

                parts = line.split(None, 1)
                op = parts[0].upper()
                ops = _split_operands(parts[1]) if len(parts) > 1 else []

                def ev(s: str) -> int:
                    if pass_num == 1:
                        try:
                            return _eval_expr(s, symbols)
                        except Exception:
                            return 0
                    return _eval_expr(s, symbols)

                if op == "ORG":
                    pc = ev(ops[0])
                    continue
                if op == "DS":
                    pc += ev(ops[0])
                    continue
                if op == "DB":
                    for item in ops:
                        val = ev(item) & 0xFF
                        if pass_num == 2:
                            rom[pc] = val
                        pc += 1
                    max_addr = max(max_addr, pc)
                    continue
                if op == "DW":
                    for item in ops:
                        val = ev(item) & 0xFFFF
                        if pass_num == 2:
                            rom[pc] = val & 0xFF
                            rom[pc + 1] = (val >> 8) & 0xFF
                        pc += 2
                    max_addr = max(max_addr, pc)
                    continue

                code = self._encode(op, ops, pc, ev, pass_num, lineno)
                if pass_num == 2:
                    for b in code:
                        rom[pc] = b
                        pc += 1
                else:
                    pc += len(code)
                max_addr = max(max_addr, pc)

        return rom[:max_addr], symbols

    def _encode(self, op: str, ops: List[str], pc: int, ev: Callable[[str], int], pass_num: int, lineno: int) -> List[int]:
        uops = [o.upper() for o in ops]

        if op == "NOP":
            return [0x00]
        if op == "HALT":
            return [0x76]
        if op == "DI":
            return [0xF3]
        if op == "EI":
            return [0xFB]
        if op == "RLCA":
            return [0x07]
        if op == "RRCA":
            return [0x0F]

        if op == "LD":
            dst, src = uops[0], uops[1]
            raw_src = ops[1]
            raw_dst = ops[0]

            if dst in REG8 and src in REG8 and not (dst == "(HL)" and src == "(HL)"):
                return [0x40 | (REG8[dst] << 3) | REG8[src]]

            if dst in REG8 and not (src.startswith("(") and src.endswith(")")):
                return [0x06 | (REG8[dst] << 3), ev(raw_src) & 0xFF]

            if dst in REG16 and not (src.startswith("(") and src.endswith(")")):
                val = ev(raw_src) & 0xFFFF
                return [0x01 | (REG16[dst] << 4), val & 0xFF, (val >> 8) & 0xFF]

            if dst == "A" and src == "(BC)":
                return [0x0A]
            if dst == "A" and src == "(DE)":
                return [0x1A]
            if dst == "(BC)" and src == "A":
                return [0x02]
            if dst == "(DE)" and src == "A":
                return [0x12]

            if dst == "A" and src.startswith("(") and src.endswith(")") and src not in ("(HL)", "(BC)", "(DE)"):
                val = ev(raw_src[1:-1]) & 0xFFFF
                return [0x3A, val & 0xFF, (val >> 8) & 0xFF]

            if src == "A" and dst.startswith("(") and dst.endswith(")") and dst not in ("(HL)", "(BC)", "(DE)"):
                val = ev(raw_dst[1:-1]) & 0xFFFF
                return [0x32, val & 0xFF, (val >> 8) & 0xFF]

        if op == "INC":
            dst = uops[0]
            if dst in REG8:
                return [0x04 | (REG8[dst] << 3)]
            if dst in REG16:
                return [0x03 | (REG16[dst] << 4)]

        if op == "DEC":
            dst = uops[0]
            if dst in REG8:
                return [0x05 | (REG8[dst] << 3)]
            if dst in REG16:
                return [0x0B | (REG16[dst] << 4)]

        if op == "ADD":
            if uops[0] == "HL" and uops[1] in REG16:
                return [0x09 | (REG16[uops[1]] << 4)]
            if uops[0] == "A":
                src = uops[1]
                if src in REG8:
                    return [0x80 | REG8[src]]
                return [0xC6, ev(ops[1]) & 0xFF]

        alu_map = {"SUB": (0x90, 0xD6), "AND": (0xA0, 0xE6), "XOR": (0xA8, 0xEE), "OR": (0xB0, 0xF6), "CP": (0xB8, 0xFE)}
        if op in alu_map:
            reg_base, imm_op = alu_map[op]
            src = uops[0]
            if src in REG8:
                return [reg_base | REG8[src]]
            return [imm_op, ev(ops[0]) & 0xFF]

        if op == "SRL" and uops[0] in REG8:
            return [0xCB, 0x38 | REG8[uops[0]]]
        if op == "SLA" and uops[0] in REG8:
            return [0xCB, 0x20 | REG8[uops[0]]]

        if op == "JR":
            if len(ops) == 1:
                rel = (ev(ops[0]) - (pc + 2)) if pass_num == 2 else 0
                if pass_num == 2 and not (-128 <= rel <= 127):
                    raise ValueError(f"Salto JR fora do alcance (-128..+127) na linha {lineno}: {rel}")
                return [0x18, rel & 0xFF]
            cc = COND[uops[0]]
            rel = (ev(ops[1]) - (pc + 2)) if pass_num == 2 else 0
            if pass_num == 2 and not (-128 <= rel <= 127):
                raise ValueError(f"Salto JR fora do alcance (-128..+127) na linha {lineno}: {rel}")
            return [0x20 | (cc << 3), rel & 0xFF]

        if op == "DJNZ":
            rel = (ev(ops[0]) - (pc + 2)) if pass_num == 2 else 0
            if pass_num == 2 and not (-128 <= rel <= 127):
                raise ValueError(f"Salto DJNZ fora do alcance (-128..+127) na linha {lineno}: {rel}")
            return [0x10, rel & 0xFF]

        if op == "JP":
            if len(ops) == 1:
                val = ev(ops[0]) & 0xFFFF
                return [0xC3, val & 0xFF, (val >> 8) & 0xFF]
            cc = COND[uops[0]]
            val = ev(ops[1]) & 0xFFFF
            return [0xC2 | (cc << 3), val & 0xFF, (val >> 8) & 0xFF]

        if op == "CALL":
            if len(ops) == 1:
                val = ev(ops[0]) & 0xFFFF
                return [0xCD, val & 0xFF, (val >> 8) & 0xFF]
            cc = COND[uops[0]]
            val = ev(ops[1]) & 0xFFFF
            return [0xC4 | (cc << 3), val & 0xFF, (val >> 8) & 0xFF]

        if op == "RET":
            if not ops:
                return [0xC9]
            return [0xC0 | (COND[uops[0]] << 3)]

        if op == "PUSH" and uops[0] in REG16_PUSH:
            return [0xC5 | (REG16_PUSH[uops[0]] << 4)]
        if op == "POP" and uops[0] in REG16_PUSH:
            return [0xC1 | (REG16_PUSH[uops[0]] << 4)]

        if op == "OUT" and uops[1] == "A":
            port = ev(ops[0].strip()[1:-1]) & 0xFF
            return [0xD3, port]
        if op == "IN" and uops[0] == "A":
            port = ev(ops[1].strip()[1:-1]) & 0xFF
            return [0xDB, port]

        raise ValueError(f"Instrução Z80 não suportada na linha {lineno}: {op} {ops}")


# ==============================================================================
# EMULADOR DE CPU Z80
# ==============================================================================

FLAG_C = 0x01
FLAG_N = 0x02
FLAG_P = 0x04
FLAG_H = 0x10
FLAG_Z = 0x40
FLAG_S = 0x80


class Z80CPU:
    """Emulador de CPU Zilog Z80 com barramentos de Memória (64KB) e E/S (256 portas)."""

    def __init__(self) -> None:
        self.mem = bytearray(65536)
        self.a = 0
        self.f = 0
        self.b = 0
        self.c = 0
        self.d = 0
        self.e = 0
        self.h = 0
        self.l = 0
        self.sp = 0xFFFF
        self.pc = 0x0000
        self.halted = False
        self.iff = False

        self.in_handler: Callable[[int], int] = lambda port: 0
        self.out_handler: Callable[[int, int], None] = lambda port, val: None

    def load_rom(self, rom: bytes, addr: int = 0) -> None:
        self.mem[addr : addr + len(rom)] = rom

    def reset(self) -> None:
        self.a = self.f = self.b = self.c = self.d = self.e = self.h = self.l = 0
        self.sp = 0xFFFF
        self.pc = 0x0000
        self.halted = False

    def _hl(self) -> int:
        return (self.h << 8) | self.l

    def _set_hl(self, val: int) -> None:
        self.h = (val >> 8) & 0xFF
        self.l = val & 0xFF

    def _get_r8(self, idx: int) -> int:
        if idx == 0: return self.b
        if idx == 1: return self.c
        if idx == 2: return self.d
        if idx == 3: return self.e
        if idx == 4: return self.h
        if idx == 5: return self.l
        if idx == 6: return self.mem[self._hl()]
        return self.a

    def _set_r8(self, idx: int, val: int) -> None:
        val &= 0xFF
        if idx == 0: self.b = val
        elif idx == 1: self.c = val
        elif idx == 2: self.d = val
        elif idx == 3: self.e = val
        elif idx == 4: self.h = val
        elif idx == 5: self.l = val
        elif idx == 6: self.mem[self._hl()] = val
        else: self.a = val

    def _get_r16(self, idx: int) -> int:
        if idx == 0: return (self.b << 8) | self.c
        if idx == 1: return (self.d << 8) | self.e
        if idx == 2: return (self.h << 8) | self.l
        return self.sp

    def _set_r16(self, idx: int, val: int) -> None:
        val &= 0xFFFF
        if idx == 0: self.b, self.c = val >> 8, val & 0xFF
        elif idx == 1: self.d, self.e = val >> 8, val & 0xFF
        elif idx == 2: self.h, self.l = val >> 8, val & 0xFF
        else: self.sp = val

    def _fetch8(self) -> int:
        v = self.mem[self.pc]
        self.pc = (self.pc + 1) & 0xFFFF
        return v

    def _fetch16(self) -> int:
        lo = self._fetch8()
        hi = self._fetch8()
        return (hi << 8) | lo

    def _push16(self, val: int) -> None:
        self.sp = (self.sp - 1) & 0xFFFF
        self.mem[self.sp] = (val >> 8) & 0xFF
        self.sp = (self.sp - 1) & 0xFFFF
        self.mem[self.sp] = val & 0xFF

    def _pop16(self) -> int:
        lo = self.mem[self.sp]
        self.sp = (self.sp + 1) & 0xFFFF
        hi = self.mem[self.sp]
        self.sp = (self.sp + 1) & 0xFFFF
        return (hi << 8) | lo

    def _cond(self, cc: int) -> bool:
        if cc == 0: return not (self.f & FLAG_Z)
        if cc == 1: return bool(self.f & FLAG_Z)
        if cc == 2: return not (self.f & FLAG_C)
        return bool(self.f & FLAG_C)

    def _set_sz(self, val: int, carry: int = 0) -> None:
        val &= 0xFF
        self.f = (FLAG_S if (val & 0x80) else 0) | (FLAG_Z if val == 0 else 0) | (FLAG_C if carry else 0)

    def _alu(self, op_idx: int, val: int) -> None:
        if op_idx == 0:  # ADD
            res = self.a + val
            self.a = res & 0xFF
            self._set_sz(self.a, res > 0xFF)
        elif op_idx == 2:  # SUB
            res = self.a - val
            self.a = res & 0xFF
            self._set_sz(self.a, res < 0)
        elif op_idx == 4:  # AND
            self.a &= val
            self._set_sz(self.a, 0)
        elif op_idx == 5:  # XOR
            self.a ^= val
            self._set_sz(self.a, 0)
        elif op_idx == 6:  # OR
            self.a |= val
            self._set_sz(self.a, 0)
        elif op_idx == 7:  # CP
            res = self.a - val
            self._set_sz(res & 0xFF, res < 0)

    def step(self) -> None:
        if self.halted:
            return
        op = self._fetch8()

        if op == 0x00:  # NOP
            return
        if op == 0x76:  # HALT
            self.halted = True
            return
        if op == 0xF3:  # DI
            self.iff = False
            return
        if op == 0xFB:  # EI
            self.iff = True
            return

        # LD r, r' (0x40..0x7F)
        if 0x40 <= op <= 0x7F:
            self._set_r8((op >> 3) & 7, self._get_r8(op & 7))
            return

        # LD r, n
        if (op & 0xC7) == 0x06:
            self._set_r8((op >> 3) & 7, self._fetch8())
            return

        # LD rr, nn
        if (op & 0xCF) == 0x01:
            self._set_r16((op >> 4) & 3, self._fetch16())
            return

        # LD A, (BC)/(DE) e LD (BC)/(DE), A
        if op == 0x0A:
            self.a = self.mem[(self.b << 8) | self.c]
            return
        if op == 0x1A:
            self.a = self.mem[(self.d << 8) | self.e]
            return
        if op == 0x02:
            self.mem[(self.b << 8) | self.c] = self.a
            return
        if op == 0x12:
            self.mem[(self.d << 8) | self.e] = self.a
            return

        # LD A, (nn) / LD (nn), A
        if op == 0x3A:
            self.a = self.mem[self._fetch16()]
            return
        if op == 0x32:
            self.mem[self._fetch16()] = self.a
            return

        # INC r / DEC r
        if (op & 0xC7) == 0x04:
            r = (op >> 3) & 7
            v = (self._get_r8(r) + 1) & 0xFF
            self._set_r8(r, v)
            c = self.f & FLAG_C
            self._set_sz(v, c)
            return
        if (op & 0xC7) == 0x05:
            r = (op >> 3) & 7
            v = (self._get_r8(r) - 1) & 0xFF
            self._set_r8(r, v)
            c = self.f & FLAG_C
            self._set_sz(v, c)
            return

        # INC rr / DEC rr / ADD HL, rr
        if (op & 0xCF) == 0x03:
            rr = (op >> 4) & 3
            self._set_r16(rr, self._get_r16(rr) + 1)
            return
        if (op & 0xCF) == 0x0B:
            rr = (op >> 4) & 3
            self._set_r16(rr, self._get_r16(rr) - 1)
            return
        if (op & 0xCF) == 0x09:
            res = self._hl() + self._get_r16((op >> 4) & 3)
            self._set_hl(res)
            if res > 0xFFFF:
                self.f |= FLAG_C
            else:
                self.f &= ~FLAG_C
            return

        # ALU A, r (0x80..0xBF)
        if 0x80 <= op <= 0xBF:
            self._alu((op >> 3) & 7, self._get_r8(op & 7))
            return

        # ALU A, n
        if (op & 0xC7) == 0xC6:
            self._alu((op >> 3) & 7, self._fetch8())
            return

        # Prefixo CB (SRL, SLA)
        if op == 0xCB:
            cb = self._fetch8()
            r = cb & 7
            v = self._get_r8(r)
            if (cb & 0xF8) == 0x38:  # SRL
                carry = v & 1
                v = v >> 1
                self._set_r8(r, v)
                self._set_sz(v, carry)
                return
            if (cb & 0xF8) == 0x20:  # SLA
                carry = (v >> 7) & 1
                v = (v << 1) & 0xFF
                self._set_r8(r, v)
                self._set_sz(v, carry)
                return

        # Saltos relativos: JR, JR cc, DJNZ
        if op == 0x18:
            e = self._fetch8()
            if e >= 128: e -= 256
            self.pc = (self.pc + e) & 0xFFFF
            return
        if op in (0x20, 0x28, 0x30, 0x38):
            e = self._fetch8()
            if e >= 128: e -= 256
            if self._cond((op >> 3) & 3):
                self.pc = (self.pc + e) & 0xFFFF
            return
        if op == 0x10:
            e = self._fetch8()
            if e >= 128: e -= 256
            self.b = (self.b - 1) & 0xFF
            if self.b != 0:
                self.pc = (self.pc + e) & 0xFFFF
            return

        # JP, CALL, RET
        if op == 0xC3:
            self.pc = self._fetch16()
            return
        if (op & 0xE7) == 0xC2:
            addr = self._fetch16()
            if self._cond((op >> 3) & 3):
                self.pc = addr
            return
        if op == 0xCD:
            addr = self._fetch16()
            self._push16(self.pc)
            self.pc = addr
            return
        if (op & 0xE7) == 0xC4:
            addr = self._fetch16()
            if self._cond((op >> 3) & 3):
                self._push16(self.pc)
                self.pc = addr
            return
        if op == 0xC9:
            self.pc = self._pop16()
            return
        if (op & 0xE7) == 0xC0:
            if self._cond((op >> 3) & 3):
                self.pc = self._pop16()
            return

        # PUSH / POP
        if (op & 0xCF) == 0xC5:
            rr = (op >> 4) & 3
            val = ((self.a << 8) | self.f) if rr == 3 else self._get_r16(rr)
            self._push16(val)
            return
        if (op & 0xCF) == 0xC1:
            rr = (op >> 4) & 3
            val = self._pop16()
            if rr == 3:
                self.a, self.f = val >> 8, val & 0xFF
            else:
                self._set_r16(rr, val)
            return

        # OUT (n), A / IN A, (n)
        if op == 0xD3:
            self.out_handler(self._fetch8(), self.a)
            return
        if op == 0xDB:
            self.a = self.in_handler(self._fetch8()) & 0xFF
            return

        raise RuntimeError(f"Opcode Z80 não implementado: 0x{op:02X} em PC=0x{self.pc - 1:04X}")
