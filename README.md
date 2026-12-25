# Galaxian C64 (Ibrido BASIC V2 + Linguaggio Macchina 6502)

Sparatutto stile **Galaxian** per Commodore 64, colorato e fluido a **50 fps (PAL)**.  
La logica di alto livello (caricamento, schermata titoli, flusso ondate, bonus fine ondata, Game Over) è scritta in **BASIC V2**, mentre movimento, formazione aliena pre-shiftata, 4 pattern di picchiata, Bonus UFO, sprite hardware, starfield parallattico, collisioni, punteggio BCD e **musica/effetti SID** girano in **linguaggio macchina 6502**.

---

## File nel progetto

- **`galaxian.prg`** — File eseguibile pronto da avviare su **VICE 3.96** (PAL) o Commodore 64 reale.
- **`galaxian.bas`** — Listato testuale BASIC V2 leggibile (con i blocchi `DATA` esadecimali del codice 6502, degli sprite e dei caratteri).
- **`build_galaxian.py`** — Script Python che assembla il 6502, genera le bitmap grafiche e tokenizza automaticamente `galaxian.prg` e `galaxian.bas`.

---

## Come avviare in VICE 3.96

1. Apri **VICE 3.96** (`x64sc.exe`, modalità **PAL**).
2. Trascina **`galaxian.prg`** nella finestra dell'emulatore (oppure usa **`File → Autostart disk/tape image…`**).
3. Attendi pochi secondi il caricamento del motore 6502.
4. Nella schermata titoli (con musica in loop) premi **`SPAZIO`** oppure **Fuoco (Joystick Porta 2)** per iniziare!

---

## Controlli

| Azione | Tastiera | Joystick |
|---|---|---|
| Muovi a sinistra | **`Z`** | **Sinistra (Porta 2)** |
| Muovi a destra | **`X`** | **Destra (Porta 2)** |
| Spara | **`SPAZIO`** | **Fuoco (Porta 2)** |
| Esci al BASIC | **`RUN/STOP`** | — |

I tasti vengono letti direttamente dalla matrice CIA#1 (`$DC00`/`$DC01`), quindi movimento e sparo funzionano **simultaneamente**. Il Joystick Porta 2 è sempre attivo in parallelo.

---

## Caratteristiche di gioco

- **Formazione classica da 36 alieni** su 5 file colorate (Flagship gialle, Red Guard rosse, Purple viola, Cyan e Green Drone) con movimento fluido a passi di 2 pixel e ali animate.
- **4 pattern di picchiata distinti**:
  1. **Sine Arc**: uscita laterale e picchiata sinuosa con leggero inseguimento.
  2. **Loop-de-Loop**: spirale/giro della morte in aria prima dell'affondo (preferito dalle Flagship).
  3. **Zig-Zag**: discesa aggressiva a scatti diagonali rapidi.
  4. **Kamikaze Swoop**: puntamento diretto veloce verso l'astronave (con blocco traiettoria in basso per permettere la schivata).
- **Bonus Mystery Ship (UFO lampeggiante)**: attraversa periodicamente la zona centrale con colori cangianti — abbattilo per **`+500` punti** e arpeggio celebrativo!
- **Bonus fine ondata**: `+200` (ondata 1), `+400` (2), `+600` (3), `+800` (4), `+1000` (ondata 5+).
- **Musica & SFX SID a 3 voci (frequenze PAL esatte)**:
  - Tema musicale in loop nella schermata titoli.
  - Fanfara di inizio ondata.
  - Linea di basso dinamica durante il gioco che **accelera** man mano che calano gli alieni.
  - Jingle vittoria ondata, sting Game Over, arpeggio Bonus UFO, laser, esplosioni e fischio di picchiata.
- **Punteggio e Hi-Score a 6 cifre in BCD**:
  - Flagship: `150` (formazione) / `300` (picchiata)
  - Red Guard: `50` / `100`
  - Purple: `40` / `80`
  - Cyan / Green Drone: `30` / `60`
  - Bonus UFO: `500`
- **Vite extra**: prima a `3.000` punti, poi ogni `+5.000` punti (fino a 5 vite).

---

## Mappa della Memoria

| Indirizzo | Contenuto |
|---|---|
| `$0801 – $5191` | Programma BASIC V2 + `DATA` esadecimali (`3.693` byte liberi prima di `$6000`) |
| `$6000 – $67FF` | Charset personalizzato (`$D018 = $B8`; Bank 1 VIC-II) |
| `$6800 – $6BFF` | 16 sprite hardware (`64` byte ciascuno, puntatori `160..175`; include Bonus UFO) |
| `$6C00 – $6FFF` | Schermo RAM (`$0288 = $6C`, così `PRINT` del BASIC funziona nativamente) |
| `$8000 – $989C` | Motore in linguaggio macchina 6502 (`6.300` byte) |
| `$9E00 – $9E1F` | Mailbox condivisa BASIC ↔ ML |
| `$9F00 – $9FFF` | Variabili runtime ML |

### Punti di ingresso `SYS`

- `SYS 32768` (`$8000`): inizializza charset, pre-shift alieni, VIC-II Bank 1 e SID
- `SYS 32771` (`$8003`): prepara una nuova ondata (ripristina sempre `$D418 = $0F`)
- `SYS 32774` (`$8006`): fanfara inizio + loop 50 fps + jingle fine ondata / Game Over
- `SYS 32777` (`$8009`): attesa pressione `SPAZIO` / Fuoco (con stelle e musica titoli opzionale)
- `SYS 32780` (`$800C`): aggiorna HUD (`SCORE`, `HI-SCORE`, `WAVE`, vite e bandierine)
- `SYS 32783` (`$800F`): assegna il bonus fine ondata (`+200..+1000` BCD)

---

## Come ricompilare

```powershell
python build_galaxian.py
```

---

## Licenza

Distribuito con licenza **MIT** — vedi [LICENSE](LICENSE).
