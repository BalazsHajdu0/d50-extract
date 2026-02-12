#!/usr/bin/env python3
"""
Roland D-50 PCM EPROM Decoder
=============================
Kinyeri a hangmintákat egy Roland D-50 PCM ROM bináris dumpból.

A D-50 ROM-ok egyedi kódolást használnak:
  1. Bit reordering (scrambling)
  2. Logaritmikus kompandálás (hasonló A-law/mu-law-hoz)

Használat:
  python d50_decoder.py <input.bin> [--sample-rate 32000] [--output-dir output]

Források:
  - VOGONS "Decoding Roland PCM ROMs" (clearcase, 2020)
  - Saga Musix d50extract tool
  - Gearspace D-50 attack samples topic
  - MAME projekt roland_d50.cpp / roland_cm32p.cpp
"""

import sys
import os
import struct
import wave
import math
import argparse
import subprocess

# ============================================================
# Roland D-50 PCM Wave Names
# A teljes lista a D-50 kézikönyvéből és SynthMania-ról
# ============================================================
D50_WAVE_NAMES = [
    # Attack tranziensek (akusztikus)
    "Piano1", "Piano2", "Piano3", "Piano4",          # 01-04
    "EPiano1", "EPiano2",                              # 05-06
    "Harps1", "Harps2",                                # 07-08
    "Vibe",                                            # 09
    "Bell1", "Bell2", "Bell3",                         # 10-12
    "Marimba",                                         # 13
    "Log",                                             # 14
    "Pick1", "Pick2",                                  # 15-16
    "Nylon",                                           # 17
    "Steel",                                           # 18
    "Fretls",                                          # 19
    "Slap",                                            # 20
    "PlukBas",                                         # 21
    "Clav1", "Clav2",                                  # 22-23
    "Organ1", "Organ2", "Organ3", "Organ4",            # 24-27
    "Hmnd1", "Hmnd2", "Hmnd3",                         # 28-30
    "PercOrg",                                         # 31
    "WindChm",                                         # 32
    "Steam",                                           # 33
    "Breathi",                                         # 34
    "Panflut",                                         # 35
    "Flute1", "Flute2",                                # 36-37
    "Shakuha",                                         # 38
    "Lips1", "Lips2",                                  # 39-40
    "Bow1", "Bow2",                                    # 41-42
    "Arco",                                            # 43
    "Voice1", "Voice2", "Voice3",                      # 44-46
    "Pizz",                                            # 47

    # Spektrális / szintetikus loopok
    "Spect1", "Spect2", "Spect3", "Spect4",           # 48-51 (korrigálva)
    "Spect5", "Spect6", "Spect7",                     # 52-54
    "Metal1", "Metal2", "Metal3",                      # 55-57
    "Throat",                                          # 58
    "Digi1", "Digi2", "Digi3", "Digi4",               # 59-62
    "Digi5", "Digi6", "Digi7", "Digi8",               # 63-66
    "NzBurst",                                         # 67
    "Noise1", "Noise2",                                # 68-69

    # Loopok
    "Loop01", "Loop02", "Loop03", "Loop04",            # 70-73
    "Loop05", "Loop06", "Loop07", "Loop08",            # 74-77
    "Loop09", "Loop10", "Loop11", "Loop12",            # 78-81
    "Loop13", "Loop14", "Loop15", "Loop16",            # 82-85
    "Loop17", "Loop18", "Loop19", "Loop20",            # 86-89
    "Loop21", "Loop22", "Loop23", "Loop24",            # 90-93
    "Loop25", "Loop26", "Loop27", "Loop28",            # 94-97
    "Loop29", "Loop30",                                # 98-99
]


