---
name: mac-ram-hunter
description: >-
  Hunt high-unified-memory Apple Silicon (M1-M6) MacBook, Mac Studio, and Mac mini
  deals on Facebook Marketplace and OLX via BrowserMCP, inspect full descriptions
  to recover hidden RAM and catch scams/MDM locks, rank by price per GB, and
  generate a shareable Markdown report.
---

# mac-ram-hunter Agent Skill

Use this workflow when a user asks to hunt used Apple Silicon Mac deals (MacBook Pro,
Mac Studio, Mac mini, M1–M6) in a city via open Chrome tabs (**BrowserMCP**), ranked
by highest unified memory and lowest price per GB.

## Hard Rules

1. **Read-only browsing:** Never message sellers, place bids, or initiate purchases unless explicitly asked.
2. **Never bypass CAPTCHAs or login walls:** If Facebook or OLX shows a CAPTCHA or login gate, stop immediately and notify the user.
3. **Always open descriptions for top deals:** Never rank a listing as verified from its search card alone — descriptions frequently hide the true RAM (e.g. a 64 GB Mac Studio), disclose **MDM locks**, or expose copy-pasted scam ads.

## 5-Step Workflow

### Step 1: Generate BrowserMCP search scripts
Call BrowserMCP `tab list` to grab the Facebook Marketplace and OLX tab IDs, then generate search commands:
```bash
./mh.sh search-cmd --city mumbai --fb-tab <FB_TAB> --olx-tab <OLX_TAB> --out work/scripts
```
Execute `work/scripts/fb_search.txt` and `work/scripts/olx_search.txt` in BrowserMCP and save their raw outputs to `work/fb_raw.txt` and `work/olx_raw.txt`.

### Step 2: Ingest, deduplicate, and pre-rank candidates
```bash
./mh.sh ingest work/fb_raw.txt work/olx_raw.txt --city mumbai --min-ram 24 --out work
```
This filters out Intel Macs, accessories, and other cities, parses M1–M6 chips & unified RAM without confusing SSD sizes, and writes `work/candidates.json`.

### Step 3: Open top candidates & unknown-RAM Mac Studios to read full descriptions
```bash
./mh.sh inspect-cmd work/candidates.json --limit 16 --fb-tab <FB_TAB> --olx-tab <OLX_TAB> --out work/scripts
```
Run `work/scripts/fb_inspect.txt` (auto-clicks FB "See more") and `work/scripts/olx_inspect.txt` via BrowserMCP, saving outputs to `work/fb_descs.txt` and `work/olx_descs.txt`.

### Step 4: Analyze descriptions, flag scams/MDM locks, and write Markdown report
```bash
./mh.sh analyze work/candidates.json --descriptions work/fb_descs.txt work/olx_descs.txt --city mumbai --out work
```
Inspect `work/mumbai-mac-deals.md` and verify every `VERIFIED`, `CAUTION`, `MDM_LOCKED`, and `LIKELY_SCAM` verdict.

### Step 5: Optional — Share the report on WhatsApp Web
If the user asks to send the `.md` file to a contact whose WhatsApp Web chat is open:
```bash
./mh.sh share-cmd work/mumbai-mac-deals.md --tab-id <WHATSAPP_TAB>
```
Verify the open recipient name in WhatsApp Web before clicking Send.
