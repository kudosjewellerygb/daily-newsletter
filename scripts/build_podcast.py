#!/usr/bin/env python3
"""
Assemble the 4-region 「速报」 (daily-newsletter) conversational podcast into a single MP3 file
(default 1.0x normal speed) with warm light background music at every chapter start and end.

Hard constraints enforced:
- Fixed concatenation order: 全球 (global) -> 英国 (uk) -> 中国 (cn) -> 古晋·砂拉越/马来西亚 (my)
- Speed guard: 0.5 <= speed <= 1.0 (default 1.0x normal speed; explicitly rejects > 1.0 / reciprocal mistakes!)
- MP3 encoding via -codec:a libmp3lame -qscale:a 3
- Post-build ffprobe verification: output_duration ≈ (sum(input_durations) / speed) + music_padding and target window check (8-10 min)
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from podcast_music import generate_all_cues


def probe_duration(audio_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
    return float(proc.stdout.strip())


def build_podcast(
    global_seg: Path,
    uk: Path,
    cn: Path,
    my: Path,
    output_mp3: Path,
    speed: float = 1.0,
    qscale: int = 3,
    with_music: bool = True,
    target_min_sec: float = 480.0,
    target_max_sec: float = 600.0,
    tolerance_ratio: float = 0.05,
) -> dict:
    if not (0.5 <= speed <= 1.0):
        raise ValueError(
            f"Invalid speed {speed}. Must be in [0.5, 1.0] (default 1.0 normal speed). "
            "Never pass > 1.0 (such as reciprocal 1/0.95 ≈ 1.053)."
        )

    for binary in ("ffmpeg", "ffprobe"):
        if shutil.which(binary) is None:
            raise RuntimeError(f"Required binary '{binary}' is not installed on PATH.")

    segments = [("global", global_seg), ("uk", uk), ("cn", cn), ("my", my)]
    input_durations: dict[str, float] = {}
    for key, seg_path in segments:
        if not seg_path.exists():
            raise FileNotFoundError(f"Missing segment audio for '{key}': {seg_path}")
        input_durations[key] = probe_duration(seg_path)

    raw_total = sum(input_durations.values())
    speech_total = raw_total / speed
    output_mp3.parent.mkdir(parents=True, exist_ok=True)

    if not with_music:
        music_padding_sec = 0.0
        d_gl = input_durations["global"] / speed
        d_uk = input_durations["uk"] / speed
        d_cn = input_durations["cn"] / speed
        chapter_starts = {
            "global": 0.0,
            "uk": round(d_gl, 2),
            "cn": round(d_gl + d_uk, 2),
            "my": round(d_gl + d_uk + d_cn, 2),
        }
        if abs(speed - 1.0) < 1e-6:
            filter_complex = "[0:a][1:a][2:a][3:a]concat=n=4:v=0:a=1[out]"
        else:
            filter_complex = f"[0:a][1:a][2:a][3:a]concat=n=4:v=0:a=1[cat];[cat]atempo={speed}[out]"
        cmd = [
            "ffmpeg",
            "-y",
            "-i", str(global_seg),
            "-i", str(uk),
            "-i", str(cn),
            "-i", str(my),
            "-filter_complex", filter_complex,
            "-map", "[out]",
            "-codec:a", "libmp3lame",
            "-qscale:a", str(qscale),
            str(output_mp3),
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    else:
        # Timeline layout with warm light background music at every chapter start and end:
        # - Ch1 (World) start: 5.00s solo light-music intro theme, ducks softly under date/weekday welcome
        # - Ch1 end -> Ch2 (UK) start, Ch2 end -> Ch3 (China) start, Ch3 end -> Ch4 (Kuching) start:
        #   stinger begins 0.85s before previous chapter finishes (softly under closing words),
        #   blooms across a 2.15s musical break, then ducks gently under the next chapter's opening
        # - Ch4 (Kuching) end: outro fades in 4.20s before speech ends and resolves cleanly over 3.80s tail
        intro_lead = 5.00
        chapter_gap = 2.15
        stinger_pre_end = 0.85
        outro_pre_end = 4.20
        outro_tail = 3.80
        music_padding_sec = intro_lead + 3 * chapter_gap + outro_tail

        d_gl = input_durations["global"] / speed
        d_uk = input_durations["uk"] / speed
        d_cn = input_durations["cn"] / speed
        d_my = input_durations["my"] / speed

        t_gl = intro_lead
        t_uk = t_gl + d_gl + chapter_gap
        t_cn = t_uk + d_uk + chapter_gap
        t_my = t_cn + d_cn + chapter_gap
        t_speech_end = t_my + d_my

        chapter_starts = {
            "global": 0.0,
            "uk": round(t_uk, 2),
            "cn": round(t_cn, 2),
            "my": round(t_my, 2),
        }

        t_st1 = max(0.0, t_gl + d_gl - stinger_pre_end)
        t_st2 = max(0.0, t_uk + d_uk - stinger_pre_end)
        t_st3 = max(0.0, t_cn + d_cn - stinger_pre_end)
        t_outro = max(0.0, t_speech_end - outro_pre_end)

        def ms(sec: float) -> int:
            return max(0, int(round(sec * 1000)))

        tempo_chain = "" if abs(speed - 1.0) < 1e-6 else f"atempo={speed},"

        with tempfile.TemporaryDirectory() as tmp:
            cues = generate_all_cues(Path(tmp))
            fc_parts = [
                f"[0:a]{tempo_chain}aresample=24000,aformat=channel_layouts=stereo,adelay={ms(t_gl)}|{ms(t_gl)}[v0]",
                f"[1:a]{tempo_chain}aresample=24000,aformat=channel_layouts=stereo,adelay={ms(t_uk)}|{ms(t_uk)}[v1]",
                f"[2:a]{tempo_chain}aresample=24000,aformat=channel_layouts=stereo,adelay={ms(t_cn)}|{ms(t_cn)}[v2]",
                f"[3:a]{tempo_chain}aresample=24000,aformat=channel_layouts=stereo,adelay={ms(t_my)}|{ms(t_my)}[v3]",
                f"[4:a]aresample=24000,aformat=channel_layouts=stereo[m_intro]",
                f"[5:a]aresample=24000,aformat=channel_layouts=stereo,adelay={ms(t_st1)}|{ms(t_st1)}[m_st1]",
                f"[6:a]aresample=24000,aformat=channel_layouts=stereo,adelay={ms(t_st2)}|{ms(t_st2)}[m_st2]",
                f"[7:a]aresample=24000,aformat=channel_layouts=stereo,adelay={ms(t_st3)}|{ms(t_st3)}[m_st3]",
                f"[8:a]aresample=24000,aformat=channel_layouts=stereo,adelay={ms(t_outro)}|{ms(t_outro)}[m_outro]",
                "[v0][v1][v2][v3][m_intro][m_st1][m_st2][m_st3][m_outro]"
                "amix=inputs=9:duration=longest:normalize=0,alimiter=limit=0.95[out]",
            ]
            cmd = [
                "ffmpeg",
                "-y",
                "-i", str(global_seg),
                "-i", str(uk),
                "-i", str(cn),
                "-i", str(my),
                "-i", str(cues["intro"]),
                "-i", str(cues["stinger_1"]),
                "-i", str(cues["stinger_2"]),
                "-i", str(cues["stinger_3"]),
                "-i", str(cues["outro"]),
                "-filter_complex", ";".join(fc_parts),
                "-map", "[out]",
                "-codec:a", "libmp3lame",
                "-qscale:a", str(qscale),
                str(output_mp3),
            ]
            subprocess.run(cmd, check=True, capture_output=True, text=True)

    expected_total = speech_total + music_padding_sec
    actual_total = probe_duration(output_mp3)
    rel_diff = abs(actual_total - expected_total) / expected_total if expected_total > 0 else 1.0
    ratio_ok = rel_diff <= tolerance_ratio
    window_ok = target_min_sec <= actual_total <= target_max_sec

    report = {
        "output": str(output_mp3),
        "order": ["global", "uk", "cn", "my"],
        "speed": speed,
        "with_music": with_music,
        "music_padding_sec": round(music_padding_sec, 2),
        "chapter_starts_sec": chapter_starts,
        "input_durations_sec": {k: round(v, 2) for k, v in input_durations.items()},
        "raw_total_sec": round(raw_total, 2),
        "expected_total_sec": round(expected_total, 2),
        "actual_total_sec": round(actual_total, 2),
        "actual_total_min": round(actual_total / 60.0, 2),
        "duration_ratio_verified": ratio_ok,
        "within_8_10_min_window": window_ok,
        "warnings": [],
    }
    if not ratio_ok:
        raise RuntimeError(
            f"Duration verification failed: expected ~{expected_total:.1f}s (speech {speech_total:.1f}s + music {music_padding_sec:.1f}s), "
            f"got {actual_total:.1f}s (diff {rel_diff:.1%})."
        )
    if not window_ok:
        report["warnings"].append(
            f"Output duration {actual_total/60:.2f} min is outside target 8-10 min window."
        )
    meta_path = output_mp3.with_suffix(".meta.json")
    meta_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Assemble 4-region podcast MP3 (World -> UK -> China -> Kuching, 1.0x) with light chapter start/end music."
    )
    parser.add_argument("--global", dest="global_seg", type=Path, required=True, help="World/Global segment audio path")
    parser.add_argument("--uk", type=Path, required=True, help="UK segment audio path")
    parser.add_argument("--cn", type=Path, required=True, help="China segment audio path")
    parser.add_argument("--my", type=Path, required=True, help="Kuching/Sarawak (Malaysia) segment audio path")
    parser.add_argument("--out", type=Path, required=True, help="Output MP3 path (e.g. 速报播客-YYYY-MM-DD.mp3)")
    parser.add_argument("--speed", type=float, default=1.0, help="Playback tempo in [0.5, 1.0] (default 1.0)")
    parser.add_argument("--qscale", type=int, default=3, help="LAME VBR quality (default 3)")
    parser.add_argument("--no-music", action="store_true", help="Disable light background music cues")
    args = parser.parse_args()

    try:
        report = build_podcast(
            global_seg=args.global_seg,
            uk=args.uk,
            cn=args.cn,
            my=args.my,
            output_mp3=args.out,
            speed=args.speed,
            qscale=args.qscale,
            with_music=not args.no_music,
        )
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    print(json.dumps({"ok": True, **report}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
