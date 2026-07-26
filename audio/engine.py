"""
Synthesis engine for the album.

Chunked rendering so a 30-minute stereo track never needs to sit in memory.
Everything is computed in float64 against absolute time, which keeps phase
continuous across chunk boundaries for free.

Two rules learned the hard way and enforced throughout:

  1. Stereo width comes from amplitude panning ONLY. Never from detuning the
     left and right channels against each other -- that phase-cancels when a
     phone speaker sums to mono, and produces 20 dB of pumping.
  2. A detune pair must be UNEQUAL in amplitude. Two equal oscillators sum to
     2*cos(pi*d*t)*sin(2*pi*f*t), which is a tremolo that nulls to silence
     every 1/d seconds. Unequal amplitudes turn the null into a gentle swell.
"""

import math
import os
import wave

import numpy as np

SR = 44100
PHI = (1.0 + 5.0 ** 0.5) / 2.0
CHUNK = 5.0


# --------------------------------------------------------------- envelopes

def arc_peak(t, dur, peak_frac=1.0 / PHI, floor=0.30, drop=0.42):
    """Long rise to a golden-section peak, longer settle. Golden's shape."""
    pk = dur * peak_frac
    up = floor + (1 - floor) * (0.5 - 0.5 * np.cos(np.pi * np.clip(t / pk, 0, 1)))
    dn = 1.0 - drop * (0.5 - 0.5 * np.cos(np.pi * np.clip((t - pk) / (dur - pk), 0, 1)))
    return np.where(t <= pk, up, dn)


def arc_plateau(t, dur, rise=0.10, fall=0.12, floor=0.75):
    """Rise, hold flat for most of the duration, fall. No focal point."""
    r = dur * rise
    f = dur * fall
    up = floor + (1 - floor) * (0.5 - 0.5 * np.cos(np.pi * np.clip(t / r, 0, 1)))
    dn = 0.5 + 0.5 * np.cos(np.pi * np.clip((t - (dur - f)) / f, 0, 1))
    return np.minimum(up, np.where(t > dur - f, dn, 1.0))


def arc_descend(t, dur, rise=0.08):
    """Rise briefly, then fall away continuously to nothing. For sleep."""
    r = dur * rise
    up = 0.5 - 0.5 * np.cos(np.pi * np.clip(t / r, 0, 1))
    fall = np.clip((dur - t) / (dur - r), 0, 1) ** 1.45
    return np.where(t < r, up, fall)


def arc_flat(t, dur, rise=8.0, fall=10.0):
    """Steady. For cueing tracks, where a moving level would fight the beat."""
    return np.clip(t / rise, 0, 1) * np.clip((dur - t) / fall, 0, 1)


ARCS = {"peak": arc_peak, "plateau": arc_plateau,
        "descend": arc_descend, "flat": arc_flat}


def breath(t, dur, c0, c1=None, ratio=PHI, depth=0.16):
    """
    Slow amplitude swell, inhale:exhale = 1:ratio.

    The cycle length may drift from c0 to c1 over the track (used to slow the
    listener's breathing down toward sleep). Phase is the analytic integral of
    1/cycle(t), so it stays continuous across chunks:
        cycle(t) = c0 + k*t   ->   phase(t) = ln(c0 + k*t)/k - ln(c0)/k
    """
    if depth <= 0:
        return np.ones_like(t)
    c1 = c0 if c1 is None else c1
    k = (c1 - c0) / dur
    if abs(k) < 1e-12:
        cycles = t / c0
    else:
        cycles = (np.log(c0 + k * t) - math.log(c0)) / k
    ph = np.mod(cycles, 1.0)
    inh = 1.0 / (1.0 + ratio)
    up = 0.5 - 0.5 * np.cos(np.pi * ph / inh)
    dn = 0.5 + 0.5 * np.cos(np.pi * (ph - inh) / (1.0 - inh))
    b = np.where(ph < inh, up, dn)
    return (1.0 - depth) + depth * b


