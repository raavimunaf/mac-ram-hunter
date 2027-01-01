"""Description enrichment, scam/MDM risk detection, and Markdown report rendering."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from .parser import CHIP_BANDWIDTH_GBS, INR_FLOOR_PER_GB, detect_chip, detect_form_factor, parse_ram_gb, parse_ssd

MDM_LOCK_RE = re.compile(
    r"\b(?:mdm\s*lock(?:ed)?|remote\s*management|dep\s*enrolled|activation\s*lock(?:ed)?|icloud\s*lock(?:ed)?|mdm\s*bypass|bypassed\s*mdm|do\s+not\s+reset|don't\s+reset)\b",
    re.IGNORECASE,
)

BOILERPLATE_SCAM_RE = re.compile(
    r"(?:Computers/Tablets\s*&\s*Networking\s*>|An item that has been previously used|Listings vary between|Memory ceiling:\s*\d+GB is cited)",
    re.IGNORECASE,
)

BATTERY_RE = re.compile(r"(?:battery\s*health|bh)\s*[:\-–]?\s*(\d{2,3}\s*%?)|(\d{2,3}%)\s*(?:\+\s*)?(?:battery|bh)", re.IGNORECASE)
CYCLES_RE = re.compile(r"(?:cycle\s*count|cycles|cc)\s*[:\-–]?\s*(\d{1,4})\b|\b(\d{2,4})\s*(?:battery\s*)?cycles\b", re.IGNORECASE)
WARRANTY_RE = re.compile(
    r"(apple\s*care\+?(?:\s*(?:warranty\s*)?(?:till|until|upto|valid)?\s*[a-z0-9 ,]{0,24})?|apple\s*warranty(?:\s*(?:till|until|upto)?\s*[a-z0-9 ,]{0,24})?|sealed\s*pack|\d+\s*month[s]?\s*(?:store|seller)\s*warranty)",
    re.IGNORECASE,
)


def _extract_seller_meta(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {"seller": "", "seller_since": "", "seller_items_listed": None}

    # OLX pattern: "Posted By\n<Name>\nMember since <Date>\n<N>\nItems listed"
    m_olx = re.search(
        r"Posted By\s*\n?\s*([^\n]+)\s*\nMember since\s+([^\n]+)(?:\s*\n(\d+)\s*\nItems listed)?",
        text,
        re.IGNORECASE,
    )
    if m_olx:
        out["seller"] = m_olx.group(1).strip()
        out["seller_since"] = m_olx.group(2).strip()
        if m_olx.group(3):
            out["seller_items_listed"] = int(m_olx.group(3))
        return out

    # FB Marketplace pattern: "Seller details\n<Name>\n...Joined Facebook in <YYYY>"
    m_fb = re.search(r"Seller details\s*\n([^\n]+)\n(?:[^\n]*\n){0,2}Joined Facebook in\s+(\d{4})", text, re.IGNORECASE)
    if m_fb:
        out["seller"] = m_fb.group(1).strip()
        out["seller_since"] = f"FB {m_fb.group(2)}"
    return out


def _extract_clean_description(source: str, full_text: str) -> str:
    if source == "OLX":
        m = re.search(r"Description\s*\n(.*?)(?:\n₹\s*[\d,]|\nPosted By|\nAD ID\b)", full_text, re.S)
        if m:
            return m.group(1).strip()[:1200]
    elif source == "FB":
        m = re.search(r"Details\s*\n(.*?)(?:\nMumbai, MH|\nLocation is approximate|\nSeller information)", full_text, re.S)
        if m:
            return m.group(1).strip()[:1200]
    return full_text[:800].strip()


def _is_very_new_account(seller_since: str, *, reference_year: int | None = None) -> bool:
    if not seller_since:
        return False
    low = seller_since.lower()
    if any(k in low for k in ("day ago", "days ago", "today", "yesterday", "week ago", "weeks ago")):
        return True
    ref_yr = reference_year or dt.date.today().year
    # Matches "Dec 2026" when current date is Jan 2027, or current year
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+(\d{4})\b", low)
    if m:
        yr = int(m.group(2))
        if yr >= ref_yr:
            return True
        if yr == ref_yr - 1 and m.group(1) in ("nov", "dec"):
            return True
    return False


def analyze_listing(
    cand: dict[str, Any],
    desc_page_text: str | None = None,
    *,
    reference_year: int | None = None,
) -> dict[str, Any]:
    """Enrich a candidate listing with full description parsing and scam/MDM risk verdicts."""
    item = dict(cand)
    risks: list[str] = []

    if desc_page_text:
        clean_desc = _extract_clean_description(item.get("source", ""), desc_page_text)
        item["description"] = clean_desc
        meta = _extract_seller_meta(desc_page_text)
        item.update({k: v for k, v in meta.items() if v is not None and v != ""})

        # Recover hidden specs from description when missing in card title
        title_ram = item.get("ram_gb")
        desc_ram = parse_ram_gb(clean_desc)
        if title_ram is None and desc_ram is not None:
            item["ram_gb"] = desc_ram
            item["recovered_ram_from_desc"] = True
        elif title_ram is not None and desc_ram is not None and desc_ram != title_ram:
            # e.g., title says 96 GB while copied spec sheet says 512 GB
            if max(title_ram, desc_ram) >= 2 * min(title_ram, desc_ram):
                risks.append(f"RAM mismatch: title says {title_ram}GB vs description says {desc_ram}GB")

        if not item.get("chip"):
            item["chip"] = detect_chip(clean_desc)
        if item.get("form_factor") in (None, "Unknown"):
            item["form_factor"] = detect_form_factor(clean_desc)
        if not item.get("ssd"):
            item["ssd"] = parse_ssd(clean_desc)

        # Battery, cycle count, warranty
        bm = BATTERY_RE.search(clean_desc)
        if bm:
            val = (bm.group(1) or bm.group(2) or "").strip()
            item["battery_health"] = val if val.endswith("%") else f"{val}%"
        cm = CYCLES_RE.search(clean_desc)
        if cm:
            cycles = int(cm.group(1) or cm.group(2))
            item["cycle_count"] = cycles
            if cycles >= 450:
                risks.append(f"High battery cycle count ({cycles} cycles)")
        wm = WARRANTY_RE.search(clean_desc)
        if wm:
            item["warranty"] = re.sub(r"\s+", " ", wm.group(1)).strip()

        # Recompute price/GB and bandwidth after enrichment
        if item.get("ram_gb") and item.get("price"):
            item["price_per_gb"] = round(item["price"] / item["ram_gb"])
        if item.get("chip"):
            item["bandwidth_gbs"] = CHIP_BANDWIDTH_GBS.get(item["chip"])

        # Hard check 1: MDM / Activation Lock
        if MDM_LOCK_RE.search(clean_desc):
            risks.append("MDM / Activation lock disclosed in description")
            item["risk_flags"] = risks
            item["verdict"] = "MDM_LOCKED"
            return item

        # Hard check 2: Scraped eBay / generic AI spec-sheet boilerplate
        if BOILERPLATE_SCAM_RE.search(clean_desc):
            risks.append("Copy-pasted eBay/generic spec-sheet boilerplate")

        # Hard check 3: Brand-new seller account with bulk listings
        listed_n = item.get("seller_items_listed")
        new_acct = _is_very_new_account(str(item.get("seller_since") or ""), reference_year=reference_year)
        if new_acct and listed_n is not None and listed_n >= 35:
            risks.append(f"New account ({item.get('seller_since')}) with {listed_n} bulk listings")
        elif listed_n is not None and listed_n >= 80 and str(item.get("seller") or "").lower() in ("olx user", ""):
            risks.append(f"Generic 'OLX User' account with {listed_n} listings")

        # Hard check 4: Impossible price anomaly vs conservative INR market floor
        ppgb = item.get("price_per_gb")
        chip = item.get("chip")
        if item.get("currency", "INR") == "INR" and ppgb and chip in INR_FLOOR_PER_GB:
            floor = INR_FLOOR_PER_GB[chip]
            if ppgb < floor * 0.58:
                risks.append(f"Suspiciously cheap: ₹{ppgb:,}/GB (<58% of typical ₹{floor:,}/GB floor for {chip})")

        # Classify verdict
        scam_signals = sum(
            1
            for r in risks
            if any(k in r for k in ("Suspiciously cheap", "New account", "Generic 'OLX User'", "boilerplate", "RAM mismatch"))
        )
        if scam_signals >= 2 or (any("Suspiciously cheap" in r for r in risks) and (new_acct or (listed_n or 0) >= 40)):
            item["verdict"] = "LIKELY_SCAM"
        elif risks:
            item["verdict"] = "CAUTION"
        else:
            item["verdict"] = "VERIFIED"
        item["risk_flags"] = risks
        return item

    # Uninspected candidate (card-only)
    if item.get("currency", "INR") == "INR" and item.get("price_per_gb") and item.get("chip") in INR_FLOOR_PER_GB:
        floor = INR_FLOOR_PER_GB[item["chip"]]
        if item["price_per_gb"] < floor * 0.58:
            risks.append(f"Card price ₹{item['price_per_gb']:,}/GB far below typical {item['chip']} floor — inspect description!")
    item["risk_flags"] = risks
    item["verdict"] = "UNVERIFIED"
    return item


def merge_and_analyze(
    candidates: list[dict[str, Any]],
    descriptions: list[dict[str, Any]] | None = None,
    *,
    reference_year: int | None = None,
) -> list[dict[str, Any]]:
    desc_by_url: dict[str, str] = {}
    for d in descriptions or []:
        u = str(d.get("url") or d.get("href") or "").split("?")[0].strip()
        txt = str(d.get("text") or d.get("description") or "")
        if u and txt:
            desc_by_url[u] = txt

    analyzed = [
        analyze_listing(c, desc_by_url.get(str(c.get("url") or "").split("?")[0].strip()), reference_year=reference_year)
        for c in candidates
    ]
    verdict_order = {"VERIFIED": 0, "CAUTION": 1, "UNVERIFIED": 2, "MDM_LOCKED": 3, "LIKELY_SCAM": 4}
    analyzed.sort(
        key=lambda x: (
            verdict_order.get(x.get("verdict", "UNVERIFIED"), 9),
            x.get("price_per_gb") if x.get("price_per_gb") is not None else 10**9,
            -(x.get("ram_gb") or 0),
            x.get("price") or 10**9,
        )
    )
    return analyzed


def _fmt_price(price: int, currency: str) -> str:
    if currency == "USD":
        return f"${price:,}"
    return f"₹{price:,}"


def render_report_markdown(
    analyzed: list[dict[str, Any]],
    *,
    city: str = "Mumbai",
    top_n: int = 20,
) -> str:
    good = [x for x in analyzed if x.get("verdict") in ("VERIFIED", "CAUTION") and x.get("ram_gb")]
    unverified = [x for x in analyzed if x.get("verdict") == "UNVERIFIED" and x.get("ram_gb")]
    flagged = [x for x in analyzed if x.get("verdict") in ("LIKELY_SCAM", "MDM_LOCKED")]

    primary = good if good else unverified
    lines = [
        f"# Best High-RAM Apple Silicon Mac Deals in {city.title()}",
        "",
        f"*Analyzed {len(analyzed)} listings: **{len(good)} description-verified**, {len(unverified)} uninspected, **{len(flagged)} red-flagged (scam/MDM)**.*",
        "",
        "## Top Deals (Ranked by Lowest Price / GB Unified Memory)",
        "",
        "| Rank | Source | Model & Chip | RAM | SSD | Price | **Price / GB** | BW | Verdict / Notes | Link |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for idx, x in enumerate(primary[:top_n], 1):
        cur = x.get("currency", "INR")
        model = f"{x.get('form_factor', 'Mac')} {x.get('chip') or ''}".strip()
        ram = f"**{x['ram_gb']} GB**" if x.get("ram_gb") else "?GB"
        ssd = x.get("ssd") or "-"
        p_str = _fmt_price(x["price"], cur)
        ppgb_str = f"**{_fmt_price(x['price_per_gb'], cur)}/GB**" if x.get("price_per_gb") else "-"
        bw = f"{x['bandwidth_gbs']} GB/s" if x.get("bandwidth_gbs") else "-"
        notes: list[str] = []
        if x.get("seller"):
            notes.append(x["seller"])
        if x.get("warranty"):
            notes.append(x["warranty"])
        if x.get("battery_health"):
            notes.append(f"BH {x['battery_health']}")
        if x.get("recovered_ram_from_desc"):
            notes.append("RAM from desc")
        if x.get("risk_flags"):
            notes.append("⚠ " + "; ".join(x["risk_flags"]))
        note_str = " · ".join(notes).replace("|", "/")[:110] or x.get("verdict", "")
        lines.append(
            f"| {idx} | {x.get('source')} | {model} | {ram} | {ssd} | {p_str} | {ppgb_str} | {bw} | {note_str} | [Open]({x['url']}) |"
        )

    if flagged:
        lines.extend(["", "## Red-Flag / Scam / MDM-Locked Listings Caught (AVOID)", ""])
        for x in flagged:
            cur = x.get("currency", "INR")
            p_str = _fmt_price(x["price"], cur)
            ram = f"{x['ram_gb']}GB" if x.get("ram_gb") else "?GB"
            reasons = "; ".join(x.get("risk_flags", []))
            lines.append(
                f"- **[{x['verdict']}]** [{x.get('source')} {x.get('title', '')[:70]}]({x['url']}) — {p_str} ({ram}) — {reasons}"
            )

    lines.extend(
        [
            "",
            "## Quick In-Person Buying Checklist",
            "1. **Check MDM / DEP lock** in Terminal: `profiles status -type enrollment` (must show `No` for both).",
            "2. **Check real specs & battery** in `About This Mac` + `System Information -> Power`.",
            "3. **Verify warranty** live at `checkcoverage.apple.com` with the serial number inside macOS.",
            "4. **Never pay advance/courier fees** — inspect and pay in person.",
            "",
        ]
    )
    return "\n".join(lines)
