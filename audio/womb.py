"""
Womb — 21 minutes of the intrauterine soundscape.

This is the least speculative track on the album. The acoustics of the uterus
are measured, not imagined: the environment is dominated by low-frequency
noise below 100 Hz at 60-85 dB, content above 100 Hz sits below 60 dB, and
everything above 500 Hz is attenuated by 40-50 dB by the impedance mismatch
between air and amniotic fluid. WOMB_FILTER below is built to that shape.

Three things set the structure, and all three are physiological first and
golden second -- which is why this piece works where a frequency claim wouldn't:

  1. HEART TIMING.  Published cardiology reports diastole/systole ~= 1.61 and
     R-R/diastole ~= 1.618 in healthy hearts. Those are the same statement:
     if diastole = RR/phi then systole = RR/phi^2. At ~70 bpm that yields a
     systole of ~330 ms, which is the real measured value. The golden ratio
     and the physiology agree without either being bent. (The finding is
     contested -- some groups have not replicated it.)

  2. BREATHING.  Respiratory rate is set to HR/phi^3, which lands at 15.6-17.5
     breaths/min across the track. Normal adult resting range is 12-20.

  3. THE PARTIAL STACK.  Rooted at 55 Hz, a phi-scaled stack lands on
     55, 89, 144, 233, 377, 610 Hz -- consecutive Fibonacci numbers, because
     Fibonacci ratios converge on phi. Those frequencies sit precisely in the
     band the uterus transmits best. That one is a genuine coincidence and it
     is the reason this track is rooted where it is.

The maternal heart slows from 74 to 66 bpm across the 21 minutes, holding the
golden proportion at every beat.
"""

import math
import os
import subprocess

import numpy as np

import engine
from engine import SR, PHI, arc_plateau, breath, render_partials

HERE = os.path.dirname(os.path.abspath(__file__))

DUR = 1260.0          # 21 minutes -- Fibonacci
HR0, HR1 = 74.0, 66.0
ROOT = 55.0           # phi stack -> 55, 89, 144, 233, 377 Hz (Fibonacci)
SLUG = "10-womb"

rng = np.random.default_rng(1597)   # Fibonacci


# ------------------------------------------------------------------ filters

def lp(fc, taps=1023):
    """Windowed-sinc low-pass, normalised to unity gain at DC."""
    n = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(2 * fc / SR * n) * np.hamming(taps)
    return h / h.sum()


# Measured uterine transfer function, approximated by a weighted sum of
# low-passes: flat below ~100 Hz, about -18 dB through the 200-500 Hz band,
# -34 dB above 800 Hz.
WOMB_FILTER = 0.88 * lp(140) + 0.10 * lp(600) + 0.02 * lp(1800)
BED_FILTER = 0.94 * lp(90) + 0.06 * lp(320)
SOUFFLE_BP = lp(340) - lp(65)          # band-pass 65-340 Hz, the blood-flow whoosh


class FIR:
    """FFT convolution with state carried across chunks."""

    def __init__(self, kernel):
        self.k = np.asarray(kernel, dtype=np.float64)
        self.tail = np.zeros(len(self.k) - 1)

    def __call__(self, x):
        n = len(x) + len(self.k) - 1
        nfft = 1 << int(math.ceil(math.log2(n)))
        y = np.fft.irfft(np.fft.rfft(x, nfft) * np.fft.rfft(self.k, nfft), nfft)[:n]
        y[:len(self.tail)] += self.tail
        self.tail = y[len(x):].copy()
        return y[:len(x)]


def offline(x, k):
    n = len(x) + len(k) - 1
    nfft = 1 << int(math.ceil(math.log2(n)))
    return np.fft.irfft(np.fft.rfft(x, nfft) * np.fft.rfft(k, nfft), nfft)[:len(x)]


# ------------------------------------------------------------------- grains
# Pre-rendered noise grains, indexed by offset from a beat. Deterministic by
# construction, so a beat straddling a chunk boundary gets identical samples
# in both halves -- the alternative is an audible click at every boundary.

GRAIN_LEN = int(0.9 * SR)
N_GRAINS = 8
SOUFFLE_GRAINS = [offline(rng.standard_normal(GRAIN_LEN), SOUFFLE_BP)
                  for _ in range(N_GRAINS)]
THUD_GRAINS = [offline(rng.standard_normal(GRAIN_LEN), lp(120))
               for _ in range(N_GRAINS)]
for _g in SOUFFLE_GRAINS + THUD_GRAINS:
    _g /= np.abs(_g).max()


# ------------------------------------------------------------------- events

