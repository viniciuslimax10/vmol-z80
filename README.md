# Dino Z80 — Protótipo para Visor LCD 16x2

Protótipo do jogo do dinossauro escrito em **Assembly Z80** para rodar em um visor **LCD 16x2 (HD44780)**, acompanhado de um **simulador em Python** que compila e executa o próprio código Assembly.

---

## Arquivos do Projeto

```text
vmol-z80/
├── z80/
│   └── dino_z80.asm        # Código-fonte principal em Assembly Z80
├── simulador/
│   ├── z80_core.py         # Montador e emulador da CPU Z80 em Python
│   └── simulador_dino.py   # Simulador visual do LCD 16x2 e botões
└── README.md               # Este guia
```

---

## 1. Como Rodar o Simulador em Python

Você só precisa do **Python 3** instalado (não é preciso instalar nenhuma biblioteca extra).

Abra o terminal na pasta do projeto e execute:

```powershell
python simulador/simulador_dino.py
```

### Controles

| Tecla | Ação |
| :--- | :--- |
| `Espaço` ou `↑` | Pular / Iniciar / Reiniciar |
| `↓` | Abaixar |
| `R` | Resetar o processador Z80 |

### Teste Automático (sem janela gráfica)

Para verificar rapidamente se o Assembly está montando e rodando sem erros:

```powershell
python simulador/simulador_dino.py --headless-test
```

---

## 2. Como Compilar o Assembly para o Circuito Real (`.hex`)

1. Abra o site [ASM80](https://beta.asm80.com) (ou use `pasmo` / `sjasmplus`).
2. Carregue o arquivo `z80/dino_z80.asm`.
3. Clique em **Build / Assemble** para gerar o arquivo `.hex` (931 bytes).
4. Grave o `.hex` na memória **ROM (`0x0000`)** do seu circuito Z80 ou carregue no **SimulIDE / Proteus**.

---

## 3. Ligações de Hardware (Resumo)

| Porta Z80 | Direção | Função |
| :--- | :--- | :--- |
| `0x01` | Leitura (`IN`) | Botões: Bit 0 = Pular, Bit 1 = Abaixar |
| `0x02` | Escrita (`OUT`) | Comandos do LCD HD44780 (`RS = 0`) |
| `0x03` | Escrita (`OUT`) | Dados do LCD HD44780 (`RS = 1`) |
| `0x05` | Escrita (`OUT`) | Buzzer (Bit 0) |

> **Observação:** Em um Z80 físico (ex.: 4 MHz), ajuste o valor de `GAME_SPEED` no início do `z80/dino_z80.asm` para adequar a velocidade do jogo ao clock da sua placa.
