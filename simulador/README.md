# Dino Z80 — Jogo do Dinossauro em Assembly Z80 para Visor LCD 16×2 (HD44780)

Protótipo do jogo do dinossauro (estilo Google Chrome) escrito em **Assembly para processador Zilog Z80**, projetado para rodar em um **visor LCD 16×2 (controlador HD44780)** usando **caracteres customizados 5×8 na CGRAM**, acompanhado de um **simulador em Python** que compila e executa o código Z80 real.

---

## Estrutura do Projeto

- `z80/dino_z80.asm` — Código-fonte completo em Assembly Z80 para o controlador HD44780 (931 bytes de ROM).
- `simulador/z80_core.py` — Montador (assembler de 2 passagens) e emulador de CPU Z80 em Python puro.
- `simulador/simulador_dino.py` — Simulador visual em Tkinter que emula o LCD 16×2 HD44780 (DDRAM + CGRAM 5×8), botões, buzzer e CPU Z80.

---

## Arquitetura do Circuito Z80 + LCD 16×2

### Mapa de Memória
| Faixa | Tamanho | Uso |
| :--- | :--- | :--- |
| `0x0000 - 0x0FFF` | 4 KB (ROM/EPROM) | Código do programa (`dino_z80.asm`), sprites CGRAM e textos |
| `0x8000 - 0x800F` | 16 bytes (RAM) | Buffer da Linha 0 do LCD (`LCD_BUF_ROW0`) |
| `0x8010 - 0x801F` | 16 bytes (RAM) | Buffer da Linha 1 do LCD (`LCD_BUF_ROW1`) |
| `0x8020 - 0x802E` | 15 bytes (RAM) | Variáveis de estado (pulo, obstáculos, placar, velocidade, RNG) |
| `0x83FF` (topo `0x8400`) | RAM | Pilha (`SP`) do processador Z80 |

### Portas de Entrada/Saída (I/O Ports)
| Porta | Direção | Função |
| :--- | :--- | :--- |
| `0x01` (`PORT_INPUT`) | Leitura (`IN`) | Botões: Bit 0 = Pular/Iniciar, Bit 1 = Abaixar |
| `0x02` (`PORT_LCD_CMD`) | Escrita (`OUT`) | Envia comandos ao HD44780 (`RS = 0`, `RW = 0`) |
| `0x03` (`PORT_LCD_DATA`) | Escrita (`OUT`) | Envia dados de caractere ou CGRAM ao HD44780 (`RS = 1`, `RW = 0`) |
| `0x05` (`PORT_BUZZER`) | Escrita (`OUT`) | Bit 0 aciona o buzzer piezoelétrico |

### Sprites na CGRAM do HD44780 (Slots `0..7`)
- `0` e `1`: Dinossauro correndo (animação alternada das pernas)
- `2`: Dinossauro abaixado
- `3` e `4`: Cacto pequeno e Cacto grande
- `5` e `6`: Pterodáctilo (batida de asas na Linha 0)
- `7`: Chão pontilhado do deserto

---

## Como Executar o Simulador em Python

```powershell
python simulador/simulador_dino.py
```

### Controles no Simulador
- **Espaço** ou **Seta para Cima (`↑`)**: Pular / Iniciar / Reiniciar após Game Over
- **Seta para Baixo (`↓`)**: Abaixar
- **`R`**: Resetar o processador Z80
- Botão **LCD Verde Clássico / LCD Azul**: alterna entre as cores reais de módulos LCD 16×2

### Teste Automatizado (Headless)
```powershell
python simulador/simulador_dino.py --headless-test
```
