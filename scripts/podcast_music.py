#!/usr/bin/env python3
"""
Generate warm, studio-style light background music cues for the daily-newsletter (「速报」) podcast:
- Intro light-music theme (Chapter 1 World News opening: 5.0s solo melody + smooth ducked bed under date/weekday intro)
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


def _add_piano_note(
    left: list[float],
    right: list[float],
    start_s: float,
    dur_s: float,
    midi: float,
    amp: float,
    pan: float = 0.0,
) -> None:
    """Warm felt-piano chord tone with soft hammer attack and no metallic bell overtone."""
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
    attack_n = max(1, int(0.020 * SR))
    release_n = max(1, int(0.22 * SR))
    total_n = n1 - n0

    for i in range(total_n):
        t = i / SR
        env = math.exp(-t * 1.20)
        if i < attack_n:
            env *= i / attack_n
        if total_n - i < release_n:
            env *= (total_n - i) / release_n
        s = (
            math.sin(w1 * i)
            + 0.28 * math.exp(-t * 2.0) * math.sin(w2 * i)
            + 0.09 * math.exp(-t * 3.8) * math.sin(w3 * i)
        )
        val = s * env
        idx = n0 + i
        left[idx] += val * g_l
        right[idx] += val * g_r


def _add_bass_note(
    left: list[float],
    right: list[float],
    start_s: float,
    dur_s: float,
    midi: float,
    amp: float,
) -> None:
    """Warm finger-plucked acoustic bass note for a relaxed light-music groove."""
    freq = _midi_to_hz(midi)
    n0 = int(start_s * SR)
    n1 = min(len(left), int((start_s + dur_s) * SR))
    if n0 >= n1:
        return
    w1 = 2.0 * math.pi * freq / SR
    w2 = 2.0 * w1
    attack_n = max(1, int(0.015 * SR))
    release_n = max(1, int(0.10 * SR))
    total_n = n1 - n0

    for i in range(total_n):
        t = i / SR
        env = math.exp(-t * 1.85)
        if i < attack_n:
            env *= i / attack_n
        if total_n - i < release_n:
            env *= (total_n - i) / release_n
        val = (math.sin(w1 * i) + 0.22 * math.exp(-t * 3.0) * math.sin(w2 * i)) * env * amp
        idx = n0 + i
        left[idx] += val
        right[idx] += val


def _add_melody_note(
    left: list[float],
    right: list[float],
    start_s: float,
    dur_s: float,
    midi: float,
    amp: float,
    pan: float = 0.0,
) -> None:
    """Warm singing light-music melody tone with subtle delayed vibrato."""
    freq = _midi_to_hz(midi)
    n0 = int(start_s * SR)
    n1 = min(len(left), int((start_s + dur_s) * SR))
    if n0 >= n1:
        return
    g_l = amp * math.sqrt(0.5 * (1.0 - pan))
    g_r = amp * math.sqrt(0.5 * (1.0 + pan))
    w1 = 2.0 * math.pi * freq / SR
    attack_n = max(1, int(0.035 * SR))
    release_n = max(1, int(0.14 * SR))
    total_n = n1 - n0
    phase = 0.0

    for i in range(total_n):
        t = i / SR
        vib_depth = 0.0028 * min(1.0, max(0.0, (t - 0.12) / 0.25))
        phase += w1 * (1.0 + vib_depth * math.sin(2.0 * math.pi * 5.0 * t))
        env = math.exp(-t * 0.85)
        if i < attack_n:
            env *= _smoothstep(i / attack_n)
        if total_n - i < release_n:
            env *= _smoothstep((total_n - i) / release_n)
        val = (math.sin(phase) + 0.25 * math.sin(2.0 * phase) + 0.06 * math.sin(3.0 * phase)) * env
        idx = n0 + i
        left[idx] += val * g_l
        right[idx] += val * g_r


def _add_soft_groove(
    left: list[float],
    right: list[float],
    beat_s: float,
    num_beats: int,
    amp_kick: float = 0.065,
    amp_brush: float = 0.015,
) -> None:
    """Subtle warm low pulse + gentle brushed offbeat shaker for lounge/radio polish."""
    n = len(left)
    seed = 1337
    prev_noise = 0.0

    for b in range(num_beats):
        # Soft muffled low pulse on beats 1 and 3 of each 4-beat bar
        if b % 2 == 0:
            n0 = int(b * beat_s * SR)
            k_len = min(n - n0, int(0.09 * SR))
            phase = 0.0
            for i in range(max(0, k_len)):
                t = i / SR
                f_inst = 52.0 + 44.0 * math.exp(-t * 36.0)
                phase += 2.0 * math.pi * f_inst / SR
                env = math.exp(-t * 28.0)
                if i < 48:
                    env *= i / 48.0
                val = math.sin(phase) * env * amp_kick
                idx = n0 + i
                left[idx] += val
                right[idx] += val

        # Gentle brushed shaker on offbeats (b + 0.5)
        n0 = int((b + 0.5) * beat_s * SR)
        s_len = min(n - n0, int(0.065 * SR))
        pan = -0.18 if (b % 2 == 0) else 0.18
        g_l = amp_brush * math.sqrt(0.5 * (1.0 - pan))
        g_r = amp_brush * math.sqrt(0.5 * (1.0 + pan))
        for i in range(max(0, s_len)):
            t = i / SR
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            raw = (seed / 0x3FFFFFFF) - 1.0
            # Soft bandpass-like smoothing for warm brush feel
            sm = 0.5 * (raw - prev_noise)
            prev_noise = raw
            env = math.exp(-t * 42.0)
            if i < 72:
                env *= i / 72.0
            val = sm * env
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
    """Write raw stereo float buffers and apply gentle broadcast EQ + studio room reverb via ffmpeg."""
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
                "highpass=f=60,lowpass=f=3400,aecho=0.8:0.7:42|88:0.20|0.10,volume=2.0",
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


def generate_intro(out_wav: Path, duration_s: float = 13.0) -> Path:
    """
    13.0s warm light-music opening theme (96 BPM, Cmaj7 -> Am7 -> Fmaj7 -> G6 -> Cmaj9):
    - 0.0-5.0s: full relaxed light-music tune (felt piano chords, warm bass groove, lyrical melody, soft brushed pulse)
    - 4.65-5.45s: smoothly ducks to warm background bed as hosts start the date & weekday intro at 5.0s
    - 5.45-10.4s: gentle musical bed underneath the opening welcome
    - 10.4-13.0s: smooth fade out to silence
    """
    n = int(duration_s * SR)
    left = [0.0] * n
    right = [0.0] * n
    beat = 0.625  # 96 BPM -> 1 bar (4 beats) = 2.5s

    # Warm stereo pad glue across 5 bars
    _add_pad_chord(left, right, 0.0 * beat, 4.4 * beat, [48, 55, 59, 64], amp=0.11)
    _add_pad_chord(left, right, 4.0 * beat, 4.4 * beat, [45, 52, 55, 60], amp=0.11)
    _add_pad_chord(left, right, 8.0 * beat, 4.4 * beat, [41, 48, 52, 57], amp=0.10)
    _add_pad_chord(left, right, 12.0 * beat, 4.4 * beat, [43, 50, 52, 59], amp=0.10)
    _add_pad_chord(left, right, 16.0 * beat, 4.8 * beat, [48, 55, 59, 62], amp=0.11)

    # Felt-piano rhythmic chord comping (gentle rolled voicings, no metallic chimes)
    chords = [
        (0.0 * beat, [48, 55, 59, 64], 1.85),
        (2.5 * beat, [55, 59, 64], 1.20),
        (4.0 * beat, [45, 52, 55, 60], 1.85),
        (6.5 * beat, [52, 55, 60], 1.20),
        (8.0 * beat, [41, 48, 52, 57], 1.85),
        (10.5 * beat, [48, 52, 57], 1.20),
        (12.0 * beat, [43, 50, 52, 59], 1.85),
        (14.5 * beat, [50, 52, 59], 1.20),
        (16.0 * beat, [48, 55, 59, 62], 2.90),
    ]
    for start_t, notes, chord_dur in chords:
        for k, midi in enumerate(notes):
            _add_piano_note(left, right, start_t + k * 0.025, chord_dur, midi, amp=0.095, pan=-0.24 + 0.16 * k)

    # Warm plucked acoustic bass (root -> fifth bounce)
    bass_line = [
        (0.0 * beat, 48, 1.45),
        (2.5 * beat, 55, 0.90),
        (4.0 * beat, 45, 1.45),
        (6.5 * beat, 52, 0.90),
        (8.0 * beat, 41, 1.45),
        (10.5 * beat, 48, 0.90),
        (12.0 * beat, 43, 1.45),
        (14.5 * beat, 50, 0.90),
        (16.0 * beat, 48, 2.80),
    ]
    for start_t, midi, b_dur in bass_line:
        _add_bass_note(left, right, start_t, b_dur, midi, amp=0.145)

    # Singable, relaxed light-music melody (Bars 1-2 solo hook, Bars 3-5 gentle answering bed)
    melody = [
        (0.0 * beat, 1.0 * beat, 64),
        (1.0 * beat, 0.9 * beat, 67),
        (2.0 * beat, 0.5 * beat, 69),
        (2.5 * beat, 1.0 * beat, 67),
        (3.5 * beat, 0.5 * beat, 64),
        (4.0 * beat, 1.0 * beat, 62),
        (5.0 * beat, 1.0 * beat, 60),
        (6.0 * beat, 1.0 * beat, 64),
        (7.0 * beat, 1.1 * beat, 62),
        (8.0 * beat, 1.8 * beat, 60),
        (10.0 * beat, 1.8 * beat, 64),
        (12.0 * beat, 1.8 * beat, 62),
        (14.0 * beat, 1.8 * beat, 59),
        (16.0 * beat, 4.2 * beat, 60),
    ]
    for start_t, m_dur, midi in melody:
        _add_melody_note(left, right, start_t, m_dur, midi, amp=0.155, pan=0.06)

    # Gentle brushed radio groove across bars 1-4
    _add_soft_groove(left, right, beat_s=beat, num_beats=16)

    _apply_envelope_curve(
        left,
        right,
        [
            (0.0, 0.0),
            (0.25, 0.56),
            (4.65, 0.56),
            (5.45, 0.16),
            (10.40, 0.14),
            (13.00, 0.0),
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
