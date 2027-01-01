# mac-ram-hunter

Hunt high-unified-memory Apple Silicon (**M1–M6** MacBook Pro, Mac Studio, and Mac mini) deals on **Facebook Marketplace** and **OLX**, ranked by **price per GB** and memory bandwidth — with automated full-description inspection to recover hidden RAM specs and catch **scams & MDM-locked** machines via **BrowserMCP**.

![mac-ram-hunter workflow](assets/demo.gif)

**Zero external dependencies** — pure Python 3 stdlib + a portable `SKILL.md` for Claude Code, Codex, Antigravity, or Cursor.

## Why?

If you're buying a used Apple Silicon machine for local LLMs, 3D/CAD, or video work, **unified memory (GB)** and **memory bandwidth (GB/s)** matter most — and classifieds are full of traps:

- **Hidden RAM specs:** Sellers often list `"Mac Studio M1 Max"` with no RAM in the title, while the description reveals `64 GB / 2 TB` at a bargain price/GB.
- **Scam & bait ads:** New accounts with 50–100 ads posting copy-pasted AI/eBay spec sheets (sometimes contradicting the title's RAM) at <50% of market value.
- **MDM-locked bargains:** Cheap MacBooks whose descriptions quietly admit `"Laptop is MDM locked"` (corporate remote management).
- **Intel & SSD noise:** Old Touch Bar Intel Macs and 512 GB SSD numbers polluting search results.

`mac-ram-hunter` automates the boring work across your already-logged-in Chrome tabs (via **BrowserMCP**), parses specs without confusing RAM vs. SSD, opens top candidates to read full descriptions + seller history, separates verified bargains from scams/MDM locks, and outputs a clean Markdown buying report (with an optional WhatsApp Web share command).

## Quick Start

```bash
git clone https://github.com/raavimunaf/mac-ram-hunter.git
cd mac-ram-hunter
chmod +x mac_ram_hunter.py mh.sh test.sh demo.sh

# Run the offline end-to-end demo on anonymized sample fixtures
./demo.sh
```

Or install as a CLI command (zero dependencies):

```bash
pip install .
mac-ram-hunter --help
```

## BrowserMCP Setup

Add [Browser MCP](https://browsermcp.io) to your agent's MCP config, connect the Chrome extension, and open Facebook Marketplace + OLX in Chrome:

```json
{
  "mcpServers": {
    "browsermcp": {
      "command": "npx",
      "args": ["-y", "@browsermcp/mcp@latest"]
    }
  }
}
```

## 5-Step Workflow

### 1. Generate BrowserMCP search scripts for your city
Built-in city presets: `mumbai`, `bengaluru`, `delhi`, `pune`, `hyderabad` (or pass `--fb-slug` / `--olx-slug` for any city):

```bash
./mh.sh search-cmd --city mumbai --fb-tab <FB_TAB_ID> --olx-tab <OLX_TAB_ID> --out work/scripts
```

Run `work/scripts/fb_search.txt` and `work/scripts/olx_search.txt` through BrowserMCP and save their raw outputs to `work/fb_raw.txt` and `work/olx_raw.txt`.

### 2. Ingest, filter, and pre-rank by price/GB
```bash
./mh.sh ingest work/fb_raw.txt work/olx_raw.txt --city mumbai --min-ram 24 --out work
```

Filters out Intel Macs, accessories, and other cities, parses M1–M6 chips + unified memory + SSD cleanly, and keeps unknown-RAM Mac Studios for description inspection.

### 3. Generate description-inspection scripts for top candidates
```bash
./mh.sh inspect-cmd work/candidates.json --limit 16 --fb-tab <FB_TAB_ID> --olx-tab <OLX_TAB_ID> --out work/scripts
```

`fb_inspect.txt` automatically clicks Facebook's `"See more"` button before capturing the description and seller profile; `olx_inspect.txt` captures full OLX descriptions, account age, and total ads listed.

### 4. Analyze descriptions, flag scams/MDM locks, and generate the Markdown report
```bash
./mh.sh analyze work/candidates.json \
  --descriptions work/fb_descs.txt work/olx_descs.txt \
  --city mumbai --out work
```

Outputs `work/deals_analyzed.json` and `work/mumbai-mac-deals.md` with:
- **Verified Deals** ranked by lowest `₹/GB` (with bandwidth GB/s, battery health, cycle count, warranty, and recovered hidden RAM)
- **Red-Flag / Scam / MDM-Locked Listings** separated with exact triggered rules (`MDM_LOCKED`, `LIKELY_SCAM`, `CAUTION`)
- **In-person verification checklist** (`profiles status -type enrollment`, Apple serial coverage check, battery cycle inspection)

### 5. Optional — Share the `.md` report in WhatsApp Web
```bash
./mh.sh share-cmd work/mumbai-mac-deals.md --tab-id <WHATSAPP_TAB_ID>
```

## Use as an AI Agent Skill

Drop [skills/mac-ram-hunter/SKILL.md](skills/mac-ram-hunter/SKILL.md) into your agent's skills directory so Claude Code, Codex, Antigravity, or Cursor can run the full BrowserMCP hunt end-to-end.

## Safety & Design

- **Read-only browsing:** never messages sellers, bids, or buys anything.
- **No CAPTCHA bypass:** uses your normal browser session and stops for human intervention if any login wall or CAPTCHA appears.
- **Zero dependencies:** pure Python 3 stdlib, runs anywhere on Linux/macOS.

## Running Tests

```bash
./test.sh
# or: python3 -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
