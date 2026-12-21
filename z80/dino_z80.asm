; ==============================================================================
; DINO Z80 - Jogo do Dinossauro para Visor LCD 16x2 (Controlador HD44780)
; Processador: Zilog Z80 (8 bits)
; Visor: LCD 16x2 alfanumérico com caracteres customizados (CGRAM 5x8 pixels)
; ==============================================================================
;
; ARQUITETURA DE HARDWARE E MAPA DE MEMÓRIA:
;   ROM: 0x0000 - 0x0FFF (Código do programa, sprites CGRAM e textos)
;   RAM: 0x8000 - 0x83FF (Buffer de tela 32 bytes, variáveis e Pilha/Stack)
;
;   CONEXÃO DO LCD 16x2 (Modo Paralelo 8 bits):
;     - Barramento de dados D0..D7 do Z80 ligado em D0..D7 do LCD
;     - Pino RS do LCD ligado no bit A0 de endereço (Comando = par, Dado = ímpar)
;     - Pino RW do LCD ligado ao GND (sempre escrita)
;     - Pino E (Enable) acionado pelo decodificador das portas 0x02 / 0x03
;
; PORTAS DE E/S (I/O PORTS):
;   PORT_INPUT    (0x01, Leitura): Botões de controle (nível lógico alto = 1)
;       Bit 0 (0x01) = Pular / Iniciar / Reiniciar
;       Bit 1 (0x02) = Abaixar (Duck)
;   PORT_LCD_CMD  (0x02, Escrita): Envia comandos ao HD44780 (RS = 0)
;   PORT_LCD_DATA (0x03, Escrita): Envia dados (DDRAM ou CGRAM) ao HD44780 (RS = 1)
;   PORT_BUZZER   (0x05, Escrita): Bit 0 aciona buzzer piezoelétrico (som)
; ==============================================================================

        ORG 0x0000              ; Vetor de Reset do Z80 inicia no endereço 0x0000

; ------------------------------------------------------------------------------
; CONSTANTES DE HARDWARE (Portas de E/S e Endereços de RAM)
; ------------------------------------------------------------------------------
PORT_INPUT      EQU 0x01        ; Porta de entrada dos botões
PORT_LCD_CMD    EQU 0x02        ; Porta de comando do LCD (RS = 0)
PORT_LCD_DATA   EQU 0x03        ; Porta de dados do LCD (RS = 1)
PORT_BUZZER     EQU 0x05        ; Porta de áudio (buzzer)

BTN_JUMP        EQU 0x01        ; Máscara do botão Pular (Bit 0)
BTN_DUCK        EQU 0x02        ; Máscara do botão Abaixar (Bit 1)

STACK_TOP       EQU 0x8400      ; Topo da pilha na RAM
LCD_BUF_ROW0    EQU 0x8000      ; Buffer em RAM da Linha 0 do LCD (16 caracteres)
LCD_BUF_ROW1    EQU 0x8010      ; Buffer em RAM da Linha 1 do LCD (16 caracteres)

; Códigos dos caracteres customizados gravados na CGRAM do HD44780 (slots 0..7)
CHAR_DINO_RUN1  EQU 0           ; Dinossauro correndo (perna esquerda)
CHAR_DINO_RUN2  EQU 1           ; Dinossauro correndo (perna direita)
CHAR_DINO_DUCK  EQU 2           ; Dinossauro abaixado
CHAR_CACTUS_SM  EQU 3           ; Cacto pequeno
CHAR_CACTUS_LG  EQU 4           ; Cacto grande
CHAR_PTERO_1    EQU 5           ; Pterodáctilo (asa cima)
CHAR_PTERO_2    EQU 6           ; Pterodáctilo (asa baixo)
CHAR_GROUND     EQU 7           ; Chão pontilhado do deserto

