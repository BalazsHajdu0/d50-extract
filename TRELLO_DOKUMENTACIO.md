# 🎹 Roland D-50 PCM EPROM Hangminta Kinyerés
# Trello Dokumentáció / Munkafolyamat

---

## ═══════════════════════════════════════
## 📋 LISTA 1: KUTATÁS
## ═══════════════════════════════════════

### KÁRTYA 1: "Mi az a Roland D-50 és mi van az EPROM-jaiban?"

A Roland D-50 (1987) egy legendás LA (Linear Arithmetic) szintetizátor.
A hangja két forrásból áll össze:
- **PCM minták** (EPROM chipeken): rövid attack tranziensek + loopolt hullámformák
- **Szintetizált hullámformák**: fűrészfog és négyszögjel (ezeket a chip számítja)

A PCM EPROM tartalom:
- 2 db TC532000 chip (256K × 8 bit) = **512 KB összesen**
- ~100 db waveform:
  - 47 akusztikus attack tranziensek (fuvola chiff, vonós bow, trombita)
  - 29 spektrális/szintetikus loopok
  - 23 normál loopok (pl. orgona drawbar hangok, harangok)
  - + saw/square hullámformák
- Sample rate: ~32 kHz (a Roland VST pluginban ~33375 Hz-nek mérhető)

**Fontos:** A ROM NEM sima lineáris PCM! Scrambled (kevert bitek) + logaritmikus kódolás!

**Források:**
- Gearspace fórum (D50 attack samples topic)
- VOGONS fórum (Decoding Roland PCM ROMs)
- VintageSynth fórum (Raw D-50 waveforms - Saga Musix)
- Edward d-tech (dtech.lv) - ő fizikailag kiforrasztotta és kidumpolta a chipeket
- SynthMania (D-50 PCM wave lista nevekkel)

---

### KÁRTYA 2: "Honnan szerezhető be a bináris ROM dump?"

**Lehetőségek:**
1. **MAME romset** → `d50.zip` tartalmazza a wave ROM-okat (IC18, IC19 chipek)
2. **dbwbp.com** → Legnagyobb szintetizátor EPROM archívum (ingyenes)
3. **alexanderpeppe.com** → EPROM BIN gyűjtemény
4. **archive.org** → "EPROM Pack 90s Vintage Synths" gyűjtemény (dbwbp tükör)
5. **Roland D-50 VST plugin** → A DLL-ben benne vannak a DEKÓDOLT minták!
   - Saga Musix írt rá egy extractor toolt: sagagames.de/stuff/d50extract.exe
   - Ez a legegyszerűbb út ha megvan a plugin

**A .bin fájlok méretei amiket keresünk:**
- 2 × 256 KB (0x40000 byte) = wave ROM chipek (kódolt formátum)
- VAGY 1 × 512 KB = összefűzött verzió
- A MAME-ban: roland_r15179970 (IC18) és roland_r15179971 (IC19) jelölésűek

---

### KÁRTYA 3: "Milyen kódolást használ a Roland D-50 PCM ROM?"

A Roland egy egyedi **scrambled logaritmikus** kódolást használ:

**1. lépés: Big-endian olvasás**
- 2 byte-ot olvasunk → 16-bit szó (MSB first)

**2. lépés: Bit reordering (bit keverés)**
A bitek NEM a szokásos sorrendben vannak! Át kell rendezni:
```
Eredeti pozíció:  15  14  13  12  11  10  09  08  07  06  05  04  03  02  01  00
Cél pozíció:      15  06  14  13  12  11  10  09  08  05  04  03  02  01  00  07
```
Vagyis: bit 15 marad, bit 6 → pozíció 14-re, bit 14-08 → pozíció 13-07-re, stb.

Kód:
```python
ordered = raw & 0x8000            # bit 15 marad
ordered |= (raw << 8) & 0x4000   # bit 6 → 14
ordered |= (raw >> 1) & 0x3F80   # bit 14-08 → 13-07
ordered |= (raw << 1) & 0x007E   # bit 5-0 → 6-1 (kiv. 07)
```

**3. lépés: Logaritmikus → Lineáris konverzió**
```python
mantissa = ordered & 0x7FFF  # alsó 15 bit
sign = -1 if (ordered & 0x8000) else 1
linear = 2^((mantissa - 32767) / 2048) * 32768 * sign
```

Ez egy **logaritmikus kompandálás** – hasonló az A-law/μ-law-hoz, de Roland-specifikus.

