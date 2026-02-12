#!/usr/bin/env python3
"""
Roland D-50 PCM Wave ROM Decoder v2.0
=====================================
Többféle dekódolási módszerrel próbálkozik, mert a Roland D-50
kódolása nem 100%-ban ugyanaz mint az MT-32-é.

A TC534000 (512KB) chip tartalmazza a TELJES wave ROM-ot.
A korábbi verziókban 2 db TC532000 (256KB) chip volt:
  IC30 (roland_a) = felső/alsó byte
  IC29 (roland_b) = felső/alsó byte

Használat:
  python d50_decode_v2.py
  (automatikusan megkeresi a ROM fájlokat a mappában)
"""

import struct
import wave
import math
import os
import subprocess

SAMPLE_RATE = 32000
OUTPUT_DIR = "output"

def ensure_output():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

def save_wav(samples, filename, sr=SAMPLE_RATE):
    """16-bit mono WAV mentés"""
    filepath = os.path.join(OUTPUT_DIR, filename)
    with wave.open(filepath, 'w') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        raw = b''
        for s in samples:
            s = max(-32768, min(32767, int(s)))
            raw += struct.pack('<h', s)
        wf.writeframes(raw)
    
    # FLAC is
    flac_path = filepath.replace('.wav', '.flac')
    try:
        subprocess.run(['ffmpeg', '-y', '-i', filepath, '-c:a', 'flac', flac_path],
                      capture_output=True, timeout=30)
        print(f"  ✅ {filename} + .flac ({len(samples)} minta, {len(samples)/sr:.2f}s)")
    except:
        print(f"  ✅ {filename} ({len(samples)} minta, {len(samples)/sr:.2f}s)")

def stats(samples, label):
    """Minőségi statisztika"""
    if not samples:
        return
    nonzero = sum(1 for s in samples if abs(s) > 10)
    mx = max(abs(s) for s in samples) if samples else 0
    db = 20*math.log10(mx/32768) if mx > 0 else -999
    print(f"  📊 [{label}] Nem-nulla: {nonzero/len(samples)*100:.0f}%, Max: {mx}, Peak: {db:.1f} dBFS")

# ============================================================
# Dekódolási módszerek
# ============================================================