; ------------------------------------------------------------------------------
; VARIÁVEIS DO JOGO NA RAM (a partir de 0x8020)
; ------------------------------------------------------------------------------
GAME_STATE      EQU 0x8020      ; 0 = Aguardando, 1 = Jogando, 2 = Game Over
DINO_ROW        EQU 0x8021      ; Linha atual do Dino (1 = chão, 0 = pulando)
JUMP_TIMER      EQU 0x8022      ; Ticks restantes no ar (0 = no chão)
IS_DUCKING      EQU 0x8023      ; 1 = Abaixado, 0 = Em pé
ANIM_TICK       EQU 0x8024      ; Contador de animação (pernas e asas)

OBS1_X          EQU 0x8025      ; Coluna do Obstáculo 1 (0..15, 0xFF = inativo)
OBS1_TYPE       EQU 0x8026      ; Tipo: 0=Cacto P, 1=Cacto G, 2=Pterodáctilo
OBS2_X          EQU 0x8027      ; Coluna do Obstáculo 2 (0..15, 0xFF = inativo)
OBS2_TYPE       EQU 0x8028      ; Tipo do Obstáculo 2

SCORE_LO        EQU 0x8029      ; Pontuação (byte baixo)
SCORE_HI        EQU 0x802A      ; Pontuação (byte alto)
GAME_SPEED      EQU 0x802B      ; Divisor de velocidade (menor = mais rápido)
FRAME_DIV       EQU 0x802C      ; Contador de frames / trava de botão
RNG_SEED        EQU 0x802D      ; Semente do gerador pseudo-aleatório (LFSR)
BEEP_TIMER      EQU 0x802E      ; Temporizador do buzzer

; Estados do jogo
STATE_WAIT      EQU 0
STATE_PLAY      EQU 1
STATE_GAMEOVER  EQU 2

; Coluna fixa do Dinossauro no LCD 16x2
DINO_X          EQU 2

; ==============================================================================
; INICIALIZAÇÃO DO SISTEMA (RESET)
; ==============================================================================
START:
        DI                      ; Desabilita interrupções durante o setup
        LD SP, STACK_TOP        ; Inicializa Stack Pointer

        LD A, 0x5A              ; Semente inicial do RNG
        LD (RNG_SEED), A

        XOR A
        OUT (PORT_BUZZER), A    ; Garante buzzer desligado

        CALL LCD_INIT           ; Inicializa o controlador HD44780
        CALL LCD_LOAD_CGRAM     ; Carrega os 8 sprites 5x8 na CGRAM do LCD
        CALL INIT_IDLE          ; Prepara tela inicial

; ==============================================================================
; LOOP PRINCIPAL DO JOGO (MAIN LOOP)
; ==============================================================================
MAIN_LOOP:
        CALL NEXT_RNG           ; Mantém RNG variando com o tempo

        LD A, (GAME_STATE)
        CP STATE_WAIT
        JR Z, HANDLE_WAIT
        CP STATE_PLAY
        JR Z, HANDLE_PLAY
        JP HANDLE_GAMEOVER

; ------------------------------------------------------------------------------
; ESTADO 0: AGUARDANDO INÍCIO ("DINO Z80" na Linha 0, Dino no chão na Linha 1)
; ------------------------------------------------------------------------------
HANDLE_WAIT:
        CALL CLEAR_LCD_BUF
        CALL DRAW_GROUND_BUF

        ; Escreve "DINO Z80" na Linha 0 (a partir da coluna 4)
        LD HL, STR_TITLE
        LD DE, LCD_BUF_ROW0 + 4
        LD B, 8
        CALL COPY_STR

        ; Desenha o Dino parado na Linha 1, coluna DINO_X
        LD A, CHAR_DINO_RUN1
        LD (LCD_BUF_ROW1 + DINO_X), A

        CALL LCD_FLUSH_SCREEN   ; Envia os 32 caracteres para o LCD 16x2

        IN A, (PORT_INPUT)
        AND BTN_JUMP
        JR Z, MAIN_LOOP         ; Aguarda pressionar Pular

        CALL START_NEW_GAME
        JP MAIN_LOOP

