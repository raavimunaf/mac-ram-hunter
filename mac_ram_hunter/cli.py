"""CLI entrypoint for mac-ram-hunter (zero external dependencies)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .analyzer import merge_and_analyze, render_report_markdown
from .browser_scripts import (
    CITY_PRESETS,
    generate_inspect_commands,
    generate_search_commands,
    generate_whatsapp_share_commands,
)
from .parser import candidates_to_dicts, ingest_search_dumps, parse_browsermcp_dump_file


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cmd_search_cmd(args: argparse.Namespace) -> int:
    scripts = generate_search_commands(
        city=args.city,
        fb_slug=args.fb_slug,
        olx_slug=args.olx_slug,
        fb_tab_id=args.fb_tab,
        olx_tab_id=args.olx_tab,
    )
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for fname, content in scripts.items():
        fp = out_dir / fname
        fp.write_text(content, encoding="utf-8")
        print(f"Wrote {fp}")
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    raw_blocks: list[object] = []
    for p_str in args.dumps:
        raw_blocks.extend(parse_browsermcp_dump_file(Path(p_str)))

    preset = CITY_PRESETS.get(args.city.lower(), {})
    city_kws = args.city_keywords if args.city_keywords else (preset.get("keywords") or ([args.city] if args.city != "any" else []))

    cands = ingest_search_dumps(
        raw_blocks,
        city_keywords=city_kws,
        min_ram=args.min_ram,
        min_price=args.min_price,
        max_price=args.max_price,
        include_unknown_ram=not args.known_ram_only,
    )
    dicts = candidates_to_dicts(cands)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_json(out_dir / "candidates.json", dicts)

    known = sum(1 for c in dicts if c["ram_gb"] is not None)
    unknown = len(dicts) - known
    if args.json:
        print(json.dumps({"total": len(dicts), "known_ram": known, "unknown_ram": unknown}, indent=2))
    else:
        print(f"Extracted {len(dicts)} Apple Silicon candidates ({known} with RAM, {unknown} needing description check).")
        print(f"Wrote {out_dir / 'candidates.json'}")
    return 0


def cmd_inspect_cmd(args: argparse.Namespace) -> int:
    cands = json.loads(Path(args.candidates).read_text(encoding="utf-8"))
    scripts = generate_inspect_commands(
        cands,
        limit=args.limit,
        fb_tab_id=args.fb_tab,
        olx_tab_id=args.olx_tab,
    )
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for fname, content in scripts.items():
        fp = out_dir / fname
        fp.write_text(content, encoding="utf-8")
        print(f"Wrote {fp}")
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    cands = json.loads(Path(args.candidates).read_text(encoding="utf-8"))
    descs: list[dict[str, object]] = []
    for p_str in args.descriptions or []:
        for blk in parse_browsermcp_dump_file(Path(p_str)):
            if isinstance(blk, list):
                descs.extend(x for x in blk if isinstance(x, dict))
            elif isinstance(blk, dict):
                descs.append(blk)

    analyzed = merge_and_analyze(cands, descs, reference_year=args.ref_year)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_json(out_dir / "deals_analyzed.json", analyzed)
    md_path = out_dir / f"{args.city.lower()}-mac-deals.md"
    md_path.write_text(render_report_markdown(analyzed, city=args.city, top_n=args.top), encoding="utf-8")

    counts: dict[str, int] = {}
    for x in analyzed:
        v = str(x.get("verdict", "UNVERIFIED"))
        counts[v] = counts.get(v, 0) + 1

    if args.json:
        print(json.dumps({"counts": counts, "report": str(md_path)}, indent=2))
    else:
        print(f"Analyzed {len(analyzed)} listings -> {counts}")
        print(f"Wrote {out_dir / 'deals_analyzed.json'} and {md_path}")
    return 0


def cmd_share_cmd(args: argparse.Namespace) -> int:
    txt = generate_whatsapp_share_commands(Path(args.report_md), tab_id=args.tab_id)
    sys.stdout.write(txt)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mac-ram-hunter",
        description="Hunt high-RAM Apple Silicon (M1-M6) Macs on Facebook Marketplace & OLX ranked by price/GB, with automated description inspection & scam/MDM detection via BrowserMCP.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sc = sub.add_parser("search-cmd", help="Generate BrowserMCP search scripts for FB Marketplace & OLX")
    sc.add_argument("--city", default="mumbai", help="City preset (mumbai, bengaluru, delhi, pune, hyderabad) or custom slug")
    sc.add_argument("--fb-slug", default=None, help="Override Facebook Marketplace city slug")
    sc.add_argument("--olx-slug", default=None, help="Override OLX city slug (e.g. mumbai_g4058997)")
    sc.add_argument("--fb-tab", default=None, help="BrowserMCP Chrome tab ID for Facebook Marketplace")
    sc.add_argument("--olx-tab", default=None, help="BrowserMCP Chrome tab ID for OLX")
    sc.add_argument("--out", default="work/scripts", help="Output directory")
    sc.set_defaults(func=cmd_search_cmd)

    ig = sub.add_parser("ingest", help="Parse, deduplicate, filter, and pre-rank FB/OLX search dumps")
    ig.add_argument("dumps", nargs="+", help="One or more JSON or raw BrowserMCP output files")
    ig.add_argument("--city", default="mumbai", help="City preset for location filtering (pass 'any' to disable)")
    ig.add_argument("--city-keywords", nargs="*", default=None, help="Custom location keywords")
    ig.add_argument("--min-ram", type=int, default=16, help="Minimum unified memory GB (default: 16)")
    ig.add_argument("--min-price", type=int, default=10000, help="Minimum price filter (default: 10000)")
    ig.add_argument("--max-price", type=int, default=None, help="Optional maximum price filter")
    ig.add_argument("--known-ram-only", action="store_true", help="Exclude listings whose RAM is omitted in the card title")
    ig.add_argument("--out", default="work", help="Output directory")
    ig.add_argument("--json", action="store_true")
    ig.set_defaults(func=cmd_ingest)

    ic = sub.add_parser("inspect-cmd", help="Generate BrowserMCP scripts to open top candidates & read full descriptions")
    ic.add_argument("candidates", help="Path to work/candidates.json")
    ic.add_argument("--limit", type=int, default=16, help="How many top candidates to inspect (default: 16)")
    ic.add_argument("--fb-tab", default=None)
    ic.add_argument("--olx-tab", default=None)
    ic.add_argument("--out", default="work/scripts")
    ic.set_defaults(func=cmd_inspect_cmd)

    an = sub.add_parser("analyze", help="Merge descriptions, detect scams/MDM locks, and generate ranked Markdown report")
    an.add_argument("candidates", help="Path to work/candidates.json")
    an.add_argument("--descriptions", nargs="*", default=[], help="One or more BrowserMCP description dump files")
    an.add_argument("--city", default="mumbai")
    an.add_argument("--top", type=int, default=20, help="Max deals in report table (default: 20)")
    an.add_argument("--ref-year", type=int, default=None, help="Reference year for new-account heuristics")
    an.add_argument("--out", default="work")
    an.add_argument("--json", action="store_true")
    an.set_defaults(func=cmd_analyze)

    sh = sub.add_parser("share-cmd", help="Print BrowserMCP commands to upload the .md report in WhatsApp Web")
    sh.add_argument("report_md", help="Path to generated markdown report")
    sh.add_argument("--tab-id", default=None, help="BrowserMCP Chrome tab ID for WhatsApp Web")
    sh.set_defaults(func=cmd_share_cmd)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
