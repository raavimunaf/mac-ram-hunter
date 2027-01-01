"""BrowserMCP command generators for FB Marketplace, OLX, and WhatsApp Web sharing."""
from __future__ import annotations

import urllib.parse
from pathlib import Path
from typing import Any

CITY_PRESETS: dict[str, dict[str, Any]] = {
    "mumbai": {
        "fb_slug": "mumbai",
        "olx_slug": "mumbai_g4058997",
        "keywords": [
            "mumbai", "navi mumbai", "thane", "bandra", "andheri", "powai", "goregaon",
            "juhu", "worli", "matunga", "dadar", "mulund", "borivali", "malad", "vashi",
            "nerul", "airoli", "dombivli", "mira road", "chembur", "santacruz", "lower parel",
        ],
    },
    "bengaluru": {
        "fb_slug": "bangalore",
        "olx_slug": "bengaluru_g4058803",
        "keywords": ["bengaluru", "bangalore", "whitefield", "koramangala", "indiranagar", "hsr", "marathahalli", "electronic city"],
    },
    "delhi": {
        "fb_slug": "delhi",
        "olx_slug": "delhi_g4058659",
        "keywords": ["delhi", "new delhi", "gurugram", "gurgaon", "noida", "faridabad", "ghaziabad"],
    },
    "pune": {
        "fb_slug": "pune",
        "olx_slug": "pune_g4059014",
        "keywords": ["pune", "pimpri", "chinchwad", "hinjewadi", "baner", "kothrud", "wakad", "viman nagar"],
    },
    "hyderabad": {
        "fb_slug": "hyderabad",
        "olx_slug": "hyderabad_g4058526",
        "keywords": ["hyderabad", "secunderabad", "gachibowli", "madhapur", "kondapur", "banjara hills", "jubilee hills"],
    },
}

DEFAULT_FB_QUERIES = [
    "mac studio",
    "macbook pro max",
    "macbook 64gb",
    "macbook 32gb",
    "macbook 48gb",
    "macbook 96gb 128gb",
    "mac mini",
]

DEFAULT_OLX_QUERIES = [
    "mac-studio",
    "macbook-pro-max",
    "macbook-64gb",
    "macbook-32gb",
    "macbook-m1-max",
    "macbook-m3-max",
    "macbook-m4-max",
    "mac-mini",
]


def _escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def generate_search_commands(
    *,
    city: str = "mumbai",
    fb_slug: str | None = None,
    olx_slug: str | None = None,
    fb_tab_id: str | None = None,
    olx_tab_id: str | None = None,
    fb_queries: list[str] | None = None,
    olx_queries: list[str] | None = None,
) -> dict[str, str]:
    preset = CITY_PRESETS.get(city.lower(), {})
    fb_city = fb_slug or preset.get("fb_slug") or city.lower()
    olx_city = olx_slug or preset.get("olx_slug") or f"{city.lower()}"

    fb_lines: list[str] = []
    if fb_tab_id:
        fb_lines.append(f"tab select {fb_tab_id}")
    else:
        fb_lines.append("# First run `tab list` and replace <FB_TAB_ID> with your Facebook Marketplace tab ID")
        fb_lines.append("# tab select <FB_TAB_ID>")

    for q in fb_queries or DEFAULT_FB_QUERIES:
        url = f"https://www.facebook.com/marketplace/{fb_city}/search/?query={urllib.parse.quote(q)}"
        js = (
            f"() => ({{ q: '{q}', items: [...document.querySelectorAll('a[href*=\"/marketplace/item/\"]')]"
            ".map(a => ({ href: a.href.split('?')[0], lines: a.innerText.trim().split(/\\n+/) }))"
            ".filter(x => /mac|studio|mini|m[1-6]\\b|apple|ultra|max/i.test(x.lines.join(' '))) })"
        )
        fb_lines.extend([f"goto {url}", "wait 2500", "scroll bottom", "wait 1500", f'eval --max all "{_escape(js)}"'])

    olx_lines: list[str] = []
    if olx_tab_id:
        olx_lines.append(f"tab select {olx_tab_id}")
    else:
        olx_lines.append("# First run `tab list` and replace <OLX_TAB_ID> with your OLX tab ID")
        olx_lines.append("# tab select <OLX_TAB_ID>")

    for q in olx_queries or DEFAULT_OLX_QUERIES:
        url = f"https://www.olx.in/{olx_city}/q-{urllib.parse.quote(q)}"
        js = (
            f"() => ({{ q: 'olx {q}', url: location.href, items: [...document.querySelectorAll('li[data-aut-id=\"itemBox3\"], li[data-aut-id=\"itemBox\"], a[href*=\"/item/\"]')]"
            ".map(el => { const a = el.tagName === 'A' ? el : el.querySelector('a[href*=\"/item/\"]'); "
            "return a ? { href: a.href.split('?')[0], lines: (el.innerText || a.innerText).trim().split(/\\n+/) } : null; }).filter(Boolean) })"
        )
        olx_lines.extend([f"goto {url}", "wait 3000", f'eval --max all "{_escape(js)}"'])

    return {
        "fb_search.txt": "\n".join(fb_lines) + "\n",
        "olx_search.txt": "\n".join(olx_lines) + "\n",
    }