def method_roland_log(data, desc="Roland logaritmikus (VOGONS)"):
    """
    VOGONS fórum kód - bit reorder + log dekódolás.
    Ez az MT-32 / CM-32P-hez készült, de a D-50 is hasonló.
    """
    samples = []
    for i in range(len(data) // 2):
        hi = data[i*2]
        lo = data[i*2+1]
        raw = (hi << 8) | lo
        
        # Bit reorder
        ordered = raw & 0x8000
        ordered |= (raw << 8) & 0x4000
        ordered |= (raw >> 1) & 0x3F80
        ordered |= (raw << 1) & 0x007E
        
        # Log → linear
        mantissa = ordered & 0x7FFF
        sign = -1.0 if (ordered & 0x8000) else 1.0
        exp = (mantissa - 32767.0) / 2048.0
        val = math.pow(2.0, exp) * 32768.0 * sign
        samples.append(val)
    
    return samples

def method_roland_log_le(data, desc="Roland log (little-endian)"):
    """Ugyanaz mint fent, de little-endian byte order"""
    samples = []
    for i in range(len(data) // 2):
        lo = data[i*2]
        hi = data[i*2+1]
        raw = (hi << 8) | lo
        
        ordered = raw & 0x8000
        ordered |= (raw << 8) & 0x4000
        ordered |= (raw >> 1) & 0x3F80
        ordered |= (raw << 1) & 0x007E
        
        mantissa = ordered & 0x7FFF
        sign = -1.0 if (ordered & 0x8000) else 1.0
        exp = (mantissa - 32767.0) / 2048.0
        val = math.pow(2.0, exp) * 32768.0 * sign
        samples.append(val)
    
    return samples

def method_roland_log_no_reorder(data, desc="Roland log (bit reorder NÉLKÜL)"):
    """Log dekódolás bit átrendezés nélkül - hátha a D-50 nem scramble-öl"""
    samples = []
    for i in range(len(data) // 2):
        hi = data[i*2]
        lo = data[i*2+1]
        raw = (hi << 8) | lo
        
        mantissa = raw & 0x7FFF
        sign = -1.0 if (raw & 0x8000) else 1.0
        exp = (mantissa - 32767.0) / 2048.0
        val = math.pow(2.0, exp) * 32768.0 * sign
        samples.append(val)
    
    return samples

def method_raw_signed_be(data, desc="Sima signed 16-bit BE"):
    """Nyers signed 16-bit big-endian - hátha már dekódolt adat"""
    samples = []
    for i in range(len(data) // 2):
        val = struct.unpack('>h', data[i*2:i*2+2])[0]
        samples.append(val)
    return samples

def method_raw_signed_le(data, desc="Sima signed 16-bit LE"):
    """Nyers signed 16-bit little-endian"""
    samples = []
    for i in range(len(data) // 2):
        val = struct.unpack('<h', data[i*2:i*2+2])[0]
        samples.append(val)
    return samples

def method_raw_unsigned_be(data, desc="Unsigned 16-bit BE (offset binary)"):
    """Unsigned 16-bit, mid=32768"""
    samples = []
    for i in range(len(data) // 2):
        val = struct.unpack('>H', data[i*2:i*2+2])[0]
        samples.append(val - 32768)
    return samples

def method_8bit_unsigned(data, desc="8-bit unsigned (mid=128)"):
    """Ha mégis 8-bites lenne a ROM..."""
    samples = []
    for b in data:
        samples.append((b - 128) * 256)  # scale to 16-bit range
    return samples

def method_8bit_signed(data, desc="8-bit signed"):
    """8-bit signed PCM"""
    samples = []
    for b in data:
        val = b if b < 128 else b - 256
        samples.append(val * 256)
    return samples

def method_roland_log_lut(data, desc="Roland log LUT-alapú (MT-32 emu)"):
    """
    A Munt (MT-32 emulátor) által használt módszer.
    Lookup table a logaritmikus konverzióhoz a float helyett.
    """
    # Először generáljuk a LUT-ot
    # Az MT-32 PCM chip 16-bit log → 16-bit linear konverziót csinál
    # Format: 1 sign bit + 5 exponent bits + 10 mantissa bits (after reorder)
    samples = []
    for i in range(len(data) // 2):
        hi = data[i*2]
        lo = data[i*2+1]
        raw = (hi << 8) | lo
        
        # Bit reorder (same as before)
        ordered = raw & 0x8000
        ordered |= (raw << 8) & 0x4000
        ordered |= (raw >> 1) & 0x3F80
        ordered |= (raw << 1) & 0x007E
        
        # Extract sign, exponent, mantissa
        sign = ordered & 0x8000
        # A 15 bites érték: 5 bit exp + 10 bit mantissa formátumban
        exp_mant = ordered & 0x7FFF
        
        # Exponens és mantissza kiszedése
        exponent = (exp_mant >> 10) & 0x1F   # felső 5 bit
        mantissa = exp_mant & 0x3FF           # alsó 10 bit
        
        # Linear érték: (1024 + mantissa) << exponent >> 10
        if exponent == 0:
            linear = mantissa  # denormalized
        else:
            linear = (1024 + mantissa) << (exponent - 1)
            linear >>= 10
        
        if sign:
            linear = -linear
        
        # Scale
        samples.append(linear)
    
    return samples

def method_interleaved_chips(data_a, data_b, desc="2 chip interleaved"):
    """IC30 (A) = MSB, IC29 (B) = LSB, összefűzve"""
    samples = []
    length = min(len(data_a), len(data_b))
    for i in range(length):
        raw = (data_a[i] << 8) | data_b[i]
        
        # Roland log decode
        ordered = raw & 0x8000
        ordered |= (raw << 8) & 0x4000
        ordered |= (raw >> 1) & 0x3F80
        ordered |= (raw << 1) & 0x007E
        
        mantissa = ordered & 0x7FFF
        sign = -1.0 if (ordered & 0x8000) else 1.0
        exp = (mantissa - 32767.0) / 2048.0
        val = math.pow(2.0, exp) * 32768.0 * sign
        samples.append(val)
    
    return samples

def method_interleaved_chips_raw(data_a, data_b, desc="2 chip interleaved (raw linear)"):
    """IC30=MSB IC29=LSB, de mint sima signed 16-bit"""
    samples = []
    length = min(len(data_a), len(data_b))
    for i in range(length):
        raw = (data_a[i] << 8) | data_b[i]
        val = raw if raw < 32768 else raw - 65536
        samples.append(val)
    return samples

def method_interleaved_chips_swap(data_a, data_b, desc="2 chip interleaved SWAP (B=MSB)"):
    """Fordítva: IC29=MSB, IC30=LSB"""
    samples = []
    length = min(len(data_a), len(data_b))
    for i in range(length):
        raw = (data_b[i] << 8) | data_a[i]
        val = raw if raw < 32768 else raw - 65536
        samples.append(val)
    return samples


def main():
    ensure_output()
    
    print("""
╔══════════════════════════════════════════════════════╗
║  🎹 Roland D-50 PCM Wave ROM Decoder v2.0           ║
║  Többféle módszerrel próbálkozik!                    ║
╚══════════════════════════════════════════════════════╝
    """)
    
    # --- 512KB egyesített ROM ---
    rom_512k = "roland__r15179858_8801ebi__tc534000p-7477.ic30"
    
    # --- 2 × 256KB chipek ---
    rom_a = os.path.join("d50o", "roland_a__r15179835_8710eai__tc532000p-7469.ic30")
    rom_b = os.path.join("d50o", "roland_b__r15179836_8710eai__tc532000p-7470.ic29")
    
    # ============ 512 KB ROM dekódolása ============
    if os.path.exists(rom_512k):
        print(f"\n{'='*60}")
        print(f"📦 512KB ROM: {rom_512k}")
        print(f"{'='*60}")
        
        with open(rom_512k, 'rb') as f:
            data = f.read()
        
        print(f"   Méret: {len(data)} bytes ({len(data)//1024} KB)")
        
        methods = [
            ("01_roland_log_BE",      method_roland_log),
            ("02_roland_log_LE",      method_roland_log_le),
            ("03_roland_log_noreorder", method_roland_log_no_reorder),
            ("04_roland_log_LUT",     method_roland_log_lut),
            ("05_raw_signed_BE",      method_raw_signed_be),
            ("06_raw_signed_LE",      method_raw_signed_le),
            ("07_raw_unsigned_BE",    method_raw_unsigned_be),
            ("08_8bit_unsigned",      method_8bit_unsigned),
            ("09_8bit_signed",        method_8bit_signed),
        ]
        
        for name, func in methods:
            print(f"\n  🔧 Módszer: {name}")
            try:
                samples = func(data)
                stats(samples, name)
                save_wav(samples, f"d50_512k_{name}.wav")
            except Exception as e:
                print(f"  ❌ Hiba: {e}")
    
    # ============ 2 × 256KB chip dekódolása ============
    if os.path.exists(rom_a) and os.path.exists(rom_b):
        print(f"\n{'='*60}")
        print(f"📦 2 × 256KB chipek: IC30 (A) + IC29 (B)")
        print(f"{'='*60}")
        
        with open(rom_a, 'rb') as f:
            data_a = f.read()
        with open(rom_b, 'rb') as f:
            data_b = f.read()
        
        print(f"   IC30 (A): {len(data_a)} bytes")
        print(f"   IC29 (B): {len(data_b)} bytes")
        
        # A+B összefűzve, mint egy 512KB ROM
        combined_ab = data_a + data_b
        combined_ba = data_b + data_a
        
        chip_methods = [
            ("10_combined_AB_roland_log",   method_roland_log, combined_ab),
            ("11_combined_BA_roland_log",   method_roland_log, combined_ba),
            ("12_combined_AB_raw_BE",       method_raw_signed_be, combined_ab),
            ("13_combined_AB_raw_LE",       method_raw_signed_le, combined_ab),
            ("14_combined_AB_8bit",         method_8bit_signed, combined_ab),
        ]
        
        for name, func, d in chip_methods:
            print(f"\n  🔧 Módszer: {name}")
            try:
                samples = func(d)
                stats(samples, name)
                save_wav(samples, f"d50_2chip_{name}.wav")
            except Exception as e:
                print(f"  ❌ Hiba: {e}")
        
        # Interleaved módszerek (byte-by-byte)
        interleaved_methods = [
            ("15_interleaved_AB_log",  method_interleaved_chips, data_a, data_b),
            ("16_interleaved_AB_raw",  method_interleaved_chips_raw, data_a, data_b),
            ("17_interleaved_BA_raw",  method_interleaved_chips_swap, data_a, data_b),
        ]
        
        for name, func, da, db in interleaved_methods:
            print(f"\n  🔧 Módszer: {name}")
            try:
                samples = func(da, db)
                stats(samples, name)
                save_wav(samples, f"d50_2chip_{name}.wav")
            except Exception as e:
                print(f"  ❌ Hiba: {e}")
    
    print(f"""
{'='*60}
✅ KÉSZ! Összesen sok WAV/FLAC készült az output/ mappában.

🎧 MOST HALLGASD MEG MINDET AUDACITY-BEN!
   - Amelyiknél felismerhető hangot hallasz → AZ A JÓ
   - A többit törölheted
   
   Tippek:
   - Ha "zuhanó" frekvenciájú → próbáld más sample rate-tel
   - Ha felismerhető de torz → az a módszer közel van, finomítjuk
   - Ha MINDEN zaj → lehet hogy a ROM address line scrambled is
{'='*60}
""")

if __name__ == '__main__':
    main()
