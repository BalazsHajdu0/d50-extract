# 🎹 Roland D-50 PCM EPROM Hangminta Kinyerő

## Mi ez?
Python szkript ami egy Roland D-50 szintetizátor EPROM ROM dumpjából
kinyeri a PCM hangmintákat WAV és FLAC formátumban.

## Gyors indítás

### 1. Szerezd be a ROM .bin fájlt
Letölthető innen (ingyenes, legális archívum):
- **dbwbp.com**: https://dbwbp.com/index.php/9-misc/37-synth-eprom-dumps
- **archive.org**: Keress rá "EPROM Pack 90s Vintage Synths"
- **MAME romset**: `d50.zip`

Másold a .bin fájlt ebbe a mappába.

### 2. Futtasd a dekódert
```
python d50_decoder.py waverom.bin --analyze --flac
```

### 3. Ellenőrizd az eredményt
Nyisd meg az `output/` mappa WAV fájljait Audacity-ben!

## Használat

```
# Alapvető (mindent kipróbál):
python d50_decoder.py d50_wave.bin

# Elemzéssel + FLAC exporttal:
python d50_decoder.py d50_wave.bin --analyze --flac

# 2 chipből (IC18 + IC19):
python d50_decoder.py IC18.bin IC19.bin --interleaved --flac

# Egyedi sample rate:
python d50_decoder.py rom.bin --sample-rate 33375

# Csak Roland dekódolás:
python d50_decoder.py rom.bin --method roland --flac
```

## Dekódolási módszerek

| Módszer | Mikor használd |
|---------|---------------|
| `roland` | EPROM dump → bit reorder + log→lin konverzió |
| `linear-be` | Már dekódolt adat (big-endian, pl. VST-ből) |
| `linear-le` | Már dekódolt adat (little-endian) |
| `interleaved` | 2 ROM chip összefűzve (IC18=MSB, IC19=LSB) |
| `all` | Mind a 4 módszert kipróbálja (alapértelmezett) |

## Fájlok

```
d50-extract/
├── d50_decoder.py          ← A fő dekóder szkript
├── README.md               ← Ez a fájl
├── TRELLO_DOKUMENTACIO.md  ← Teljes Trello kártya tartalom
└── output/                 ← Ide kerülnek az eredmények (WAV/FLAC)
```

## Technikai háttér

A Roland D-50 PCM ROM-ok nem sima lineáris PCM-et tartalmaznak!
A kódolás 2 lépéses:

1. **Bit scrambling**: A 16 bitek nem standard sorrendben vannak
   - Eredeti: `15,14,13,12,11,10,09,08,07,06,05,04,03,02,01,00`
   - ROM-ban:  `15,06,14,13,12,11,10,09,08,05,04,03,02,01,00,07`

2. **Logaritmikus kódolás**: `sample = 2^((value-32767)/2048) × 32768`
   - Ez nagyobb dinamikatartományt biztosít 16 bitben
   - Hasonló az A-law / μ-law kompandáláshoz

## Követelmények
- Python 3.6+
- ffmpeg (opcionális, FLAC konverzióhoz) - https://ffmpeg.org/download.html
- Audacity (eredmények ellenőrzéséhez) - https://www.audacityteam.org/

## Alternatív módszer: Roland D-50 VST Plugin
Ha megvan a Roland Cloud D-50 VST plugin:
1. Töltsd le a `d50extract.exe`-t: https://sagagames.de/stuff/d50extract.exe
2. Tedd a plugin DLL mellé
3. Futtasd → kinyeri a DEKÓDOLT mintákat közvetlenül!
Ez a legmegbízhatóbb módszer (Roland saját dekódolása).