def beat_times():
    """
    Beat times for a heart rate drifting linearly from HR0 to HR1.
    Iterated rather than solved: 1400-odd steps, computed once.
    """
    out, t = [], 0.0
    while t < DUR:
        out.append(t)
        hr = HR0 + (HR1 - HR0) * (t / DUR)
        t += 60.0 / hr
    return np.array(out)


BEATS = beat_times()
# systole = RR/phi^2, so S2 lands at the golden division of every cycle
RR = np.diff(BEATS, append=BEATS[-1] + 60.0 / HR1)
SYSTOLE = RR / PHI ** 2


def voice_phrases():
    """
    Muffled maternal voice: piecewise-linear pitch glides in the female f0
    range, with silences between. No consonants -- the uterus removes them
    anyway, and prosody is what actually survives to the fetus.

    Frequency is piecewise linear so phase integrates analytically
    (phase = f0*u + (f1-f0)/(2*d) * u^2) and stays continuous across chunks.
    """
    ph, t = [], 55.0
    r = np.random.default_rng(377)
    while t < DUR - 40:
        d = float(r.uniform(1.4, 3.6))
        f0 = float(r.uniform(165, 235))
        f1 = f0 * float(r.uniform(0.72, 1.28))
        ph.append((t, d, f0, f1))
        t += d + float(r.uniform(1.8, 7.5))
    return ph


PHRASES = voice_phrases()

PARTIALS = [
    (PHI ** 0, 0.230, 0.0, 0.0, 0.0043, 0.16),      #  55 Hz
    (PHI ** 1, 0.150, 60.0, 0.0037, 0.0056, 0.20),  #  89 Hz
    (PHI ** 2, 0.105, 180.0, 0.0029, 0.0068, 0.24),  # 144 Hz
    (PHI ** 3, 0.070, 340.0, 0.0023, 0.0081, 0.28),  # 233 Hz
    (PHI ** 4, 0.042, 560.0, 0.0018, 0.0094, 0.32),  # 377 Hz
    (PHI ** 5, 0.020, 780.0, 0.0014, 0.0107, 0.36),  # 610 Hz
]


# Which components render. Only ever narrowed by the test harness, so that
# S1 and S2 can be measured in isolation -- with one event per cycle their
# position is an argmax, with no onset detector to get wrong.
COMPONENTS = ("S1", "S2", "souffle")


def render_heart(t, left, right):
    """S1 (lub), S2 (dub) at the golden division, and the uterine souffle."""
    lo, hi = t[0] - 1.0, t[-1]
    idx = np.searchsorted(BEATS, lo)
    while idx < len(BEATS) and BEATS[idx] <= hi:
        bt = BEATS[idx]
        sysd = SYSTOLE[idx]
        g_s = SOUFFLE_GRAINS[idx % N_GRAINS]
        g_t = THUD_GRAINS[idx % N_GRAINS]

        parts = []
        if "S1" in COMPONENTS:
            parts.append((bt, 41.0, 0.135, 0.62, g_t, 0.30))
        if "S2" in COMPONENTS:
            parts.append((bt + sysd, 57.0, 0.075, 0.34, g_t, 0.16))
        for onset, f_lo, dec, amp, grain, gamp in parts:
            d_all = t - onset
            m = (d_all >= 0) & (d_all < 0.9)
            if m.any():
                d = d_all[m]
                k = (d * SR).astype(np.int64)
                env = np.exp(-d / dec) * (1 - np.exp(-d / 0.006))
                tone = (np.sin(2 * np.pi * f_lo * d)
                        + 0.45 * np.sin(2 * np.pi * f_lo * 1.55 * d))
                sig = amp * env * (tone + gamp * grain[k])
                left[m] += sig
                right[m] += sig

        # uterine souffle -- pulsatile blood flow, the signature womb sound
        d_all = t - (bt + 0.015)
        m = (d_all >= 0) & (d_all < 0.9)
        if m.any() and "souffle" in COMPONENTS:
            d = d_all[m]
            k = (d * SR).astype(np.int64)
            env = (1 - np.exp(-d / 0.030)) * np.exp(-d / 0.215)
            sig = 0.50 * env * g_s[k]
            left[m] += sig * 0.97
            right[m] += sig * 1.03
        idx += 1


def render_voice(t, out):
    for (pt, d, f0, f1) in PHRASES:
        if t[-1] < pt or t[0] > pt + d:
            continue
        m = (t >= pt) & (t < pt + d)
        if not m.any():
            continue
        u = t[m] - pt
        phase = 2 * np.pi * (f0 * u + (f1 - f0) / (2 * d) * u ** 2)
        env = np.sin(np.pi * np.clip(u / d, 0, 1)) ** 1.3
        out[m] += 0.055 * env * (np.sin(phase)
                                 + 0.5 * np.sin(2 * phase)
                                 + 0.25 * np.sin(3 * phase))


