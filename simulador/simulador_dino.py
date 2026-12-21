"""
Simulador Visual em Python (Tkinter) para o Jogo do Dinossauro no Z80
usando um Visor LCD 16x2 (Controlador HD44780 com CGRAM 5x8 pixels).

Compila e executa diretamente o código Assembly Z80 (`../z80/dino_z80.asm`),
emulando as portas do HD44780 (0x02 Comando, 0x03 Dados) e botões (0x01).

Controles:
  - Espaço ou Seta para Cima : Pular / Iniciar / Reiniciar
  - Seta para Baixo          : Abaixar
  - R                        : Reset do processador Z80
"""

from __future__ import annotations
import argparse
import os
import sys
import tkinter as tk
from typing import Dict, List

from z80_core import Z80Assembler, Z80CPU


PORT_INPUT = 0x01
PORT_LCD_CMD = 0x02
PORT_LCD_DATA = 0x03
PORT_BUZZER = 0x05

LCD_COLS = 16
LCD_ROWS = 2
CHAR_W = 5
CHAR_H = 8

# Fonte 5x8 mínima para caracteres ASCII exibidos pelo jogo no HD44780
ASCII_FONT_5X8: Dict[int, List[int]] = {
    0x20: [0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00],  # ' '
    ord("0"): [0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E, 0x00],
    ord("1"): [0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E, 0x00],
    ord("2"): [0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F, 0x00],
    ord("3"): [0x1F, 0x02, 0x04, 0x02, 0x01, 0x11, 0x0E, 0x00],
    ord("4"): [0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02, 0x00],
    ord("5"): [0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E, 0x00],
    ord("6"): [0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E, 0x00],
    ord("7"): [0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08, 0x00],
    ord("8"): [0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E, 0x00],
    ord("9"): [0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C, 0x00],
    ord("A"): [0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11, 0x00],
    ord("D"): [0x1E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x1E, 0x00],
    ord("E"): [0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F, 0x00],
    ord("G"): [0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F, 0x00],
    ord("I"): [0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E, 0x00],
    ord("M"): [0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11, 0x00],
    ord("N"): [0x11, 0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x00],
    ord("O"): [0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E, 0x00],
    ord("R"): [0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11, 0x00],
    ord("V"): [0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04, 0x00],
    ord("Z"): [0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F, 0x00],
}


class HD44780Emulator:
    """Emula o controlador de LCD alfanumérico HD44780 (16x2, DDRAM + CGRAM)."""

    def __init__(self) -> None:
        self.ddram = bytearray([0x20] * 128)
        self.cgram = bytearray(64)
        self.in_cgram = False
        self.addr = 0
        self.display_on = True

    def reset(self) -> None:
        self.ddram = bytearray([0x20] * 128)
        self.cgram = bytearray(64)
        self.in_cgram = False
        self.addr = 0
        self.display_on = True

    def write_cmd(self, cmd: int) -> None:
        cmd &= 0xFF
        if cmd == 0x01:  # Clear Display
            self.ddram = bytearray([0x20] * 128)
            self.in_cgram = False
            self.addr = 0
        elif cmd == 0x02:  # Return Home
            self.in_cgram = False
            self.addr = 0
        elif (cmd & 0xF8) == 0x08:  # Display ON/OFF Control
            self.display_on = bool(cmd & 0x04)
        elif (cmd & 0xC0) == 0x40:  # Set CGRAM Address
            self.in_cgram = True
            self.addr = cmd & 0x3F
        elif cmd & 0x80:  # Set DDRAM Address
            self.in_cgram = False
            self.addr = cmd & 0x7F

    def write_data(self, data: int) -> None:
        data &= 0xFF
        if self.in_cgram:
            self.cgram[self.addr] = data & 0x1F
            self.addr = (self.addr + 1) & 0x3F
        else:
            self.ddram[self.addr] = data
            self.addr = (self.addr + 1) & 0x7F

    def get_cell_bitmap(self, row: int, col: int) -> List[int]:
        """Retorna os 8 bytes (5 bits cada) do caractere na posição (row, col)."""
        dd_addr = (0x00 if row == 0 else 0x40) + col
        ch = self.ddram[dd_addr]
        if ch < 8:
            base = ch * 8
            return list(self.cgram[base : base + 8])
        return ASCII_FONT_5X8.get(ch, ASCII_FONT_5X8[0x20])