; ------------------------------------------------------------------------------
; ESTADO 2: GAME OVER
; ------------------------------------------------------------------------------
HANDLE_GAMEOVER:
        CALL LCD_FLUSH_SCREEN
        CALL UPDATE_BUZZER

        ; Exige soltar o botão Pular antes de aceitar novo clique para reiniciar
        IN A, (PORT_INPUT)
        AND BTN_JUMP
        LD B, A
        LD A, (FRAME_DIV)
        OR A
        JR Z, GO_WAIT_PRESS

        LD A, B
        OR A
        JP NZ, MAIN_LOOP        ; Ainda segurando o botão
        XOR A
        LD (FRAME_DIV), A       ; Botão foi solto
        JP MAIN_LOOP

GO_WAIT_PRESS:
        LD A, B
        OR A
        JP Z, MAIN_LOOP
        CALL START_NEW_GAME
        JP MAIN_LOOP

; ------------------------------------------------------------------------------
; ESTADO 1: JOGANDO
; ------------------------------------------------------------------------------
HANDLE_PLAY:
        ; Controla a velocidade do jogo com FRAME_DIV
        LD HL, FRAME_DIV
        INC (HL)
        LD A, (GAME_SPEED)
        CP (HL)
        JR NC, RENDER_ONLY

        XOR A
        LD (FRAME_DIV), A

        ; Atualiza física, obstáculos e placar
        CALL UPDATE_INPUT
        CALL UPDATE_JUMP
        CALL UPDATE_OBSTACLES
        CALL UPDATE_SCORE

        LD HL, ANIM_TICK
        INC (HL)

RENDER_ONLY:
        CALL CLEAR_LCD_BUF
        CALL DRAW_GROUND_BUF
        CALL DRAW_SCORE_BUF
        CALL DRAW_OBSTACLES_BUF
        CALL DRAW_DINO_BUF
        CALL CHECK_COLLISION

        CALL LCD_FLUSH_SCREEN
        CALL UPDATE_BUZZER
        JP MAIN_LOOP

; ==============================================================================
; INICIALIZAÇÃO E CONTROLE DE ESTADO
; ==============================================================================
INIT_IDLE:
        LD A, STATE_WAIT
        LD (GAME_STATE), A
        LD A, 1                 ; Dino começa na Linha 1 (chão)
        LD (DINO_ROW), A
        XOR A
        LD (JUMP_TIMER), A
        LD (IS_DUCKING), A
        LD (ANIM_TICK), A
        LD (SCORE_LO), A
        LD (SCORE_HI), A
        LD (BEEP_TIMER), A
        LD A, 0xFF
        LD (OBS1_X), A
        LD (OBS2_X), A
        RET

START_NEW_GAME:
        CALL INIT_IDLE
        LD A, STATE_PLAY
        LD (GAME_STATE), A
        LD A, 5                 ; Velocidade inicial
        LD (GAME_SPEED), A
        XOR A
        LD (FRAME_DIV), A

        ; Primeiro cacto nasce na borda direita do LCD (coluna 15)
        LD A, 15
        LD (OBS1_X), A
        XOR A                   ; Cacto pequeno
        LD (OBS1_TYPE), A

        LD A, 4
        CALL TRIGGER_BEEP
        RET

TRIGGER_GAMEOVER:
        LD A, STATE_GAMEOVER
        LD (GAME_STATE), A
        LD A, 1
        LD (FRAME_DIV), A       ; Trava reinício até soltar o botão

        ; Escreve "GAME OVER" na Linha 0 do buffer
        LD HL, STR_GAMEOVER
        LD DE, LCD_BUF_ROW0 + 1
        LD B, 9
        CALL COPY_STR

        LD A, 15
        CALL TRIGGER_BEEP
        RET

