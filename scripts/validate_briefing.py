#!/usr/bin/env python3
"""
Validate a daily 「速报」 (daily-newsletter) Markdown briefing against all SOP hard constraints:
- Document title format: # 速报 — YYYY年M月D日（星期X）
- Exact 4 region sections in fixed order:
    1. 全球 (3) -> 2. 英国 (4) -> 3. 中国 (3, full-scope incl. sensitive/political/major incidents) -> 4. 马来西亚（古晋·砂拉越） (3)
    -> 13 items total
- Each item has a Simplified Chinese headline, 180-240 character analytical summary, approved source media, and valid URL
- Image links (if present) use valid https:// URLs and never exceed 1 per region
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


WEEKDAYS_ZH = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

TITLE_RE = re.compile(r"^#\s+速报\s*—\s*(\d{4})年(\d{1,2})月(\d{1,2})日（(星期[一二三四五六日])）\s*$")
SECTION_RE = re.compile(r"^##\s+(.+?)\s*$")
ITEM_RE = re.compile(r"^###\s+(?:\d+\.\s*)?(.+?)\s*$")
SOURCE_RE = re.compile(
    r"^\*\*来源[：:]\*\*\s*(.+?)\s*[｜|]\s*\[.+?\]\((https?://[^\s)]+)\)\s*$"
)
IMAGE_RE = re.compile(r"^!\[([^\]]*)\]\((https?://[^\s)]+)\)\s*$")


def count_summary_chars(text: str) -> int:
    """Count readable characters in Chinese briefing text (excluding markdown syntax & whitespace)."""
    cleaned = re.sub(r"\s+", "", text)
    cleaned = re.sub(r"[*_`~]", "", cleaned)
    return len(cleaned)


def parse_briefing(md_text: str) -> dict[str, Any]:
    lines = md_text.splitlines()
    title = None
    sections: list[dict[str, Any]] = []
    current_section: dict[str, Any] | None = None
    current_item: dict[str, Any] | None = None

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        if title is None and line.startswith("# "):
            title = line
            continue

        sec_m = SECTION_RE.match(line)
        if sec_m:
            raw_heading = sec_m.group(1).strip()
            heading = re.sub(r"[（(].*?[）)]", "", raw_heading).strip()
            current_section = {"heading": heading, "raw_heading": raw_heading, "images": [], "items": []}
            sections.append(current_section)
            current_item = None
            continue

        if current_section is None:
            continue

        img_m = IMAGE_RE.match(line)
        if img_m and current_item is None:
            current_section["images"].append({"alt": img_m.group(1), "url": img_m.group(2)})
            continue

        item_m = ITEM_RE.match(line)
        if item_m:
            current_item = {
                "headline": item_m.group(1).strip(),
                "summary_lines": [],
                "source_media": None,
                "source_url": None,
            }
            current_section["items"].append(current_item)
            continue

        if current_item is not None:
            src_m = SOURCE_RE.match(line)
            if src_m:
                current_item["source_media"] = src_m.group(1).strip()
                current_item["source_url"] = src_m.group(2).strip()
            else:
                current_item["summary_lines"].append(line)

    for sec in sections:
        for item in sec["items"]:
            item["summary"] = "".join(item["summary_lines"]).strip()
            item["char_count"] = count_summary_chars(item["summary"])

    return {"title": title, "sections": sections}


def validate(md_path: Path, config_path: Path, expected_date: str | None = None) -> tuple[bool, dict[str, Any]]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    md_text = md_path.read_text(encoding="utf-8")
    parsed = parse_briefing(md_text)

    errors: list[str] = []
    warnings: list[str] = []
    item_reports: list[dict[str, Any]] = []

    title = parsed["title"] or ""
    t_match = TITLE_RE.match(title)
    if not t_match:
        errors.append(f"Title format invalid: expected '# 速报 — YYYY年M月D日（星期X）', got: {title!r}")
    elif expected_date:
        y, m, d = expected_date.split("-")
        expected_ymd = (int(y), int(m), int(d))
        actual_ymd = (int(t_match.group(1)), int(t_match.group(2)), int(t_match.group(3)))
        if actual_ymd != expected_ymd:
            errors.append(f"Title date mismatch: expected {expected_date}, got {actual_ymd}")

    expected_regions = config["regions"]
    actual_sections = parsed["sections"]
    if len(actual_sections) != len(expected_regions):
        errors.append(f"Expected {len(expected_regions)} region sections, found {len(actual_sections)}")

    min_chars = config["summary_constraints"]["min_chars"]
    max_chars = config["summary_constraints"]["max_chars"]
    blocked_terms = config.get("china_blocked_terms", [])
    total_items = 0

    for idx, region_cfg in enumerate(expected_regions):
        if idx >= len(actual_sections):
            break
        sec = actual_sections[idx]
        expected_heading = region_cfg["heading"]
        accepted = set(region_cfg.get("accepted_headings", [expected_heading]))
        if sec["heading"] not in accepted and sec["raw_heading"] not in accepted:
            errors.append(
                f"Section #{idx+1} heading mismatch: expected '{expected_heading}' (order: 全球 -> 英国 -> 中国 -> 马来西亚), "
                f"got '{sec['raw_heading']}'"
            )

        if len(sec["images"]) > 1:
            errors.append(f"Section '{expected_heading}' has {len(sec['images'])} images (max 1 allowed)")

        items = sec["items"]
        total_items += len(items)
        if len(items) != region_cfg["quota"]:
            errors.append(
                f"Section '{expected_heading}' item count mismatch: expected {region_cfg['quota']}, found {len(items)}"
            )

        allowed_sources = {s.lower() for s in region_cfg["sources"]}
        for item_idx, item in enumerate(items, start=1):
            label = f"{expected_heading}#{item_idx}"
            cc = item["char_count"]
            ok_len = min_chars <= cc <= max_chars
            if not ok_len:
                errors.append(f"{label} summary length {cc} outside [{min_chars}, {max_chars}]: {item['headline']}")

            media = item["source_media"]
            url = item["source_url"]
            if not media or not url:
                errors.append(f"{label} missing source media or URL line (**来源：** 媒体名 | [原文链接](https://...))")
            else:
                if media.lower() not in allowed_sources:
                    warnings.append(f"{label} source '{media}' not in primary whitelist {region_cfg['sources']}")
                if any(bad in url.lower() for bad in ("example.com", "placeholder", "todo")):
                    errors.append(f"{label} appears to use a placeholder URL: {url}")

            if region_cfg.get("non_political_only") and blocked_terms:
                combined = f"{item['headline']} {item['summary']}"
                hits = [term for term in blocked_terms if term in combined]
                if hits:
                    errors.append(
                        f"{label} triggered non-political guard (blocked terms: {', '.join(hits)})"
                    )

            item_reports.append(
                {
                    "region": sec["raw_heading"],
                    "index": item_idx,
                    "headline": item["headline"],
                    "char_count": cc,
                    "length_ok": ok_len,
                    "source_media": media,
                    "source_url": url,
                }
            )

    if total_items != 13:
        errors.append(f"Total items must be 13, found {total_items}")

    report = {
        "file": str(md_path),
        "passed": len(errors) == 0,
        "total_items": total_items,
        "errors": errors,
        "warnings": warnings,
        "items": item_reports,
    }
    return len(errors) == 0, report


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a daily 「速报」 (daily-newsletter) Markdown draft.")
    parser.add_argument("briefing_md", type=Path, help="Path to 速报-YYYY-MM-DD.md")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "config" / "sources.json",
        help="Path to sources.json config",
    )
    parser.add_argument("--date", dest="expected_date", default=None, help="Expected YYYY-MM-DD date")
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    args = parser.parse_args()

    passed, report = validate(args.briefing_md, args.config, args.expected_date)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {report['file']} ({report['total_items']} items)")
        for item in report["items"]:
            mark = "OK" if item["length_ok"] else "NG"
            print(f"  - [{mark}] {item['region']}#{item['index']} ({item['char_count']}字) {item['headline']} [{item['source_media']}]")
        if report["warnings"]:
            print("\nWarnings:")
            for w in report["warnings"]:
                print(f"  ! {w}")
        if report["errors"]:
            print("\nErrors:")
            for e in report["errors"]:
                print(f"  x {e}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