def decode_roland_pcm_sample(raw_16bit):
    """
    Dekódol egy 16-bites nyers Roland PCM mintát lineáris PCM-mé.
    
    Lépések:
      1. Bit reordering (a bitek nem standard sorrendben vannak)
      2. Logaritmikus → lineáris konverzió
    
    A bit sorrend a ROM-ban:
      15, 06, 14, 13, 12, 11, 10, 09, 08, 05, 04, 03, 02, 01, 00, 07
    """
    # --- 1. Bit reordering ---
    ordered = raw_16bit & 0x8000                # bit 15 marad (sign)
    ordered |= (raw_16bit << 8) & 0x4000        # bit 6 → pozíció 14
    ordered |= (raw_16bit >> 1) & 0x3F80        # bit 14-08 → pozíció 13-07
    ordered |= (raw_16bit << 1) & 0x007E        # bit 05-01 → pozíció 06-02 (ish)
    # bit 07 → pozíció 00 (benne van a >> 1-ben és << 1-ben)
    
    # --- 2. Logaritmikus → lineáris konverzió ---
    mantissa = ordered & 0x7FFF
    sign = -1.0 if (ordered & 0x8000) else 1.0
    
    # Roland logaritmikus formula
    # Ez a pow(2, ...) formula a VOGONS-ról
    exponent = (mantissa - 32767.0) / 2048.0
    float_sample = math.pow(2.0, exponent)
    
    # Skálázás 16-bit tartományra
    linear = int(float_sample * 32768.0 * sign)
    
    # Clamp to int16 range
    linear = max(-32768, min(32767, linear))
    
    return linear


def decode_rom_to_samples(data):
    """
    Egy teljes ROM binárist dekódol PCM mintákká.
    
    Args:
        data: bytes - a nyers ROM adat
    
    Returns:
        list of int16 - dekódolt PCM minták
    """
    samples = []
    num_samples = len(data) // 2
    
    for i in range(num_samples):
        # Big-endian olvasás (MSB first, ahogy a Roland chipek címzik)
        raw = (data[i * 2] << 8) | data[i * 2 + 1]
        decoded = decode_roland_pcm_sample(raw)
        samples.append(decoded)
    
    return samples


def try_interleaved_decode(data):
    """
    Ha 2 külön ROM chipről van szó (IC18 + IC19), próbáljuk
    interleavelt 16-bit-ként kezelni:
      IC18 = felső 8 bit, IC19 = alsó 8 bit
    
    Ez a D-50 service manual szerint lehetséges:
    "two 256K x 8 chips, one stores lower 8 bit, other stores higher 8 bit"
    """
    half = len(data) // 2
    ic18 = data[:half]   # upper byte
    ic19 = data[half:]   # lower byte
    
    samples = []
    for i in range(half):
        raw = (ic18[i] << 8) | ic19[i]
        decoded = decode_roland_pcm_sample(raw)
        samples.append(decoded)
    
    return samples


def try_simple_linear_pcm(data, big_endian=True):
    """
    Néha a ROM-ok már sima lineáris PCM-et tartalmaznak
    (pl. a Roland VST-ből kinyert adatok).
    Próbáljuk meg sima 16-bit signed PCM-ként is.
    """
    samples = []
    num_samples = len(data) // 2
    fmt = '>h' if big_endian else '<h'
    
    for i in range(num_samples):
        val = struct.unpack(fmt, data[i*2:i*2+2])[0]
        samples.append(val)
    
    return samples


def save_wav(samples, filename, sample_rate=32000):
    """WAV fájl mentése 16-bit mono PCM-ként."""
    with wave.open(filename, 'w') as wf:
        wf.setnchannels(1)         # mono
        wf.setsampwidth(2)         # 16-bit
        wf.setframerate(sample_rate)
        
        # Convert to bytes
        raw_data = b''
        for s in samples:
            raw_data += struct.pack('<h', s)  # little-endian for WAV
        
        wf.writeframes(raw_data)
    
    print(f"  ✅ WAV mentve: {filename} ({len(samples)} minta, {len(samples)/sample_rate:.2f}s)")


