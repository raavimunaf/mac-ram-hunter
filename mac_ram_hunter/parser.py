"""Apple Silicon (M1-M6) spec parser, price/GB calculator, and candidate ranker."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

VALID_RAM_GB = {8, 16, 18, 24, 32, 36, 48, 64, 96, 128, 192, 256, 512}

# Approximate memory bandwidth (GB/s) for local LLM / GPU workloads
CHIP_BANDWIDTH_GBS: dict[str, int] = {
    "M1": 68,
    "M1 Pro": 200,
    "M1 Max": 400,
    "M1 Ultra": 800,
    "M2": 100,
    "M2 Pro": 200,
    "M2 Max": 400,
    "M2 Ultra": 800,
    "M3": 100,
    "M3 Pro": 150,
    "M3 Max": 400,
    "M3 Ultra": 819,
    "M4": 120,
    "M4 Pro": 273,
    "M4 Max": 546,
    "M4 Ultra": 819,
    "M5": 153,
    "M5 Pro": 300,
    "M5 Max": 546,
    "M5 Ultra": 819,
    "M6": 153,
    "M6 Pro": 300,
    "M6 Max": 546,
    "M6 Ultra": 819,
}

# Conservative India used-market floor prices (INR) by (chip_gen_or_tier, ram_gb)
# Used purely as a heuristic for flagging impossible/bait scam prices (< 50% of floor).
INR_FLOOR_PER_GB: dict[str, int] = {
    "M1": 2400,
    "M1 Pro": 2200,
    "M1 Max": 1900,
    "M1 Ultra": 2200,
    "M2": 2700,
    "M2 Pro": 2600,
    "M2 Max": 2400,
    "M2 Ultra": 2600,
    "M3": 3200,
    "M3 Pro": 3100,
    "M3 Max": 3000,
    "M3 Ultra": 2800,
    "M4": 3200,
    "M4 Pro": 3800,
    "M4 Max": 3100,
    "M4 Ultra": 3500,
    "M5": 4200,
    "M5 Pro": 4500,
    "M5 Max": 4500,
    "M5 Ultra": 4500,
    "M6": 4500,
    "M6 Pro": 5000,
    "M6 Max": 5000,
    "M6 Ultra": 5000,
}

JUNK_OR_INTEL_RE = re.compile(
    r"\b(?:i3|i5|i7|i9|intel|core\s*2|xeon|201[0-9]|touch\s*bar|ipad|iphone|airpods|watch|charger|adapter|cable|sleeve|case|skin|bag|stand|dock|hub|keyboard|mouse|monitor|display\s+and\s+keyboard|imac|server\s+ram|ddr[345]|pc4-|thinkpad|dell|hp\s+prodesk|lenovo|asus|acer|msi)\b",
    re.IGNORECASE,
)

CHIP_RE = re.compile(r"\b(m[1-6])(?:\s+(ultra|max|pro))?\b", re.IGNORECASE)
PRICE_RE = re.compile(r"(?:₹|rs\.?|inr|\$)\s*([\d,]+)", re.IGNORECASE)


@dataclass
class ListingCandidate:
    source: str  # "FB" | "OLX" | "OTHER"
    url: str
    title: str
    location: str
    price: int
    currency: str = "INR"
    form_factor: str = "Unknown"  # Mac Studio | MacBook Pro | MacBook Air | Mac mini
    chip: str | None = None
    ram_gb: int | None = None
    ssd: str | None = None
    price_per_gb: int | None = None
    bandwidth_gbs: int | None = None
    query: str = ""
    raw_text: str = ""
    needs_description_check: bool = False
    description: str = ""
    seller: str = ""
    seller_since: str = ""
    seller_items_listed: int | None = None
    battery_health: str | None = None
    cycle_count: int | None = None
    warranty: str | None = None
    verdict: str = "UNVERIFIED"  # VERIFIED | CAUTION | MDM_LOCKED | LIKELY_SCAM | UNVERIFIED
    risk_flags: list[str] = field(default_factory=list)


def detect_form_factor(text: str) -> str:
    low = text.lower()
    if "mac studio" in low or "macstudio" in low:
        return "Mac Studio"
    if "mac mini" in low or "macmini" in low:
        return "Mac mini"
    if "macbook pro" in low or "mbp" in low:
        return "MacBook Pro"
    if "macbook air" in low or "mba" in low:
        return "MacBook Air"
    if "macbook" in low:
        # Infer Pro when Max/Pro/14"/16" or >=32GB appears
        if re.search(r"\b(pro|max|14\s*(?:inch|\")|16\s*(?:inch|\")|32\s*gb|36\s*gb|48\s*gb|64\s*gb|96\s*gb|128\s*gb)\b", low):
            return "MacBook Pro"
        return "MacBook"
    return "Unknown"


def detect_chip(text: str) -> str | None:
    best: tuple[int, str] | None = None
    tier_rank = {"": 1, "pro": 2, "max": 3, "ultra": 4}
    for m in CHIP_RE.finditer(text):
        gen = m.group(1).upper()
        tier = (m.group(2) or "").lower()
        label = f"{gen} {tier.title()}" if tier else gen
        # Avoid matching "MacBook Pro M1" as "M1 Pro" unless "Pro" comes right after M1
        score = int(gen[1]) * 10 + tier_rank.get(tier, 1)
        if best is None or score > best[0]:
            best = (score, label)
    return best[1] if best else None


def parse_price(lines_or_text: str | list[str], *, min_price: int = 10000) -> tuple[int | None, str]:
    lines = lines_or_text if isinstance(lines_or_text, list) else lines_or_text.splitlines()
    for ln in lines:
        for m in PRICE_RE.finditer(ln):
            val = int(m.group(1).replace(",", ""))
            if val >= min_price:
                cur = "USD" if "$" in m.group(0) else "INR"
                return val, cur
    return None, "INR"


def parse_ram_gb(text: str) -> int | None:
    """Extract unified memory GB cleanly without mistaking 256/512 GB SSD for RAM."""
    # 1. Explicit RAM/memory label after number: "64GB RAM", "96 GB Unified Memory", "512GB of unified memory"
    m = re.search(
        r"\b(8|16|18|24|32|36|48|64|96|128|192|256|512)\s*gb\s*(?:of\s+)?(?:unified\s*)?(?:ram|memory)\b",
        text,
        re.IGNORECASE,
    )
    if m:
        return int(m.group(1))

    # 2. Label before number: "Memory: 64 GB", "RAM - 32GB"
    m = re.search(
        r"\b(?:unified\s*memory|memory|ram)\s*[:\-–]?\s*(8|16|18|24|32|36|48|64|96|128|192|256|512)\s*gb\b",
        text,
        re.IGNORECASE,
    )
    if m:
        return int(m.group(1))

    # 3. RAM/SSD pair: "64gb/1tb", "128gb / 8tb", "24/512", "32gb 512gb ssd", "64 gb 2 tb"
    m = re.search(
        r"\b(8|16|18|24|32|36|48|64|96|128|192|256|512)\s*(?:gb)?\s*(?:[/\-|,]\s*|\s+)(?:256|500|512|1000|1\s*tb|2\s*tb|4\s*tb|8\s*tb|16\s*tb)\b",
        text,
        re.IGNORECASE,
    )
    if m:
        val = int(m.group(1))
        if val in VALID_RAM_GB:
            return val

    # 4. Unambiguous high-RAM sizes (never standard Apple SSD tiers: 18, 24, 32, 36, 48, 64, 96, 192)
    m = re.search(r"\b(18|24|32|36|48|64|96|192)\s*gb\b", text, re.IGNORECASE)
    if m:
        return int(m.group(1))

    return None


def parse_ssd(text: str) -> str | None:
    m = re.search(r"\b(1|2|4|8|16)\s*tb(?:\s*(?:ssd|nvme|storage|hdd))?\b", text, re.IGNORECASE)
    if m:
        return f"{m.group(1)} TB"
    m = re.search(r"\b(256|500|512)\s*(?:gb)?\s*(?:ssd|storage)\b", text, re.IGNORECASE)
    if m:
        return f"{m.group(1)} GB"
    m = re.search(r"\b(?:8|16|18|24|32|36|48|64|96|128)\s*(?:gb)?\s*[/\-]\s*(256|500|512)\b", text, re.IGNORECASE)
    if m:
        return f"{m.group(1)} GB"
    return None


def matches_city(text: str, city_keywords: list[str]) -> bool:
    if not city_keywords:
        return True
    low = text.lower()
    return any(kw.lower() in low for kw in city_keywords)


def ingest_search_dumps(
    raw_inputs: list[Any],
    *,
    city_keywords: list[str] | None = None,
    min_ram: int = 16,
    min_price: int = 10000,
    max_price: int | None = None,
    include_unknown_ram: bool = True,
) -> list[ListingCandidate]:
    """Normalize, deduplicate, filter, and rank raw FB Marketplace & OLX search captures."""
    seen: dict[str, dict[str, Any]] = {}

    for raw in raw_inputs:
        blocks = raw if isinstance(raw, list) else [raw]
        for block in blocks:
            if not isinstance(block, dict):
                continue
            q = str(block.get("q") or block.get("query") or "")
            items = block.get("items") if isinstance(block.get("items"), list) else [block]
            for it in items:
                if not isinstance(it, dict):
                    continue
                href = str(it.get("href") or it.get("url") or "").split("?")[0].strip()
                if not href or href in seen:
                    continue
                lines = it.get("lines")
                if not isinstance(lines, list):
                    lines = [str(it.get("price_text") or ""), str(it.get("title") or ""), str(it.get("location") or "")]
                seen[href] = {"href": href, "q": q, "lines": [str(x).strip() for x in lines if str(x).strip()]}

    out: list[ListingCandidate] = []
    for href, entry in seen.items():
        lines = entry["lines"]
        joined = " | ".join(lines)

        if JUNK_OR_INTEL_RE.search(joined):
            continue
        if city_keywords and not matches_city(joined, city_keywords):
            continue

        form = detect_form_factor(joined)
        chip = detect_chip(joined)
        if form == "Unknown" and chip is None:
            continue

        price, currency = parse_price(lines, min_price=min_price)
        if price is None:
            continue
        if max_price is not None and price > max_price:
            continue

        ram = parse_ram_gb(joined)
        ssd = parse_ssd(joined)
        if ram is not None and ram < min_ram:
            continue
        if ram is None and not include_unknown_ram:
            continue

        src = "FB" if "facebook.com" in href else ("OLX" if "olx." in href else "OTHER")

        # Heuristic title & location extraction from card lines
        non_price = [ln for ln in lines if not re.match(r"^(?:FEATURED|Just listed|TODAY|YESTERDAY|\d+\s+DAYS?\s+AGO|[A-Z]{3}\s+\d+|₹\s*[\d,]+|\$\s*[\d,]+)$", ln, re.I)]
        title = non_price[0] if non_price else joined[:100]
        location = non_price[-1] if len(non_price) >= 2 else ""

        ppgb = round(price / ram) if ram else None
        bw = CHIP_BANDWIDTH_GBS.get(chip) if chip else None
        needs_desc = (ram is None) or (form == "Mac Studio") or (ram >= 24)

        out.append(
            ListingCandidate(
                source=src,
                url=href,
                title=title[:160],
                location=location[:80],
                price=price,
                currency=currency,
                form_factor=form,
                chip=chip,
                ram_gb=ram,
                ssd=ssd,
                price_per_gb=ppgb,
                bandwidth_gbs=bw,
                query=entry["q"],
                raw_text=joined,
                needs_description_check=needs_desc,
            )
        )

    out.sort(key=lambda c: (c.price_per_gb if c.price_per_gb is not None else 10**9, -(c.ram_gb or 0), c.price))
    return out


def parse_browsermcp_dump_file(path: Path) -> list[Any]:
    """Read either clean JSON or raw BrowserMCP output containing one JSON block per line."""
    text = path.read_text(encoding="utf-8").strip()
    try:
        return [json.loads(text)]
    except json.JSONDecodeError:
        blocks: list[Any] = []
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                try:
                    blocks.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        if not blocks:
            raise ValueError(f"Could not parse JSON blocks from {path}")
        return blocks


def candidates_to_dicts(cands: list[ListingCandidate]) -> list[dict[str, Any]]:
    return [asdict(c) for c in cands]