def _fade_in(t, start, length):
    return np.clip((t - start) / length, 0, 1)


def _pan(sig, pan):
    """Constant-power amplitude pan. Mono-safe by construction."""
    return sig * np.sqrt(0.5 * (1.0 - pan)), sig * np.sqrt(0.5 * (1.0 + pan))


# ------------------------------------------------------------------ voices

DETUNES = (0.043, 0.071, 0.109, 0.137, 0.061, 0.089)


def render_partials(t, root, partials, left, right, fade=55.0):
    """partials: (ratio, amp, start, pan_rate, lfo_rate, lfo_depth)"""
    for i, p in enumerate(partials):
        ratio, amp, start = p[0], p[1], p[2]
        pan_rate = p[3] if len(p) > 3 else 0.0
        lfo_rate = p[4] if len(p) > 4 else 0.0
        lfo_depth = p[5] if len(p) > 5 else 0.0
        f = root * ratio

        g = amp * _fade_in(t, start, fade)
        if lfo_depth > 0:
            g = g * (1.0 - lfo_depth + lfo_depth
                     * (0.5 + 0.5 * np.sin(2 * np.pi * lfo_rate * t + i * 1.7)))

        det = DETUNES[i % len(DETUNES)]
        sig = 0.74 * (np.sin(2 * np.pi * f * t)
                      + 0.34 * np.sin(2 * np.pi * (f + det) * t + 0.9 + i))

        pan = (np.zeros_like(t) if pan_rate == 0.0
               else 0.42 * np.sin(2 * np.pi * pan_rate * t + i * 1.3))
        l, r = _pan(g * sig, pan)
        left += l
        right += r


def render_bells(t, root, bells, left, right):
    """bells: dicts with t, ratio, amp, dec, pan"""
    for b in bells:
        if t[-1] < b["t"] or t[0] > b["t"] + b["dec"] * 4.5:
            continue
        f = root * b["ratio"]
        dt = np.maximum(t - b["t"], 0.0)
        live = t >= b["t"]
        e = np.where(live, np.exp(-dt / b["dec"]) * (1 - np.exp(-dt / 0.35)), 0.0)
        tone = (np.sin(2 * np.pi * f * t)
                + 0.42 * np.sin(2 * np.pi * f * PHI * t + 0.4)
                + 0.18 * np.sin(2 * np.pi * f * PHI ** 2 * t + 1.1))
        l, r = _pan(b["amp"] * e * tone, b["pan"])
        left += l
        right += r


def render_pulse(t, bpm, amp, accent_every, left, right, click_f=880.0,
                 decay=0.075, thump=True):
    """
    The cueing beat. One transient per step.

    Deliberately synthesised from decaying sines rather than noise: a noise
    burst would need a random seed, and a beat straddling a chunk boundary
    would then get different noise in each half and click audibly.
    """
    period = 60.0 / bpm
    tail = 0.60
    n0 = max(0, int(math.floor((t[0] - tail) / period)))
    n1 = int(math.ceil(t[-1] / period))
    for n in range(n0, n1 + 1):
        bt = n * period
        dt = t - bt
        m = (dt >= 0) & (dt < tail)
        if not m.any():
            continue
        d = dt[m]
        acc = accent_every and (n % accent_every == 0)
        f0 = click_f * (0.84 if acc else 1.0)
        gain = amp * (1.30 if acc else 1.0)

        body = np.exp(-d / decay) * (
            np.sin(2 * np.pi * f0 * d)
            + 0.50 * np.sin(2 * np.pi * f0 * 1.47 * d)
            + 0.22 * np.sin(2 * np.pi * f0 * 2.09 * d))
        attack = np.exp(-d / 0.0035) * 0.45 * (
            np.sin(2 * np.pi * 2600 * d) + np.sin(2 * np.pi * 4100 * d))
        sig = gain * (body + attack)
        if thump and acc:
            sig = sig + gain * 0.85 * np.exp(-d / 0.11) * np.sin(2 * np.pi * 72 * d)

        left[m] += sig * math.sqrt(0.5)
        right[m] += sig * math.sqrt(0.5)