**Forrás:** VOGONS fórum "Decoding Roland PCM ROMs" topic, clearcase user (2020)
A kód ~-70 dB-es eltéréssel közelíti a Roland VST-ben lévő dekódolt mintákat.

---

## ═══════════════════════════════════════
## 📋 LISTA 2: MEGVALÓSÍTÁS
## ═══════════════════════════════════════

### KÁRTYA 4: "Python dekóder szkript elkészítése"

Létrehoztuk a `d50_decoder.py` szkriptet ami:
1. Beolvassa a nyers .bin ROM fájl(oka)t
2. Elvégzi a bit reordering-et
3. Logaritmikus → lineáris konvertálás
4. WAV fájlba menti (16-bit, 32000 Hz)
5. ffmpeg-gel FLAC-ba konvertálja

**Futtatás:** `python d50_decoder.py <input.bin>`

Kétféle módban működik:
- **Teljes ROM dump mód:** Az egész binárist egyetlen WAV/FLAC-ká alakítja
- **Egyedi waveform mód:** Ha van waveform tábla, egyenként exportálja

---

### KÁRTYA 5: "D-50 Waveform lista (PCM nevek)"

A D-50 ~100 PCM waveformot tartalmaz, néhány híres:
- PCM 01-47: Akusztikus tranziensek (Piano, Flute Chiff, Brass Swell, Bow, Nylon Pick...)
- PCM 33: "Steam" – szél/fúvós hangzás
- PCM 39: "Lips1" – trombita/harsona patchekhez
- PCM 47: "Pizz" – a híres "Pizzagogo" patch alapja
- PCM 68: "Spect1" – klasszikus LA szintézis
- PCM 95: "Loop19" – a "DigitalNativeDance" patch ikonikus loopja (J-M Jarre!)
- PCM 98: "Loop22" – egy komplett zenei loop

---

### KÁRTYA 6: "Alternatív megoldás: Roland D-50 VST Plugin"

Ha a közvetlen ROM dekódolás nem tökéletes, van egy sokkal egyszerűbb út:
1. Megvenni/beszerezni a **Roland D-50 VST plugint** (Roland Cloud)
2. Saga Musix `d50extract.exe` tooljával kinyerni a mintákat
3. A plugin DLL-jében a minták MÁR DEKÓDOLVA vannak (16-bit PCM, ~33375 Hz)
4. Ez adja a "kifogástalan minőséget" – ez Roland saját dekódolása

**Fontos:** Ez a legmegbízhatóbb módszer, mert a Roland saját maga dekódolta a mintákat!

---

## ═══════════════════════════════════════
## 📋 LISTA 3: TESZTELÉS / EREDMÉNYEK
## ═══════════════════════════════════════

### KÁRTYA 7: "ROM .bin fájl beszerzése és tesztelés"

**Tennivaló (FELHASZNÁLÓ):**
1. Töltsd le a D-50 ROM-ot az alábbi helyekről:
   - https://dbwbp.com/index.php/9-misc/37-synth-eprom-dumps (keress "D-50"-re)
   - VAGY MAME romset: d50.zip
   - VAGY archive.org: "EPROM Pack 90s Vintage Synths"
2. Másold a .bin fájlt a `C:\bombaszformaszz\d50-extract\` mappába
3. Futtasd: `python d50_decoder.py <fajlnev.bin>`
4. Ellenőrizd az eredmény WAV/FLAC fájlokat Audacity-ben!

### KÁRTYA 8: "Minőség-ellenőrzés és FLAC export"

- A dekódolt WAV-okat ellenőrizni kell Audacity-ben:
  - Van-e hallható hang? (nem csak zaj)
  - Felismerhetők-e a D-50 jellegzetes hangjai?
  - Van-e clipping / torzítás?
- Ha jó → ffmpeg-gel FLAC-ba konvertálás (veszteségmentes)
- A FLAC fájlok közvetlenül használhatók weboldalon (`<audio>` tag)

### KÁRTYA 9: "Copyright megjegyzés"

**⚠️ FONTOS:** A Roland D-50 PCM minták szerzői jogi védelem alatt állnak!
- A Roland kifejezetten tiltja a waveroms továbbadását/újrafelhasználását
- Személyes használat, tanulás, kutatás céljából elfogadható
- Kereskedelmi célú felhasználáshoz Roland engedély szükséges
- Forrás: KVR Audio fórum, Roland felhasználási feltételek