; ==============================================================================
; ENTRADA E FÍSICA DO PULO
; ==============================================================================
UPDATE_INPUT:
        IN A, (PORT_INPUT)
        LD B, A

        XOR A
        LD (IS_DUCKING), A
        LD A, (JUMP_TIMER)
        OR A
        JR NZ, CHK_JUMP         ; No ar não abaixa

        LD A, B
        AND BTN_DUCK
        JR Z, CHK_JUMP
        LD A, 1
        LD (IS_DUCKING), A
        RET

CHK_JUMP:
        LD A, (JUMP_TIMER)
        OR A
        RET NZ                  ; Já está pulando

        LD A, B
        AND BTN_JUMP
        RET Z

        ; Inicia pulo: sobe para Linha 0 durante 4 ticks lógicos
        XOR A
        LD (DINO_ROW), A        ; Linha 0 (topo)
        LD A, 4
        LD (JUMP_TIMER), A
        LD A, 3
        CALL TRIGGER_BEEP
        RET

UPDATE_JUMP:
        LD A, (JUMP_TIMER)
        OR A
        RET Z
        DEC A
        LD (JUMP_TIMER), A
        RET NZ
        ; Acabou o tempo no ar -> volta para a Linha 1 (chão)
        LD A, 1
        LD (DINO_ROW), A
        RET

; ==============================================================================
; OBSTÁCULOS E GERADOR ALEATÓRIO
; ==============================================================================
UPDATE_OBSTACLES:
        ; --- Obstáculo 1 ---
        LD A, (OBS1_X)
        CP 0xFF
        JR Z, SPAWN_OBS1_CHK
        OR A
        JR Z, DESPAWN_OBS1
        DEC A
        LD (OBS1_X), A
        JR UPD_OBS2

DESPAWN_OBS1:
        LD A, 0xFF
        LD (OBS1_X), A
        JR UPD_OBS2

SPAWN_OBS1_CHK:
        LD A, (OBS2_X)
        CP 0xFF
        JR Z, DO_SPAWN_OBS1
        CP 10                   ; Garante espaço mínimo de 6 colunas entre obstáculos
        JR NC, UPD_OBS2

DO_SPAWN_OBS1:
        CALL NEXT_RNG
        AND 0x03
        CP 2
        JR NC, UPD_OBS2
        LD A, 15
        LD (OBS1_X), A
        CALL PICK_OBS_TYPE
        LD (OBS1_TYPE), A

        ; --- Obstáculo 2 ---
UPD_OBS2:
        LD A, (OBS2_X)
        CP 0xFF
        JR Z, SPAWN_OBS2_CHK
        OR A
        JR Z, DESPAWN_OBS2
        DEC A
        LD (OBS2_X), A
        RET

DESPAWN_OBS2:
        LD A, 0xFF
        LD (OBS2_X), A
        RET

SPAWN_OBS2_CHK:
        LD A, (OBS1_X)
        CP 0xFF
        JR Z, DO_SPAWN_OBS2
        CP 10
        RET NC

DO_SPAWN_OBS2:
        CALL NEXT_RNG
        AND 0x03
        CP 1
        RET NZ
        LD A, 15
        LD (OBS2_X), A
        CALL PICK_OBS_TYPE
        LD (OBS2_TYPE), A
        RET

; Escolhe tipo: 0=Cacto P, 1=Cacto G, 2=Pterodáctilo (se score >= 10)
PICK_OBS_TYPE:
        CALL NEXT_RNG
        AND 0x03
        CP 3
        JR NZ, CHK_PTERO
        XOR A                   ; Mapeia 3 -> 0 (cacto pequeno)
CHK_PTERO:
        CP 2
        RET NZ
        LD A, (SCORE_HI)
        OR A
        JR NZ, RET_PTERO
        LD A, (SCORE_LO)
        CP 10
        JR NC, RET_PTERO
        LD A, 1                 ; Antes de 10 pontos, usa cacto grande
        RET