class DinoZ80Hardware:
    """Circuito Z80 conectado ao LCD 16x2 HD44780, botões e buzzer."""

    def __init__(self, asm_path: str) -> None:
        with open(asm_path, "r", encoding="utf-8") as f:
            source = f.read()

        assembler = Z80Assembler()
        self.rom, self.symbols = assembler.assemble(source)

        self.cpu = Z80CPU()
        self.cpu.load_rom(self.rom, 0x0000)
        self.cpu.in_handler = self._io_read
        self.cpu.out_handler = self._io_write

        self.lcd = HD44780Emulator()
        self.buttons: int = 0
        self.buzzer_on: bool = False

    def reset(self) -> None:
        self.cpu.reset()
        self.cpu.load_rom(self.rom, 0x0000)
        self.lcd.reset()
        self.buzzer_on = False

    def _io_read(self, port: int) -> int:
        if port == PORT_INPUT:
            return self.buttons & 0xFF
        return 0xFF

    def _io_write(self, port: int, val: int) -> None:
        if port == PORT_LCD_CMD:
            self.lcd.write_cmd(val)
        elif port == PORT_LCD_DATA:
            self.lcd.write_data(val)
        elif port == PORT_BUZZER:
            self.buzzer_on = bool(val & 0x01)

    def run_frame(self, max_steps: int = 8000) -> None:
        """Executa passos da CPU Z80 até concluir uma atualização completa do LCD."""
        main_loop_addr = self.symbols.get("MAIN_LOOP", 0)
        flush_addr = self.symbols.get("LCD_FLUSH_SCREEN", 0)
        saw_flush = False
        for _ in range(max_steps):
            pc_before = self.cpu.pc
            self.cpu.step()
            if pc_before == flush_addr:
                saw_flush = True
            elif saw_flush and self.cpu.pc == main_loop_addr:
                break

    def get_full_score(self) -> int:
        lo = self.cpu.mem[self.symbols["SCORE_LO"]]
        hi = self.cpu.mem[self.symbols["SCORE_HI"]]
        return (hi << 8) | lo

    def get_game_state(self) -> int:
        return self.cpu.mem[self.symbols["GAME_STATE"]]