# ------------------------------------------------------------------ render

def render(spec, out_wav):
    dur = spec["dur"]
    root = spec["root"]
    arc_fn = ARCS[spec.get("arc", "peak")]
    arc_kw = spec.get("arc_kw", {})
    br = spec.get("breath", {})
    air_amp = spec.get("air", 0.020)
    pulse = spec.get("pulse")
    bells = spec.get("bells", [])

    total = int(dur * SR)
    step = int(CHUNK * SR)
    kern = np.hanning(97)
    kern /= kern.sum()
    tails = [np.zeros(len(kern) - 1), np.zeros(len(kern) - 1)]
    rng = np.random.default_rng(spec.get("seed", 1618))
    raw_path = out_wav + ".f32"

    peak = 0.0
    sq_sum = 0.0
    sq_n = 0
    mid_lo, mid_hi = 0.20 * total, 0.80 * total

    with open(raw_path, "wb") as raw:
        pos = 0
        while pos < total:
            m = min(step, total - pos)
            t = np.arange(pos, pos + m, dtype=np.float64) / SR
            left = np.zeros(m)
            right = np.zeros(m)

            render_partials(t, root, spec["partials"], left, right,
                            fade=min(55.0, max(4.0, dur * 0.08)))
            if bells:
                render_bells(t, root, bells, left, right)

            env = arc_fn(t, dur, **arc_kw)
            if br:
                env = env * breath(t, dur, **br)
            left *= env
            right *= env

            if pulse:
                # The beat rides a flat envelope -- a cue that fades with the
                # bed is a cue you stop being able to walk to.
                penv = arc_flat(t, dur, pulse.get("rise", 6.0), pulse.get("fall", 8.0))
                pl = np.zeros(m)
                pr = np.zeros(m)
                render_pulse(t, pulse["bpm"], pulse["amp"],
                             pulse.get("accent_every", 2), pl, pr,
                             pulse.get("click_f", 880.0),
                             pulse.get("decay", 0.075),
                             pulse.get("thump", True))
                left += pl * penv
                right += pr * penv

            if air_amp > 0:
                ae = air_amp * env * _fade_in(t, min(30.0, dur * 0.10),
                                              min(120.0, dur * 0.30))
                for ch, tail in enumerate(tails):
                    w = rng.standard_normal(m + len(kern) - 1)
                    w[:len(kern) - 1] = tail
                    filt = np.convolve(w, kern, mode="valid")
                    tail[:] = w[-(len(kern) - 1):]
                    if ch == 0:
                        left += filt * ae
                    else:
                        right += filt * ae

            frame = np.empty(m * 2)
            frame[0::2] = left
            frame[1::2] = right
            peak = max(peak, float(np.abs(frame).max()))
            if pos + m > mid_lo and pos < mid_hi:
                sq_sum += float((frame ** 2).sum())
                sq_n += frame.size
            raw.write(frame.astype(np.float32).tobytes())
            pos += m

    # Loudness-match the album on the RMS of each track's middle 60%, with a
    # peak ceiling so the percussive tracks don't clip on their transients.
    rms = math.sqrt(sq_sum / max(sq_n, 1))
    gain_rms = (10 ** (spec.get("rms_target", -20.0) / 20)) / max(rms, 1e-9)
    gain_peak = (10 ** (-1.0 / 20)) / max(peak, 1e-9)
    gain = min(gain_rms, gain_peak)

    with open(raw_path, "rb") as raw, wave.open(out_wav, "wb") as wv:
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
    return dict(rms_db=20 * math.log10(max(rms, 1e-9)), gain=gain,
                limited_by="peak" if gain_peak < gain_rms else "rms")