RET_PTERO:
        LD A, 2
        RET

; ==============================================================================
; PONTUAÇÃO E VELOCIDADE
; ==============================================================================
UPDATE_SCORE:
        LD HL, SCORE_LO
        INC (HL)
        LD A, (HL)
        OR A
        JR NZ, CHK_SPD
        LD HL, SCORE_HI
        INC (HL)
CHK_SPD:
        AND 0x1F                ; A cada 32 pontos acelera até o limite 2
        RET NZ
        LD A, (GAME_SPEED)
        CP 3
        RET C
        DEC A
        LD (GAME_SPEED), A
        RET

; ==============================================================================
; DESENHO NO BUFFER DO LCD (32 BYTES EM RAM) E COLISÃO
; ==============================================================================

; Preenche as 2 linhas do buffer com espaço (' ')
CLEAR_LCD_BUF:
        LD HL, LCD_BUF_ROW0
        LD B, 32
        LD A, 0x20              ; Espaço ASCII
CLR_L:
        LD (HL), A
        INC HL
        DJNZ CLR_L
        RET

; Preenche a Linha 1 com o caractere customizado de chão (CHAR_GROUND = 7)
DRAW_GROUND_BUF:
        LD HL, LCD_BUF_ROW1
        LD B, 16
        LD A, CHAR_GROUND
GRD_L:
        LD (HL), A
        INC HL
        DJNZ GRD_L
        RET

; Escreve a pontuação (000..999) no canto superior direito (cols 12..15 da Linha 0)
DRAW_SCORE_BUF:
        LD A, (SCORE_LO)
        LD H, 0
        ; Calcula centenas, dezenas e unidades simples (até 255 no byte baixo)
        LD B, 0                 ; B = centenas
DIV_100:
        CP 100
        JR C, DONE_100
        SUB 100
        INC B
        JR DIV_100
DONE_100:
        LD C, 0                 ; C = dezenas
DIV_10:
        CP 10
        JR C, DONE_10
        SUB 10
        INC C
        JR DIV_10
DONE_10:
        ; A = unidades
        ADD A, 0x30             ; Converte para ASCII '0'..'9'
        LD (LCD_BUF_ROW0 + 15), A
        LD A, C
        ADD A, 0x30
        LD (LCD_BUF_ROW0 + 14), A
        LD A, B
        ADD A, 0x30
        LD (LCD_BUF_ROW0 + 13), A
        RET

; Desenha Obstáculo 1 e 2 no buffer
DRAW_OBSTACLES_BUF:
        LD A, (OBS1_X)
        CP 0xFF
        JR Z, DRW_OBS2
        LD B, A
        LD A, (OBS1_TYPE)
        CALL PLOT_OBS
DRW_OBS2:
        LD A, (OBS2_X)
        CP 0xFF
        RET Z
        LD B, A
        LD A, (OBS2_TYPE)
        CALL PLOT_OBS
        RET

; Coloca obstáculo tipo A na coluna B (0..15)
PLOT_OBS:
        CP 2
        JR Z, PLOT_PTERO

        ; Cacto (Linha 1): tipo 0 = CHAR_CACTUS_SM (3), tipo 1 = CHAR_CACTUS_LG (4)
        ADD A, CHAR_CACTUS_SM
        LD HL, LCD_BUF_ROW1
        LD E, B
        LD D, 0
        ADD HL, DE
        LD (HL), A
        RET

PLOT_PTERO:
        ; Pterodáctilo voa na Linha 0 (acima do Dino quando está no chão)
        LD A, (ANIM_TICK)
        AND 0x01
        ADD A, CHAR_PTERO_1
        LD HL, LCD_BUF_ROW0
        LD E, B
        LD D, 0
        ADD HL, DE
        LD (HL), A
        RET