def convert_to_flac(wav_path, flac_path):
    """WAV → FLAC konverzió ffmpeg-gel."""
    try:
        result = subprocess.run(
            ['ffmpeg', '-y', '-i', wav_path, '-c:a', 'flac', flac_path],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            print(f"  ✅ FLAC mentve: {flac_path}")
            return True
        else:
            print(f"  ⚠️  ffmpeg hiba: {result.stderr[:200]}")
            return False
    except FileNotFoundError:
        print("  ⚠️  ffmpeg nem található. Telepítsd a FLAC konverzióhoz!")
        print("      Letöltés: https://ffmpeg.org/download.html")
        return False


def analyze_rom(data):
    """
    Elemzi a ROM tartalmát és kiírja az alapvető statisztikákat.
    Segít megállapítani, milyen típusú adat van benne.
    """
    print(f"\n{'='*60}")
    print(f"📊 ROM ANALÍZIS")
    print(f"{'='*60}")
    print(f"  Fájlméret: {len(data)} bytes ({len(data)/1024:.1f} KB)")
    print(f"  Minták (16-bit): {len(data)//2}")
    
    # Ellenőrizzük a bitmintákat
    zero_count = data.count(0x00)
    ff_count = data.count(0xFF)
    print(f"  0x00 byte-ok: {zero_count} ({zero_count/len(data)*100:.1f}%)")
    print(f"  0xFF byte-ok: {ff_count} ({ff_count/len(data)*100:.1f}%)")
    
    # Ha >50% nulla, valószínűleg üres terület is van
    if zero_count > len(data) * 0.5:
        print("  ⚠️  Sok nulla byte → lehet, hogy a ROM részben üres")
    
    # Entrópia becslés
    byte_freq = [0] * 256
    for b in data:
        byte_freq[b] += 1
    entropy = 0
    for f in byte_freq:
        if f > 0:
            p = f / len(data)
            entropy -= p * math.log2(p)
    print(f"  Entrópia: {entropy:.2f} bit/byte (max=8.0)")
    
    if entropy > 7.5:
        print("  → Magas entrópia: valószínűleg kódolt/tömörített adat")
    elif entropy > 5.0:
        print("  → Közepes entrópia: valószínűleg audio adat")
    else:
        print("  → Alacsony entrópia: szöveges/strukturált adat")
    
    # Ellenőrizzük, van-e ismétlődő minta (firmware vs waverom)
    # A firmware általában ASCII szöveget tartalmaz
    ascii_count = sum(1 for b in data if 32 <= b <= 126)
    print(f"  ASCII karakterek: {ascii_count} ({ascii_count/len(data)*100:.1f}%)")
    
    if ascii_count > len(data) * 0.1:
        # Próbáljuk megtalálni a stringeket
        strings = []
        current = ""
        for b in data:
            if 32 <= b <= 126:
                current += chr(b)
            else:
                if len(current) >= 4:
                    strings.append(current)
                current = ""
        if strings:
            print(f"  Talált stringek (első 10):")
            for s in strings[:10]:
                print(f"    \"{s}\"")
        print("  ⚠️  Ez lehet FIRMWARE, nem wave ROM!")
    
    print(f"{'='*60}\n")


def main():
    parser = argparse.ArgumentParser(
        description='Roland D-50 PCM EPROM Decoder - Hangminták kinyerése ROM dumpból',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Példák:
  python d50_decoder.py waverom.bin
  python d50_decoder.py IC18.bin IC19.bin --interleaved
  python d50_decoder.py d50_pcm.bin --sample-rate 33375 --flac
  python d50_decoder.py rom.bin --method all --analyze
        """
    )
    parser.add_argument('input', nargs='+', help='Bemeneti .bin fájl(ok)')
    parser.add_argument('--sample-rate', '-sr', type=int, default=32000,
                        help='Mintavételi frekvencia Hz-ben (alapértelmezett: 32000)')
    parser.add_argument('--output-dir', '-o', default='output',
                        help='Kimeneti könyvtár (alapértelmezett: output)')
    parser.add_argument('--interleaved', '-i', action='store_true',
                        help='2 fájl esetén: IC18=felső byte, IC19=alsó byte')
    parser.add_argument('--method', '-m', 
                        choices=['roland', 'linear-be', 'linear-le', 'interleaved', 'all'],
                        default='all',
                        help='Dekódolási módszer (alapértelmezett: all = mindent kipróbál)')
    parser.add_argument('--flac', action='store_true',
                        help='FLAC formátumba is konvertál (ffmpeg szükséges)')
    parser.add_argument('--analyze', '-a', action='store_true',
                        help='ROM tartalom elemzése')
    
    args = parser.parse_args()
    
    # Kimeneti könyvtár
    os.makedirs(args.output_dir, exist_ok=True)
    
    print("""
╔══════════════════════════════════════════════════╗
║  🎹 Roland D-50 PCM EPROM Decoder v1.0          ║
║  Hangminták kinyerése ROM bináris dumpból        ║
╚══════════════════════════════════════════════════╝
    """)
    
    # --- Bemeneti fájl(ok) beolvasása ---
    if len(args.input) == 2 and args.interleaved:
        print(f"📂 Interleaved mód: {args.input[0]} (IC18) + {args.input[1]} (IC19)")
        with open(args.input[0], 'rb') as f:
            ic18 = f.read()
        with open(args.input[1], 'rb') as f:
            ic19 = f.read()
        if len(ic18) != len(ic19):
            print(f"  ⚠️  FIGYELEM: Különböző méretű fájlok! IC18={len(ic18)}, IC19={len(ic19)}")
        data = ic18 + ic19  # Összefűzzük az analízishez
        interleaved_data = (ic18, ic19)
    elif len(args.input) == 1:
        print(f"📂 Bemeneti fájl: {args.input[0]}")
        with open(args.input[0], 'rb') as f:
            data = f.read()
        interleaved_data = None
    else:
        print("❌ Hiba: 1 fájlt adj meg, vagy 2 fájlt --interleaved kapcsolóval!")
        sys.exit(1)
    
    # --- Analízis ---
    if args.analyze or args.method == 'all':
        analyze_rom(data)
    
    # --- Dekódolás különböző módszerekkel ---
    basename = os.path.splitext(os.path.basename(args.input[0]))[0]
    methods_to_try = []
    
    if args.method == 'all':
        methods_to_try = ['roland', 'linear-be', 'linear-le']
        if len(data) >= 512 * 1024 or interleaved_data:
            methods_to_try.append('interleaved')
    else:
        methods_to_try = [args.method]
    
    for method in methods_to_try:
        print(f"\n🔧 Dekódolás: {method.upper()} módszer...")
        
        if method == 'roland':
            samples = decode_rom_to_samples(data)
            suffix = "_roland_decoded"
        
        elif method == 'linear-be':
            samples = try_simple_linear_pcm(data, big_endian=True)
            suffix = "_linear_bigendian"
        
        elif method == 'linear-le':
            samples = try_simple_linear_pcm(data, big_endian=False)
            suffix = "_linear_littleendian"
        
        elif method == 'interleaved':
            if interleaved_data:
                ic18, ic19 = interleaved_data
                samples_int = []
                for i in range(min(len(ic18), len(ic19))):
                    raw = (ic18[i] << 8) | ic19[i]
                    decoded = decode_roland_pcm_sample(raw)
                    samples_int.append(decoded)
                samples = samples_int
            else:
                samples = try_interleaved_decode(data)
            suffix = "_interleaved"
        
        else:
            continue
        
        # WAV mentés
        wav_path = os.path.join(args.output_dir, f"{basename}{suffix}.wav")
        save_wav(samples, wav_path, args.sample_rate)
        
        # FLAC konverzió
        if args.flac:
            flac_path = os.path.join(args.output_dir, f"{basename}{suffix}.flac")
            convert_to_flac(wav_path, flac_path)
        
        # Statisztika
        non_zero = sum(1 for s in samples if s != 0)
        max_val = max(abs(s) for s in samples) if samples else 0
        print(f"  📊 Nem-nulla minták: {non_zero}/{len(samples)} ({non_zero/max(1,len(samples))*100:.1f}%)")
        print(f"  📊 Max amplitúdó: {max_val} ({20*math.log10(max_val/32768) if max_val > 0 else -999:.1f} dBFS)")
    
    print(f"""
{'='*60}
✅ KÉSZ! Eredmények: {args.output_dir}/

KÖVETKEZŐ LÉPÉSEK:
  1. Nyisd meg az eredmény WAV fájlokat Audacity-ben
  2. Hallgasd meg - melyik módszer ad hallható hangot?
  3. A "roland_decoded" módszer a legvalószínűbb ha EPROM dump
  4. A "linear" módszer jó ha VST pluginból kinyert adatról van szó
  5. Ha jó → használd a --flac kapcsolót a végleges exporthoz

TIPPEK:
  - Ha csak zaj hallatszik: lehet firmware ROM, nem wave ROM!
  - Ha torz: próbáld más sample rate-tel (--sample-rate 33375)
  - 2 chip esetén: próbáld --interleaved módban
  - Ellenőrizd --analyze-zel, hogy tényleg audio adat van-e benne
{'='*60}
""")


if __name__ == '__main__':
    main()
