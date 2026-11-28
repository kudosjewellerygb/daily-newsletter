#!/usr/bin/env python3
"""
Generate warm, studio-style light background music cues for the daily-newsletter (「速报」) podcast:
- Intro bed (Chapter 1 World News opening)
- 3 chapter-end/chapter-start transition cues (World->UK, UK->China, China->Kuching) that gently fade in
  at the closing words of each chapter, bloom across the transition gap, and duck smoothly under the
  start of the next chapter
- Resolving outro bed (Chapter 4 Kuching ending)

Pure Python stdlib + ffmpeg studio warmth EQ/reverb. Zero external Python dependencies, royalty-free.
"""

from __future__ import annotations

import array
import math
import subprocess
import tempfile
import wave
from pathlib import Path

SR = 24000


def _midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def _smoothstep(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def _add_rhodes_note(
    left: list[float],
    right: list[float],
    start_s: float,
    dur_s: float,
    midi: float,
    amp: float,
    pan: float = 0.0,
) -> None:
    """Warm electric-piano / Rhodes-like tone with gentle bell tine & smooth decay."""
    freq = _midi_to_hz(midi)
    n0 = int(start_s * SR)
    n1 = min(len(left), int((start_s + dur_s) * SR))
    if n0 >= n1:
        return
    g_l = amp * math.sqrt(0.5 * (1.0 - pan))
    g_r = amp * math.sqrt(0.5 * (1.0 + pan))
    w1 = 2.0 * math.pi * freq / SR
    w2 = 2.0 * w1
    w3 = 3.0 * w1
    w_tine = 2.0 * math.pi * (freq * 4.0) / SR

    attack_n = max(1, int(0.015 * SR))
    release_n = max(1, int(0.18 * SR))
    total_n = n1 - n0

    for i in range(total_n):
        t = i / SR
        env = math.exp(-t * 1.45)
        if i < attack_n:
            env *= i / attack_n
        if total_n - i < release_n:
            env *= (total_n - i) / release_n

        s = (
            math.sin(w1 * i)
            + 0.22 * math.exp(-t * 2.2) * math.sin(w2 * i)
            + 0.06 * math.exp(-t * 4.0) * math.sin(w3 * i)
            + 0.035 * math.exp(-t * 18.0) * math.sin(w_tine * i)
        )
        val = s * env
        idx = n0 + i
        left[idx] += val * g_l
        right[idx] += val * g_r


def _add_marimba_note(
    left: list[float],
    right: list[float],
    start_s: float,
    dur_s: float,
    midi: float,
    amp: float,
    pan: float = 0.0,
) -> None:
    """Soft woody marimba / chime pluck for crisp podcast chapter transitions."""
    freq = _midi_to_hz(midi)
    n0 = int(start_s * SR)
    n1 = min(len(left), int((start_s + dur_s) * SR))
    if n0 >= n1:
        return
    g_l = amp * math.sqrt(0.5 * (1.0 - pan))
    g_r = amp * math.sqrt(0.5 * (1.0 + pan))
    w1 = 2.0 * math.pi * freq / SR
    w4 = 4.0 * w1
    attack_n = max(1, int(0.006 * SR))
    total_n = n1 - n0

    for i in range(total_n):
        t = i / SR
        env = math.exp(-t * 3.8)
        if i < attack_n:
            env *= i / attack_n
        s = math.sin(w1 * i) + 0.14 * math.exp(-t * 14.0) * math.sin(w4 * i)
        val = s * env
        idx = n0 + i
        left[idx] += val * g_l
        right[idx] += val * g_r


def _add_pad_chord(
    left: list[float],
    right: list[float],
    start_s: float,
    dur_s: float,
    midis: list[float],
    amp: float,
) -> None:
    """Velvety slow-swell stereo pad chord with subtle chorus detuning."""
    n0 = int(start_s * SR)
    n1 = min(len(left), int((start_s + dur_s) * SR))
    if n0 >= n1:
        return
    total_n = n1 - n0
    attack_n = max(1, int(min(0.65, dur_s * 0.35) * SR))
    release_n = max(1, int(min(0.85, dur_s * 0.40) * SR))
    per_note = amp / max(1, len(midis))

    freqs_l = [2.0 * math.pi * (_midi_to_hz(m) - 0.35) / SR for m in midis]
    freqs_r = [2.0 * math.pi * (_midi_to_hz(m) + 0.35) / SR for m in midis]

    for i in range(total_n):
        env = 1.0
        if i < attack_n:
            env *= _smoothstep(i / attack_n)
        if total_n - i < release_n:
            env *= _smoothstep((total_n - i) / release_n)
        sl = 0.0
        sr = 0.0
        for wl, wr in zip(freqs_l, freqs_r):
            sl += math.sin(wl * i)
            sr += math.sin(wr * i)
        idx = n0 + i
        left[idx] += sl * per_note * env
        right[idx] += sr * per_note * env


def _apply_envelope_curve(
    left: list[float], right: list[float], points: list[tuple[float, float]]
) -> None:
    """Apply smooth piecewise-cosine gain envelope defined by (time_sec, gain) keyframes."""
    n = len(left)
    if not points:
        return
    for i in range(n):
        t = i / SR
        if t <= points[0][0]:
            g = points[0][1]
        elif t >= points[-1][0]:
            g = points[-1][1]
        else:
            g = points[-1][1]
            for j in range(len(points) - 1):
                t0, g0 = points[j]
                t1, g1 = points[j + 1]
                if t0 <= t <= t1:
                    frac = (t - t0) / max(1e-9, t1 - t0)
                    g = g0 + (g1 - g0) * _smoothstep(frac)
                    break
        left[i] *= g
        right[i] *= g


def _write_warm_wav(left: list[float], right: list[float], out_wav: Path) -> None:
    """Write raw stereo float buffers and apply gentle broadcast lowpass + studio room reverb via ffmpeg."""
    n = len(left)
    pcm = array.array("h", [0] * (2 * n))
    for i in range(n):
        vl = max(-0.98, min(0.98, left[i]))
        vr = max(-0.98, min(0.98, right[i]))
        pcm[2 * i] = int(vl * 32767)
        pcm[2 * i + 1] = int(vr * 32767)

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        raw_path = Path(tmp.name)
    try:
        with wave.open(str(raw_path), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(SR)
            wf.writeframes(pcm.tobytes())

        out_wav.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(raw_path),
                "-af",
                "highpass=f=90,lowpass=f=3400,aecho=0.8:0.7:42|88:0.20|0.10,volume=2.0",
                "-ar",
                str(SR),
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(out_wav),
            ],
            check=True,
            capture_output=True,
        )
    finally:
        raw_path.unlink(missing_ok=True)