class DinoLCDSimulatorApp:
    """Interface gráfica Tkinter simulando o módulo LCD 16x2 HD44780."""

    def __init__(self, hw: DinoZ80Hardware) -> None:
        self.hw = hw
        self.root = tk.Tk()
        self.root.title("Simulador Z80 - Jogo do Dinossauro (LCD 16x2 HD44780)")
        self.root.configure(bg="#16181d")
        self.root.resizable(False, False)

        # Temas fiéis a visores LCD 16x2 reais
        self.themes = [
            ("LCD Verde Clássico", "#0f380f", "#8bac0f", "#9bbc0f"),
            ("LCD Azul", "#eef6ff", "#1c60ad", "#165094"),
        ]
        self.theme_idx = 0
        _, self.px_on, self.px_off, self.lcd_bg = self.themes[0]

        self._build_ui()
        self._bind_keys()
        self._tick()

    def _build_ui(self) -> None:
        header = tk.Frame(self.root, bg="#16181d", padx=16, pady=10)
        header.pack(fill="x")

        tk.Label(
            header,
            text="DINO Z80  •  VISOR LCD 16×2 (HD44780)",
            font=("Consolas", 13, "bold"),
            fg="#e6edf3",
            bg="#16181d",
        ).pack(side="left")

        self.lbl_status = tk.Label(
            header,
            text="ESTADO: AGUARDANDO  |  PONTOS: 000",
            font=("Consolas", 11, "bold"),
            fg="#7ee787",
            bg="#16181d",
        )
        self.lbl_status.pack(side="right")

        # Moldura preta do módulo LCD 16x2
        bezel = tk.Frame(self.root, bg="#0b0d10", bd=8, relief="ridge", padx=14, pady=14)
        bezel.pack(padx=16, pady=4)

        self.px_size = 5
        self.px_gap = 1
        self.cell_gap = 6
        cell_w = CHAR_W * (self.px_size + self.px_gap)
        cell_h = CHAR_H * (self.px_size + self.px_gap)
        canvas_w = LCD_COLS * cell_w + (LCD_COLS - 1) * self.cell_gap + 16
        canvas_h = LCD_ROWS * cell_h + self.cell_gap + 16

        self.canvas = tk.Canvas(
            bezel,
            width=canvas_w,
            height=canvas_h,
            bg=self.lcd_bg,
            highlightthickness=0,
        )
        self.canvas.pack()

        # Cria a grade de pixels (16x2 células x 5x8 pixels)
        self.pixels: List[List[List[List[int]]]] = []
        for row in range(LCD_ROWS):
            row_cells = []
            for col in range(LCD_COLS):
                cx = 8 + col * (cell_w + self.cell_gap)
                cy = 8 + row * (cell_h + self.cell_gap)
                char_grid = []
                for py in range(CHAR_H):
                    line_ids = []
                    for px in range(CHAR_W):
                        x0 = cx + px * (self.px_size + self.px_gap)
                        y0 = cy + py * (self.px_size + self.px_gap)
                        oid = self.canvas.create_rectangle(
                            x0, y0, x0 + self.px_size, y0 + self.px_size,
                            fill=self.px_off,
                            outline="",
                        )
                        line_ids.append(oid)
                    char_grid.append(line_ids)
                row_cells.append(char_grid)
            self.pixels.append(row_cells)

        # Controles
        ctrl_frame = tk.Frame(self.root, bg="#16181d", padx=16, pady=10)
        ctrl_frame.pack(fill="x")

        btn_style = {
            "font": ("Consolas", 10, "bold"),
            "fg": "#ffffff",
            "bg": "#21262d",
            "activebackground": "#30363d",
            "padx": 10,
            "pady": 6,
        }

        self.btn_jump = tk.Button(ctrl_frame, text="PULAR / INICIAR [Espaço / ↑]", **btn_style)
        self.btn_jump.pack(side="left", padx=(0, 8))
        self.btn_jump.bind("<ButtonPress-1>", lambda e: self._set_btn(0x01, True))
        self.btn_jump.bind("<ButtonRelease-1>", lambda e: self._set_btn(0x01, False))

        self.btn_duck = tk.Button(ctrl_frame, text="ABAIXAR [↓]", **btn_style)
        self.btn_duck.pack(side="left", padx=(0, 8))
        self.btn_duck.bind("<ButtonPress-1>", lambda e: self._set_btn(0x02, True))
        self.btn_duck.bind("<ButtonRelease-1>", lambda e: self._set_btn(0x02, False))

        tk.Button(ctrl_frame, text="RESET Z80 [R]", command=self._reset_hw, **btn_style).pack(side="left", padx=(0, 8))
        self.btn_theme = tk.Button(ctrl_frame, text="LCD Verde Clássico", command=self._toggle_theme, **btn_style)
        self.btn_theme.pack(side="right")

        self.lbl_cpu = tk.Label(
            self.root,
            text="Z80 PC:0x0000  ROM:0B  BUZZER:OFF",
            font=("Consolas", 9),
            fg="#8b949e",
            bg="#16181d",
            pady=6,
        )
        self.lbl_cpu.pack()

    def _bind_keys(self) -> None:
        self.root.bind("<KeyPress-space>", lambda e: self._set_btn(0x01, True))
        self.root.bind("<KeyRelease-space>", lambda e: self._set_btn(0x01, False))
        self.root.bind("<KeyPress-Up>", lambda e: self._set_btn(0x01, True))
        self.root.bind("<KeyRelease-Up>", lambda e: self._set_btn(0x01, False))
        self.root.bind("<KeyPress-Down>", lambda e: self._set_btn(0x02, True))
        self.root.bind("<KeyRelease-Down>", lambda e: self._set_btn(0x02, False))
        self.root.bind("<KeyPress-r>", lambda e: self._reset_hw())
        self.root.bind("<KeyPress-R>", lambda e: self._reset_hw())

    def _set_btn(self, mask: int, pressed: bool) -> None:
        if pressed:
            self.hw.buttons |= mask
        else:
            self.hw.buttons &= ~mask

    def _reset_hw(self) -> None:
        self.hw.reset()

    def _toggle_theme(self) -> None:
        self.theme_idx = (self.theme_idx + 1) % len(self.themes)
        name, self.px_on, self.px_off, self.lcd_bg = self.themes[self.theme_idx]
        self.canvas.configure(bg=self.lcd_bg)
        self.btn_theme.config(text=name)

    def _tick(self) -> None:
        self.hw.run_frame()

        for row in range(LCD_ROWS):
            for col in range(LCD_COLS):
                bitmap = self.hw.lcd.get_cell_bitmap(row, col)
                for py in range(CHAR_H):
                    row_bits = bitmap[py]
                    for px in range(CHAR_W):
                        is_on = bool(row_bits & (1 << (4 - px)))
                        color = self.px_on if is_on else self.px_off
                        self.canvas.itemconfig(self.pixels[row][col][py][px], fill=color)

        state_names = {0: "AGUARDANDO", 1: "JOGANDO   ", 2: "GAME OVER "}
        state = self.hw.get_game_state()
        score = self.hw.get_full_score()
        self.lbl_status.config(
            text=f"ESTADO: {state_names.get(state, '???')}  |  PONTOS: {score:03d}",
            fg="#ff7b72" if state == 2 else "#7ee787",
        )

        buz = "ON ♪" if self.hw.buzzer_on else "OFF"
        self.lbl_cpu.config(
            text=f"Z80 PC:0x{self.hw.cpu.pc:04X}  SP:0x{self.hw.cpu.sp:04X}  ROM:{len(self.hw.rom)} bytes  BUZZER:{buz}"
        )

        self.root.after(60, self._tick)

    def run(self) -> None:
        self.root.mainloop()