def generate_inspect_commands(
    candidates: list[dict[str, Any]],
    *,
    limit: int = 16,
    fb_tab_id: str | None = None,
    olx_tab_id: str | None = None,
) -> dict[str, str]:
    """Generate BrowserMCP scripts to open top candidates + unknown-RAM listings and read full descriptions."""
    # Prioritize: top price/GB candidates + Mac Studios / unknown-RAM listings
    top = candidates[:limit]
    extra_unknown = [c for c in candidates[limit:] if c.get("ram_gb") is None and c.get("form_factor") == "Mac Studio"][:6]
    chosen = top + extra_unknown

    fb_items = [c for c in chosen if c.get("source") == "FB"]
    olx_items = [c for c in chosen if c.get("source") == "OLX"]

    out: dict[str, str] = {}
    if fb_items:
        lines: list[str] = []
        if fb_tab_id:
            lines.append(f"tab select {fb_tab_id}")
        else:
            lines.append("# tab select <FB_TAB_ID>")
        see_more_js = (
            "() => { [...document.querySelectorAll('div[role=\"button\"], span')]"
            ".filter(el => /^See more$/i.test((el.innerText||'').trim())).forEach(el => el.click()); return true; }"
        )
        read_fb_js = "() => ({ url: location.href, text: (document.querySelector('div[role=\"main\"]') || document.body).innerText.slice(0, 2200) })"
        for c in fb_items:
            lines.extend(
                [
                    f"goto {c['url']}",
                    "wait 2500",
                    f'eval "{_escape(see_more_js)}"',
                    "wait 400",
                    f'eval "{_escape(read_fb_js)}"',
                ]
            )
        out["fb_inspect.txt"] = "\n".join(lines) + "\n"

    if olx_items:
        lines = []
        if olx_tab_id:
            lines.append(f"tab select {olx_tab_id}")
        else:
            lines.append("# tab select <OLX_TAB_ID>")
        read_olx_js = "() => ({ url: location.href, text: document.body.innerText.slice(0, 2200) })"
        for c in olx_items:
            lines.extend([f"goto {c['url']}", "wait 2200", f'eval "{_escape(read_olx_js)}"'])
        out["olx_inspect.txt"] = "\n".join(lines) + "\n"

    return out


def generate_whatsapp_share_commands(file_path: Path, *, tab_id: str | None = None) -> str:
    """Print a safe BrowserMCP snippet to attach and send the Markdown report in an open WhatsApp Web chat."""
    abs_path = str(file_path.resolve())
    lines = [
        "# Open the target chat in WhatsApp Web first, then run:",
        f"tab select {tab_id}" if tab_id else "# tab select <WHATSAPP_TAB_ID>",
        "click getByRole('button', { name: 'Attach' })",
        "wait 600",
        f"upload getByRole('menuitem', {{ name: 'Document' }}) {abs_path}",
        "wait 1500",
        "# Verify the attached filename & recipient before clicking Send:",
        "snapshot -i --depth 4",
        "# click getByRole('button', { name: /Send/i })",
    ]
    return "\n".join(lines) + "\n"
