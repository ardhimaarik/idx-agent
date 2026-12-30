"""Weekly sync of plan/shariah_universe.csv with the official OJK Daftar Efek Syariah (DES).

Deterministic: no LLM. Steps:
  1. Read OJK's DES page and take the newest decree page (they are listed newest first).
  2. Download that decree's .xlsx attachment and parse every stock (code, name, sector heading).
  3. Compare with the CSV and update `des`, `name`, `sector`, `verified`, `review_date` for the rows you track.
     New DES stocks are not added as rows (the universe stays yours to curate); all codes go to plan/des_codes.txt.

Safety rails:
  - parse sanity: at least MIN_CODES stocks and a decree number, or nothing is written;
  - never applies a decree older than the one already in the file;
  - refuses (alerts only) if more than MAX_REMOVAL_SHARE of the tracked DES rows would drop out at once;
  - backs up the old CSV to plan/backups/ and writes atomically.
A row flipped to des=0 is blocked for new buys by the guards immediately, and plan.run_checks raises a
DES_EXIT sell proposal (which still needs your approval unless AUTOPILOT is on).

The `jii70` column is not touched: idx.co.id blocks scripted downloads, so update it by hand each May/November.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import re
import shutil
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote, urljoin

import httpx
import openpyxl

from . import shariah
from .config import get_settings
from .db import add_alert, now_wib

log = logging.getLogger(__name__)

BASE = "https://ojk.go.id"
LISTING_URL = f"{BASE}/id/kanal/syariah/data-dan-statistik/daftar-efek-syariah/Default.aspx"
UA = "Mozilla/5.0 (compatible; idx-agent-des-sync/1.0)"
MIN_CODES = 300
MAX_REMOVAL_SHARE = 0.25
FIELDS = ["ticker", "name", "sector", "des", "jii70", "verified", "review_date"]

SECTORS = {"energi": "Energy", "barang baku": "Basic Materials", "perindustrian": "Industrials",
           "barang konsumen primer": "Consumer Non-Cyclicals", "barang konsumen non-primer": "Consumer Cyclicals",
           "kesehatan": "Healthcare", "keuangan": "Financials", "properti dan real estate": "Properties & Real Estate",
           "teknologi": "Technology", "infrastruktur": "Infrastructure",
           "transportasi dan logistik": "Transportation & Logistic", "perusahaan publik": "Public Company"}


MONTHS = {m: i for i, names in enumerate(
    [("januari", "january", "jan"), ("februari", "february", "feb"), ("maret", "march", "mar"),
     ("april", "apr"), ("mei", "may"), ("juni", "june", "jun"), ("juli", "july", "jul"),
     ("agustus", "august", "agu", "aug"), ("september", "sep"), ("oktober", "october", "okt", "oct"),
     ("november", "nov"), ("desember", "december", "des", "dec")], start=1) for m in names}


def parse_date(v) -> date | None:
    """datetime cell, ISO text, or Indonesian/English text such as '21 Mei 2026'."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    text = str(v or "").strip()
    if m := re.search(r"(\d{4})-(\d{2})-(\d{2})", text):
        return date(int(m[1]), int(m[2]), int(m[3]))
    if (m := re.search(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", text)) and m[2].lower() in MONTHS:
        return date(int(m[3]), MONTHS[m[2].lower()], int(m[1]))
    return None


def decree_year(decree: str) -> int | None:
    m = re.search(r"/(\d{4})$", decree.strip())
    return int(m.group(1)) if m else None


class SyncError(Exception):
    pass


@dataclass
class DESList:
    decree: str
    decree_date: date | None
    source: str
    stocks: dict[str, tuple[str, str]]  # code -> (name, sector)


@dataclass
class Diff:
    removed: list[str] = field(default_factory=list)  # tracked rows leaving DES (des 1 -> 0)
    restored: list[str] = field(default_factory=list)  # tracked rows back on DES (des 0 -> 1)
    renamed: list[str] = field(default_factory=list)
    resector: list[str] = field(default_factory=list)
    not_tracked: int = 0  # DES stocks with no row in the CSV

    @property
    def changed(self) -> bool:
        return bool(self.removed or self.restored or self.renamed or self.resector)


# ---------------------------------------------------------------- fetch + parse

def _get(client: httpx.Client, url: str) -> httpx.Response:
    r = client.get(url)
    r.raise_for_status()
    return r


def decree_pages(html: str) -> list[str]:
    """Decree page URLs in page order (OJK lists the newest first)."""
    out = []
    for href in re.findall(r'href="([^"]+\.aspx)"', html, re.I):
        if "/daftar-efek-syariah/Pages/" in href and href not in out:
            out.append(urljoin(BASE, href))
    return out


def xlsx_links(html: str) -> list[str]:
    out = []
    for href in re.findall(r'href="([^"]+\.xlsx)"', html, re.I):
        url = urljoin(BASE, quote(href, safe="/:%()"))
        if url not in out:
            out.append(url)
    return out


def parse_xlsx(content: bytes, source: str = "") -> DESList:
    wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    decree, decree_date, stocks = "", None, {}
    sector = "Financials"  # section I: Shariah issuers (Shariah banks, insurers)
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            cells = [c for c in row if c not in (None, "")]
            strs = [str(c).strip() for c in cells]
            if not strs:
                continue
            if strs[0].lower() == "nomor" and not decree:
                m = re.search(r"KEP-[\w./-]+", " ".join(strs))
                decree = m.group(0) if m else ""
            elif strs[0].lower() == "tanggal" and decree_date is None:
                decree_date = parse_date(cells[-1])
            if len(strs) >= 2 and strs[1].lower() in SECTORS:
                sector = SECTORS[strs[1].lower()]
                continue
            for i in range(len(strs) - 1):
                if re.fullmatch(r"\d+", strs[i]) and re.fullmatch(r"[A-Z]{4}", strs[i + 1]):
                    stocks[strs[i + 1]] = (strs[i + 2] if i + 2 < len(strs) else "", sector)
                    break
    if "SPOT" in stocks:  # Sofyan Hotel is a Shariah issuer (section I) but a hotel company
        stocks["SPOT"] = (stocks["SPOT"][0], "Consumer Cyclicals")
    if len(stocks) < MIN_CODES:
        raise SyncError(f"parsed only {len(stocks)} stocks from {source or 'the file'} (expected ≥{MIN_CODES})")
    if not decree:
        raise SyncError(f"no decree number found in {source or 'the file'}")
    return DESList(decree, decree_date, source, stocks)


def fetch_latest(client: httpx.Client | None = None) -> DESList:
    own = client is None
    client = client or httpx.Client(headers={"User-Agent": UA}, timeout=60, follow_redirects=True)
    try:
        pages = decree_pages(_get(client, LISTING_URL).text)
        if not pages:
            raise SyncError("no decree pages found on the OJK DES page (layout changed?)")
        page = pages[0]
        links = xlsx_links(_get(client, page).text)
        if not links:
            raise SyncError(f"no .xlsx attachment on {page}")
        errors = []
        for url in links:
            try:
                return parse_xlsx(_get(client, url).content, url)
            except Exception as e:  # noqa: BLE001 — try the next attachment
                errors.append(f"{url}: {e}")
        raise SyncError("could not parse any attachment: " + "; ".join(errors))
    except httpx.HTTPError as e:
        raise SyncError(f"OJK site unreachable: {e}") from e
    finally:
        if own:
            client.close()


# ---------------------------------------------------------------- compare + write

def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    lines = path.read_text().splitlines(keepends=True)
    header = [ln for ln in lines if ln.lstrip().startswith("#")]
    rows = list(csv.DictReader(ln for ln in lines if ln.strip() and not ln.lstrip().startswith("#")))
    return header, rows


def current_decree(header: list[str]) -> tuple[str, date | None]:
    text = "".join(header)
    m = re.search(r"des_decree:\s*(KEP-[\w./-]+)", text) or re.search(r"(KEP-[\w./-]+)", text)
    d = re.search(r"des_date:\s*(\d{4}-\d{2}-\d{2})", text)
    return (m.group(1).rstrip(".,") if m else "", date.fromisoformat(d.group(1)) if d else None)


def diff(rows: list[dict], des: DESList) -> Diff:
    out = Diff()
    tracked = set()
    for r in rows:
        t = r["ticker"].strip().upper()
        tracked.add(t)
        was = r.get("des", "").strip() == "1"
        now = t in des.stocks
        if was and not now:
            out.removed.append(t)
        elif now and not was:
            out.restored.append(t)
        if now:
            name, sector = des.stocks[t]
            if name and name != r.get("name", "").strip():
                out.renamed.append(t)
            if sector != r.get("sector", "").strip():
                out.resector.append(t)
    out.not_tracked = len(set(des.stocks) - tracked)
    return out


def updated_rows(rows: list[dict], des: DESList) -> list[dict]:
    review = (des.decree_date or now_wib().date()).isoformat()
    out = []
    for r in rows:
        t = r["ticker"].strip().upper()
        r = {k: (r.get(k) or "").strip() for k in FIELDS} | {"ticker": t}
        if t in des.stocks:
            name, sector = des.stocks[t]
            r.update(name=name or r["name"], sector=sector, des="1")
        else:
            r["des"] = "0"
        r.update(verified="1", review_date=review)
        out.append(r)
    return out


def header_for(des: DESList) -> str:
    return (f"# Shariah universe, synced automatically from the OJK Daftar Efek Syariah (see idx_agent/des_sync.py).\n"
            f"# des_decree: {des.decree}\n"
            f"# des_date: {des.decree_date.isoformat() if des.decree_date else ''}\n"
            f"# des_source: {des.source}\n"
            f"# des_count: {len(des.stocks)}\n"
            "# des=1 -> on DES. A row that drops to des=0 is blocked for buys and gets a DES_EXIT sell proposal.\n"
            "# jii70 is maintained by hand (idx.co.id blocks scripts): update it each May/November.\n"
            "# Add a row to make another DES stock tradeable; the full DES code list is in plan/des_codes.txt.\n")


def write(path: Path, des: DESList, rows: list[dict]) -> Path:
    backups = path.parent / "backups"
    backups.mkdir(exist_ok=True)
    backup = backups / f"{path.stem}-{now_wib():%Y%m%d-%H%M%S}.csv"
    if path.exists():
        shutil.copy2(path, backup)
    buf = io.StringIO()
    buf.write(header_for(des))
    w = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    w.writeheader()
    w.writerows(sorted(rows, key=lambda r: r["ticker"]))
    tmp = path.with_suffix(".tmp")
    tmp.write_text(buf.getvalue())
    tmp.replace(path)
    codes = path.parent / "des_codes.txt"
    codes.write_text(f"# OJK DES {des.decree} ({des.decree_date}), {len(des.stocks)} stocks\n"
                     + "\n".join(sorted(des.stocks)) + "\n")
    return backup


def _status(path: Path, **kw) -> None:
    f = path.parent / ".des_sync.json"
    try:
        f.write_text(json.dumps({"checked_at": now_wib().isoformat(), **kw}, default=str, indent=1))
    except OSError:
        pass


def last_status(path: Path | None = None) -> dict:
    f = (path or shariah.UNIVERSE_CSV).parent / ".des_sync.json"
    try:
        return json.loads(f.read_text())
    except (OSError, ValueError):
        return {}


def apply(des: DESList, path: Path | None = None, dry_run: bool = False,
          max_removal: float = MAX_REMOVAL_SHARE) -> str:
    """Compare a parsed DES list with the CSV and (unless dry_run / unsafe) write the update."""
    path = path or shariah.UNIVERSE_CSV
    header, rows = read_csv(path)
    cur, cur_date = current_decree(header)
    older = (des.decree_date < cur_date) if (cur_date and des.decree_date) else (
        (decree_year(des.decree) or 9999) < (decree_year(cur) or 0))
    if older:
        msg = (f"DES sync: OJK's newest file ({des.decree}, {des.decree_date}) is older than the CSV's "
               f"({cur}, {cur_date}); nothing changed.")
        _status(path, ok=True, decree=cur, result=msg)
        return msg
    d = diff(rows, des)
    same_decree = des.decree == cur
    if not d.changed and same_decree and cur_date:
        msg = f"DES sync: up to date with {des.decree} ({len(des.stocks)} stocks)."
        _status(path, ok=True, decree=des.decree, result=msg)
        return msg

    lines = [f"🕌 DES sync: {des.decree} ({des.decree_date}, {len(des.stocks)} stocks)"
             + ("" if same_decree else f" replaces {cur or 'the previous list'}")]
    if d.removed:
        lines.append(f"⛔ Left the DES: {', '.join(d.removed)} → buys blocked; held positions get a DES_EXIT proposal.")
    if d.restored:
        lines.append(f"✅ Back on the DES: {', '.join(d.restored)}")
    if d.renamed:
        lines.append(f"✏️ Name updated: {', '.join(d.renamed)}")
    if d.resector:
        lines.append(f"🏷 Sector updated: {', '.join(d.resector)}")
    lines.append(f"{d.not_tracked} other DES stocks are not in your universe (see plan/des_codes.txt).")

    on_des = sum(1 for r in rows if r.get("des", "").strip() == "1")
    if on_des and len(d.removed) / on_des > max_removal:
        lines.append(f"🚫 Not applied: {len(d.removed)} of {on_des} tracked DES rows would drop out at once "
                     f"(limit {max_removal:.0%}). Check the OJK file by hand, then run "
                     "`uv run idx-agent des-sync --force`.")
        msg = "\n".join(lines)
        add_alert(msg, "warn")
        _status(path, ok=False, decree=cur, result=msg)
        return msg
    if dry_run:
        lines.append("(dry run: nothing written)")
        return "\n".join(lines)
    backup = write(path, des, updated_rows(rows, des))
    lines.append(f"Updated {path.name} (backup: plan/backups/{backup.name}).")
    msg = "\n".join(lines)
    add_alert(msg, "warn" if d.removed else "info")
    _status(path, ok=True, decree=des.decree, result=msg)
    return msg


def run(dry_run: bool = False, force: bool = False) -> str:
    """Scheduled weekly job. Network or parse problems only alert; they never change the CSV."""
    if not get_settings().des_sync_enabled and not force:
        return "DES sync disabled (DES_SYNC_ENABLED=false)."
    try:
        des = fetch_latest()
    except SyncError as e:
        msg = f"⚠️ DES sync failed, CSV unchanged: {e}"
        add_alert(msg, "warn")
        _status(shariah.UNIVERSE_CSV, ok=False, result=msg)
        return msg
    return apply(des, dry_run=dry_run, max_removal=1.0 if force else MAX_REMOVAL_SHARE)
