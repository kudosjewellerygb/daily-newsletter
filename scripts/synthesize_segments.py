#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import re
import subprocess
import tempfile
from pathlib import Path

import edge_tts

SEGMENT_ORDER = ("global", "uk", "cn", "my")

VOICE_MAP = {
    "小云": "zh-CN-YunxiNeural",
    "小晓": "zh-CN-XiaoxiaoNeural",
}


def detect_segment_key(heading: str) -> str | None:
    if "全球" in heading or "世界" in heading or "World" in heading:
        return "global"
    if "英国" in heading or "UK" in heading:
        return "uk"
    if "中国" in heading or "China" in heading:
        return "cn"
    if any(k in heading for k in ("古晋", "砂拉越", "马来西亚", "Kuching", "Sarawak", "Malaysia")):
        return "my"
    return None


def parse_script(script_path: Path) -> dict[str, list[tuple[str, str]]]:
    segments: dict[str, list[tuple[str, str]]] = {k: [] for k in SEGMENT_ORDER}
    current_key: str | None = None
    line_re = re.compile(r"^(?:[-*]\s*)?(?:\*\*)?(小云|小晓)\s*[：:]?(?:\*\*)?\s*[：:]?\s*(.+)$")

    for raw in script_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("## ") or line.startswith("### "):
            heading = re.sub(r"^#+\s*", "", line).strip()
            detected = detect_segment_key(heading)
            if detected is not None:
                current_key = detected
            continue
        if current_key is None:
            continue
        m = line_re.match(line)
        if m:
            speaker = m.group(1).strip()
            text = re.sub(r"^[：:]\s*", "", m.group(2).strip())
            if text:
                segments[current_key].append((speaker, text))
    return segments


async def synth_turn(voice: str, text: str, out_mp3: Path, rate: str = "+0%") -> None:
    for attempt in range(3):
        try:
            communicate = edge_tts.Communicate(text, voice=voice, rate=rate)
            await communicate.save(str(out_mp3))
            return
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.0)


def probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    )
    return float(out.strip())


async def build_segments(script_path: Path, out_dir: Path, rate: str = "+0%") -> dict[str, float]:
    segments = parse_script(script_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    durations: dict[str, float] = {}

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        silence_wav = tmp_dir / "silence.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=24000:cl=mono",
                "-t",
                "0.28",
                str(silence_wav),
            ],
            check=True,
            capture_output=True,
        )

        sem = asyncio.Semaphore(6)
        tasks = []
        turn_files: dict[str, list[Path]] = {k: [] for k in SEGMENT_ORDER}

        async def run_one(speaker: str, text: str, mp3_path: Path) -> None:
            voice = VOICE_MAP.get(speaker, "zh-CN-YunxiNeural")
            async with sem:
                await synth_turn(voice, text, mp3_path, rate=rate)

        for seg_key in SEGMENT_ORDER:
            turns = segments[seg_key]
            if not turns:
                raise RuntimeError(f"No turns found for segment '{seg_key}'")
            for idx, (speaker, text) in enumerate(turns):
                mp3_path = tmp_dir / f"{seg_key}_{idx:02d}.mp3"
                turn_files[seg_key].append(mp3_path)
                tasks.append(run_one(speaker, text, mp3_path))

        await asyncio.gather(*tasks)

        for seg_key in SEGMENT_ORDER:
            concat_list = tmp_dir / f"{seg_key}_list.txt"
            entries: list[str] = []
            for idx, mp3_path in enumerate(turn_files[seg_key]):
                wav_path = tmp_dir / f"{seg_key}_{idx:02d}.wav"
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-i",
                        str(mp3_path),
                        "-ar",
                        "24000",
                        "-ac",
                        "1",
                        str(wav_path),
                    ],
                    check=True,
                    capture_output=True,
                )
                entries.append(f"file '{wav_path}'")
                entries.append(f"file '{silence_wav}'")
            entries.append(f"file '{silence_wav}'")
            concat_list.write_text("\n".join(entries) + "\n", encoding="utf-8")

            seg_out = out_dir / f"{seg_key}.wav"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(concat_list),
                    "-c:a",
                    "pcm_s16le",
                    str(seg_out),
                ],
                check=True,
                capture_output=True,
            )
            durations[seg_key] = round(probe_duration(seg_out), 2)

    return durations


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("script_md", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--rate", default="+0%")
    args = parser.parse_args()

    durations = asyncio.run(build_segments(args.script_md, args.out_dir, rate=args.rate))
    print(
        json.dumps(
            {"ok": True, "order": list(SEGMENT_ORDER), "durations_sec": durations, "raw_total_sec": round(sum(durations.values()), 2)},
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