def generate_intro(out_wav: Path, duration_s: float = 9.2) -> Path:
    """
    9.2s warm light intro bed (Chapter 1 World News opening):
    - 0.0-2.2s: gentle solo Rhodes/marimba arpeggio + pad
    - 2.2-3.2s: smoothly ducks to subtle bed under hosts' welcome
    - 3.2-7.4s: light ambient chord bed
    - 7.4-9.2s: smooth fade out to silence
    """
    n = int(duration_s * SR)
    left = [0.0] * n
    right = [0.0] * n

    _add_pad_chord(left, right, 0.0, 2.4, [48, 55, 64, 71], amp=0.14)
    _add_pad_chord(left, right, 2.2, 2.4, [45, 52, 60, 67], amp=0.13)
    _add_pad_chord(left, right, 4.4, 2.4, [41, 53, 60, 64], amp=0.13)
    _add_pad_chord(left, right, 6.6, 2.6, [43, 55, 62, 69], amp=0.12)

    arp = [
        (0.05, 60, -0.30, 1.5),
        (0.35, 64, -0.10, 1.5),
        (0.65, 67, 0.10, 1.6),
        (0.95, 71, 0.30, 1.8),
        (1.30, 74, 0.15, 2.0),
        (1.75, 76, -0.15, 2.0),
        (2.40, 69, -0.25, 1.8),
        (2.90, 72, 0.20, 1.8),
        (3.45, 76, 0.00, 2.0),
        (4.50, 65, -0.20, 1.8),
        (5.05, 69, 0.20, 1.8),
        (5.60, 72, -0.10, 2.0),
        (6.70, 67, 0.15, 2.0),
        (7.30, 71, 0.00, 1.8),
    ]
    for t, midi, pan, dur in arp:
        _add_rhodes_note(left, right, t, dur, midi, amp=0.16, pan=pan)

    for t, midi, pan in [(0.05, 72, -0.35), (0.65, 79, 0.35), (1.30, 86, 0.25)]:
        _add_marimba_note(left, right, t, 0.9, midi, amp=0.07, pan=pan)

    _apply_envelope_curve(
        left,
        right,
        [
            (0.0, 0.0),
            (0.25, 0.42),
            (2.05, 0.42),
            (2.95, 0.15),
            (7.10, 0.14),
            (9.20, 0.0),
        ],
    )
    _write_warm_wav(left, right, out_wav)
    return out_wav