; Desenha o Dinossauro na coluna DINO_X (Linha 0 se pulando, Linha 1 se no chão)
DRAW_DINO_BUF:
        LD A, (IS_DUCKING)
        OR A
        JR Z, DINO_NOT_DUCK
        LD A, CHAR_DINO_DUCK
        JR PUT_DINO_CHAR
DINO_NOT_DUCK:
        LD A, (ANIM_TICK)
        AND 0x01
        ADD A, CHAR_DINO_RUN1   ; Alterna entre CHAR_DINO_RUN1 (0) e RUN2 (1)
PUT_DINO_CHAR:
        LD B, A                 ; B = caractere do Dino
        LD A, (DINO_ROW)
        OR A
        JR Z, DINO_ON_ROW0
        LD A, B
        LD (LCD_BUF_ROW1 + DINO_X), A
        RET
DINO_ON_ROW0:
        LD A, B
        LD (LCD_BUF_ROW0 + DINO_X), A
        RET

; Verifica colisão do Dino (em DINO_X, DINO_ROW) com Obstáculo 1 ou 2
CHECK_COLLISION:
        LD A, (OBS1_X)
        CP DINO_X
        JR NZ, CHK_OBS2_COL
        LD A, (OBS1_TYPE)
        CALL CHECK_ONE_COL
        RET Z                   ; Já deu Game Over

CHK_OBS2_COL:
        LD A, (OBS2_X)
        CP DINO_X
        RET NZ
        LD A, (OBS2_TYPE)
        CALL CHECK_ONE_COL
        RET

; Testa se o obstáculo tipo A colide com DINO_ROW
CHECK_ONE_COL:
        CP 2
        JR Z, COL_PTERO
        ; Cacto está na Linha 1: colide se DINO_ROW == 1
        LD A, (DINO_ROW)
        CP 1
        RET NZ
        CALL TRIGGER_GAMEOVER
        XOR A                   ; Z = 1 indica colisão
        RET
COL_PTERO:
        ; Pterodáctilo está na Linha 0: colide se DINO_ROW == 0
        LD A, (DINO_ROW)
        OR A
        RET NZ
        CALL TRIGGER_GAMEOVER
        XOR A
        RET

; Copia B bytes de (HL) para (DE)
COPY_STR:
        LD A, (HL)
        LD (DE), A
        INC HL
        INC DE
        DJNZ COPY_STR
        RET

; ==============================================================================
; DRIVER DO VISOR LCD 16x2 (HD44780 - MODO 8 BITS)
; ==============================================================================

; Envia comando (registrador A) para o HD44780 e aguarda pequeno tempo
LCD_CMD:
        OUT (PORT_LCD_CMD), A
        CALL LCD_DELAY
        RET

; Envia dado (registrador A) para o HD44780
LCD_DATA:
        OUT (PORT_LCD_DATA), A
        CALL LCD_DELAY
        RET

; Inicializa o LCD 16x2 conforme datasheet do HD44780
LCD_INIT:
        LD A, 0x38              ; Function Set: 8 bits, 2 linhas, fonte 5x8
        CALL LCD_CMD
        LD A, 0x0C              ; Display ON, Cursor OFF, Blink OFF
        CALL LCD_CMD
        LD A, 0x06              ; Entry Mode: incrementa cursor para a direita
        CALL LCD_CMD
        LD A, 0x01              ; Clear Display
        CALL LCD_CMD
        RET

; Grava os 8 caracteres customizados (64 bytes) na CGRAM do HD44780
LCD_LOAD_CGRAM:
        LD A, 0x40              ; Endereço inicial da CGRAM (0x40)
        CALL LCD_CMD
        LD HL, CGRAM_SPRITES
        LD B, 64                ; 8 caracteres x 8 linhas = 64 bytes
CGRAM_LOOP:
        LD A, (HL)
        CALL LCD_DATA
        INC HL
        DJNZ CGRAM_LOOP
        RET