def run_headless_test(asm_path: str) -> None:
    """Executa teste automatizado sem GUI validando o LCD 16x2 HD44780."""
    hw = DinoZ80Hardware(asm_path)
    print(f"[OK] Montagem Z80 concluída: {len(hw.rom)} bytes de ROM.")

    # 1. Frame inicial: STATE_WAIT, CGRAM carregada e "DINO Z80" + Dino na DDRAM
    hw.run_frame()
    assert hw.get_game_state() == 0, f"Esperado STATE_WAIT=0, obtido {hw.get_game_state()}"
    assert any(hw.lcd.cgram), "CGRAM do HD44780 não foi carregada!"
    assert hw.lcd.ddram[0x40 + 2] == 0, "Dino (slot 0) esperado na Linha 1, Coluna 2"
    print("[OK] HD44780 inicializado, CGRAM carregada e tela inicial exibida.")

    # 2. Pressiona Pular para iniciar
    hw.buttons = 0x01
    hw.run_frame()
    hw.buttons = 0x00
    assert hw.get_game_state() == 1, f"Esperado STATE_PLAY=1, obtido {hw.get_game_state()}"
    print("[OK] Jogo iniciado após botão Pular (STATE_PLAY = 1).")

    # 3. Avança sem pular até colidir com o cacto inicial
    for _ in range(150):
        hw.run_frame()
        if hw.get_game_state() == 2:
            break
    assert hw.get_game_state() == 2, "Esperado colisão -> STATE_GAMEOVER (2)"
    print(f"[OK] Colisão detectada no LCD! Pontuação final: {hw.get_full_score()}")

    # 4. Debounce + reinício
    hw.buttons = 0x00
    hw.run_frame()
    hw.buttons = 0x01
    hw.run_frame()
    hw.buttons = 0x00
    assert hw.get_game_state() == 1, f"Esperado reinício STATE_PLAY=1, obtido {hw.get_game_state()}"
    print("[OK] Reinício após Game Over funcionando.")

    # 5. Testa pulo (Dino sobe para Linha 0)
    hw.buttons = 0x01
    for _ in range(6):
        hw.run_frame()
    hw.buttons = 0x00
    dino_row = hw.cpu.mem[hw.symbols["DINO_ROW"]]
    assert dino_row == 0, f"Esperado DINO_ROW == 0 durante o pulo, obtido {dino_row}"
    print("[OK] Mecânica de pulo validada (Dino subiu para a Linha 0 do LCD).")


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulador Z80 - Jogo do Dinossauro (LCD 16x2)")
    parser.add_argument("--headless-test", action="store_true", help="Executa teste automatizado sem GUI")
    args = parser.parse_args()

    base_dir = os.path.dirname(os.path.abspath(__file__))
    asm_path = os.path.abspath(os.path.join(base_dir, "..", "z80", "dino_z80.asm"))

    if not os.path.exists(asm_path):
        print(f"Erro: arquivo não encontrado: {asm_path}", file=sys.stderr)
        sys.exit(1)

    if args.headless_test:
        run_headless_test(asm_path)
    else:
        hw = DinoZ80Hardware(asm_path)
        app = DinoLCDSimulatorApp(hw)
        app.run()


if __name__ == "__main__":
    main()