# ------------------------------------------------------------------- render

def main():
    wav = os.path.join(HERE, SLUG + ".wav")
    raw_path = wav + ".f32"
    total = int(DUR * SR)
    step = int(5.0 * SR)

    bed_fir = [FIR(BED_FILTER), FIR(BED_FILTER)]
    womb_fir = [FIR(WOMB_FILTER), FIR(WOMB_FILTER)]
    resp_cycle0 = 60.0 / (HR0 / PHI ** 3)
    resp_cycle1 = 60.0 / (HR1 / PHI ** 3)

    peak, sq_sum, sq_n = 0.0, 0.0, 0
    mid_lo, mid_hi = 0.20 * total, 0.80 * total

    with open(raw_path, "wb") as raw:
        pos = 0
        while pos < total:
            m = min(step, total - pos)
            t = np.arange(pos, pos + m, dtype=np.float64) / SR

            env = arc_plateau(t, DUR, rise=0.04, fall=0.20, floor=0.80)
            resp = breath(t, DUR, c0=resp_cycle0, c1=resp_cycle1,
                          ratio=PHI, depth=0.30)

            # --- sound arriving from outside: drone + voice, womb-filtered --
            dl = np.zeros(m)
            dr = np.zeros(m)
            render_partials(t, ROOT, PARTIALS, dl, dr, fade=90.0)
            v = np.zeros(m)
            render_voice(t, v)
            dl += v
            dr += v
            dl = womb_fir[0](dl)
            dr = womb_fir[1](dr)

            # --- sound generated inside: amniotic bed ----------------------
            common = rng.standard_normal(m)
            bl = bed_fir[0](0.80 * common + 0.20 * rng.standard_normal(m))
            br = bed_fir[1](0.80 * common + 0.20 * rng.standard_normal(m))
            bed_amp = 2.6 * resp
            bl *= bed_amp
            br *= bed_amp

            # --- heart and souffle ----------------------------------------
            hl = np.zeros(m)
            hr_ = np.zeros(m)
            render_heart(t, hl, hr_)

            left = (dl + bl + hl) * env
            right = (dr + br + hr_) * env

            frame = np.empty(m * 2)
            frame[0::2] = left
            frame[1::2] = right
            peak = max(peak, float(np.abs(frame).max()))
            if pos + m > mid_lo and pos < mid_hi:
                sq_sum += float((frame ** 2).sum())
                sq_n += frame.size
            raw.write(frame.astype(np.float32).tobytes())
            pos += m

    rms = math.sqrt(sq_sum / max(sq_n, 1))
    gain = min((10 ** (-20.0 / 20)) / rms, (10 ** (-1.0 / 20)) / peak)
    print(f"raw peak {peak:.4f}  rms {20*math.log10(rms):.1f} dB  gain x{gain:.2f}")

    import wave
    with open(raw_path, "rb") as raw, wave.open(wav, "wb") as wv:
        wv.setnchannels(2)
        wv.setsampwidth(2)
        wv.setframerate(SR)
        while True:
            buf = raw.read(step * 2 * 4)
            if not buf:
                break
            a = np.frombuffer(buf, dtype=np.float32).astype(np.float64) * gain
            a = np.tanh(a * 1.02) * 0.995
            wv.writeframes((a * 32767.0).astype("<i2").tobytes())
    os.remove(raw_path)

    import imageio_ffmpeg
    mp3 = os.path.join(HERE, SLUG + ".mp3")
    subprocess.run([
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", wav,
        "-codec:a", "libmp3lame", "-q:a", "3",
        "-metadata", "title=Womb", "-metadata", "album=Golden",
        "-metadata", "artist=phi = 1.6180339887", "-metadata", "track=10",
        "-metadata", "genre=Ambient",
        "-metadata", "comment=Intrauterine soundscape. Maternal heart 74->66 bpm "
                     "with systole at RR/phi^2, respiration at HR/phi^3, partial "
                     "stack on Fibonacci frequencies 55-610 Hz, filtered to the "
                     "measured uterine transfer function.",
        mp3], check=True)
    os.remove(wav)
    print(f"{SLUG}.mp3  {os.path.getsize(mp3)/1e6:.1f} MB  "
          f"{len(BEATS)} beats  {len(PHRASES)} voice phrases")
    print(f"HR {HR0}->{HR1} bpm   systole {SYSTOLE[0]*1000:.0f}->{SYSTOLE[-1]*1000:.0f} ms"
          f"   respiration {HR0/PHI**3:.1f}->{HR1/PHI**3:.1f} /min")


if __name__ == "__main__":
    main()