; Atualiza as 2 linhas completas (32 caracteres) da DDRAM do LCD
LCD_FLUSH_SCREEN:
        LD A, 0x80              ; Cursor na Linha 0, Coluna 0 (0x80)
        CALL LCD_CMD
        LD HL, LCD_BUF_ROW0
        LD B, 16
FLUSH_R0:
        LD A, (HL)
        CALL LCD_DATA
        INC HL
        DJNZ FLUSH_R0

        LD A, 0xC0              ; Cursor na Linha 1, Coluna 0 (0xC0)
        CALL LCD_CMD
        LD HL, LCD_BUF_ROW1
        LD B, 16
FLUSH_R1:
        LD A, (HL)
        CALL LCD_DATA
        INC HL
        DJNZ FLUSH_R1
        RET

; Pequeno atraso para respeitar o tempo de execução do HD44780 (~40 us)
LCD_DELAY:
        PUSH BC
        LD B, 4
DLY_L:
        DJNZ DLY_L
        POP BC
        RET

; ==============================================================================
; BUZZER E GERADOR ALEATÓRIO (LFSR)
; ==============================================================================
TRIGGER_BEEP:
        LD (BEEP_TIMER), A
        LD A, 1
        OUT (PORT_BUZZER), A
        RET

UPDATE_BUZZER:
        LD A, (BEEP_TIMER)
        OR A
        RET Z
        DEC A
        LD (BEEP_TIMER), A
        RET NZ
        XOR A
        OUT (PORT_BUZZER), A
        RET

NEXT_RNG:
        LD A, (RNG_SEED)
        OR A
        JR NZ, RNG_STEP
        LD A, 0x5A
RNG_STEP:
        SRL A
        JR NC, RNG_SAVE
        XOR 0xB8
RNG_SAVE:
        LD (RNG_SEED), A
        RET

; ==============================================================================
; TABELA DE SPRITES CGRAM 5x8 (8 CARACTERES x 8 BYTES = 64 BYTES)
; Cada byte usa os 5 bits menos significativos (bit 4 = esquerda, bit 0 = direita)
; ==============================================================================
CGRAM_SPRITES:
        ; Slot 0: Dinossauro correndo (passo 1)
        DB 0x07, 0x05, 0x07, 0x17, 0x1F, 0x0E, 0x0A, 0x08
        ; Slot 1: Dinossauro correndo (passo 2)
        DB 0x07, 0x05, 0x07, 0x17, 0x1F, 0x0E, 0x0A, 0x02
        ; Slot 2: Dinossauro abaixado
        DB 0x00, 0x00, 0x00, 0x07, 0x1F, 0x1E, 0x0A, 0x08
        ; Slot 3: Cacto pequeno
        DB 0x00, 0x00, 0x04, 0x14, 0x15, 0x1D, 0x07, 0x04
        ; Slot 4: Cacto grande
        DB 0x04, 0x05, 0x15, 0x15, 0x1D, 0x07, 0x04, 0x04
        ; Slot 5: Pterodáctilo (asa cima)
        DB 0x04, 0x0C, 0x1E, 0x0F, 0x04, 0x00, 0x00, 0x00
        ; Slot 6: Pterodáctilo (asa baixo)
        DB 0x00, 0x04, 0x1E, 0x0F, 0x0C, 0x04, 0x00, 0x00
        ; Slot 7: Chão pontilhado do deserto (linha inferior)
        DB 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x15

; Textos exibidos no LCD (ASCII puro)
STR_TITLE:
        DB 0x44, 0x49, 0x4E, 0x4F, 0x20, 0x5A, 0x38, 0x30 ; "DINO Z80"
STR_GAMEOVER:
        DB 0x47, 0x41, 0x4D, 0x45, 0x20, 0x4F, 0x56, 0x45, 0x52 ; "GAME OVER"