def generate_chapter_stinger(out_wav: Path, variant: int = 0, duration_s: float = 4.6) -> Path:
    """
    4.6s light chapter-ending & chapter-starting transition bridge:
    - 0.0-0.9s: gentle warm pad fades in softly under the closing words of the ending chapter
    - 0.9-2.8s: solo warm ascending 4-note Rhodes + marimba chime across the chapter break
    - 2.8-4.6s: smoothly ducks & fades out underneath the opening words of the next chapter
    """
    n = int(duration_s * SR)
    left = [0.0] * n
    right = [0.0] * n

    motifs = [
        # Variant 0 (World -> UK): Cmaj9 bright lift
        ([48, 55, 64, 71], [(0.95, 64, -0.25), (1.22, 67, -0.05), (1.50, 71, 0.15), (1.82, 76, 0.30)]),
        # Variant 1 (UK -> China): Fmaj9 warm breeze
        ([41, 53, 60, 64], [(0.95, 65, -0.25), (1.22, 69, -0.05), (1.50, 72, 0.15), (1.82, 76, 0.30)]),
        # Variant 2 (China -> Kuching/Malaysia): G6add9 open horizon
        ([43, 55, 62, 67], [(0.95, 62, -0.25), (1.22, 67, -0.05), (1.50, 71, 0.15), (1.82, 74, 0.30)]),
    ]
    pad_notes, chime_notes = motifs[variant % len(motifs)]

    _add_pad_chord(left, right, 0.0, 4.3, pad_notes, amp=0.13)
    # Soft closing chord touch under previous chapter's last beat
    _add_rhodes_note(left, right, 0.15, 1.4, pad_notes[2], amp=0.10, pan=-0.15)
    for t, midi, pan in chime_notes:
        _add_rhodes_note(left, right, t, 2.2, midi, amp=0.16, pan=pan)
        _add_marimba_note(left, right, t, 0.85, midi + 12, amp=0.065, pan=-pan)

    _apply_envelope_curve(
        left,
        right,
        [
            (0.0, 0.0),
            (0.65, 0.14),  # gentle fade-in under previous chapter's closing words
            (1.15, 0.40),  # clear musical bloom between chapters
            (2.55, 0.38),
            (3.15, 0.14),  # duck smoothly under next chapter's opening words
            (4.60, 0.0),
        ],
    )
    _write_warm_wav(left, right, out_wav)
    return out_wav


def generate_outro(out_wav: Path, duration_s: float = 8.0) -> Path:
    """
    8.0s warm resolving outro bed (Chapter 4 Kuching ending):
    - 0.0-4.2s: fades in softly underneath the hosts' final sign-off
    - 4.2-6.2s: gently blooms after last spoken word with resolving Fmaj9 -> G6 -> Cmaj9 cadence
    - 6.2-8.0s: warm fade out to silence
    """
    n = int(duration_s * SR)
    left = [0.0] * n
    right = [0.0] * n

    _add_pad_chord(left, right, 0.0, 2.8, [41, 53, 60, 64], amp=0.13)
    _add_pad_chord(left, right, 2.5, 2.4, [43, 55, 62, 67], amp=0.13)
    _add_pad_chord(left, right, 4.5, 3.5, [48, 55, 64, 71], amp=0.15)

    notes = [
        (0.40, 69, -0.20, 1.8),
        (1.10, 72, 0.20, 1.8),
        (1.85, 76, 0.00, 1.8),
        (2.70, 74, -0.15, 1.8),
        (3.40, 71, 0.15, 1.8),
        (4.30, 64, -0.30, 2.8),
        (4.62, 67, -0.10, 2.8),
        (4.94, 71, 0.10, 2.8),
        (5.26, 74, 0.25, 2.6),
        (5.60, 76, 0.00, 2.3),
    ]
    for t, midi, pan, dur in notes:
        _add_rhodes_note(left, right, t, dur, midi, amp=0.16, pan=pan)

    _add_marimba_note(left, right, 5.26, 1.2, 86, amp=0.055, pan=0.25)
    _add_marimba_note(left, right, 5.60, 1.4, 88, amp=0.06, pan=0.0)

    _apply_envelope_curve(
        left,
        right,
        [
            (0.0, 0.0),
            (1.60, 0.14),
            (4.00, 0.16),
            (4.65, 0.42),
            (6.20, 0.36),
            (8.00, 0.0),
        ],
    )
    _write_warm_wav(left, right, out_wav)
    return out_wav


def generate_all_cues(out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    return {
        "intro": generate_intro(out_dir / "intro.wav"),
        "stinger_1": generate_chapter_stinger(out_dir / "stinger_1.wav", variant=0),
        "stinger_2": generate_chapter_stinger(out_dir / "stinger_2.wav", variant=1),
        "stinger_3": generate_chapter_stinger(out_dir / "stinger_3.wav", variant=2),
        "outro": generate_outro(out_dir / "outro.wav"),
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate podcast intro/chapter-bridge/outro light music WAV cues.")
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    cues = generate_all_cues(args.out_dir)
    for k, p in cues.items():
        print(f"{k}: {p}")
