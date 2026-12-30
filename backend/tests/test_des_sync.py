"""Weekly DES sync (idx_agent/des_sync.py). Offline: a synthetic OJK-style workbook, no network."""

import io
import itertools
import shutil
import string

import openpyxl
import pytest

from idx_agent import des_sync, shariah

REAL = shariah.UNIVERSE_CSV
FILLER = ["".join(p) for p in itertools.product("QXZ", string.ascii_uppercase, string.ascii_uppercase, "Q")][:400]


def workbook(codes_by_sector: dict[str, list[str]], decree="KEP-99/PM.01/2027", tanggal="26 Mei 2027") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["LAMPIRAN:"])
    ws.append(["Nomor", ":", f" {decree}"])
    ws.append(["Tanggal", ":", tanggal])
    ws.append(["DAFTAR EFEK SYARIAH"])
    ws.append(["I.", "Saham yang Diterbitkan Emiten Syariah atau Perusahaan Publik Syariah"])
    n = 0
    ws.append([None, "No.", "Kode Saham", "Nama Penerbit Efek"])
    for c in ("BRIS", "BTPS"):
        n += 1
        ws.append([None, n, c, f"PT {c} Syariah Tbk"])
    ws.append(["II.", "Saham"])
    for letter, (sector, codes) in zip("ABCDEFGHIJKL", codes_by_sector.items()):
        ws.append([None, f"{letter}.", sector])
        for c in codes:
            n += 1
            ws.append([None, n, c, f"PT {c} Tbk"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def official(drop=(), **kw) -> des_sync.DESList:
    """The real universe's DES rows (minus `drop`) plus filler codes, parsed through the real parser."""
    rows = [r for r in shariah.universe().values() if r.des and r.ticker not in drop and r.ticker not in ("BRIS", "BTPS")]
    by_sector = {}
    inv = {v: k for k, v in des_sync.SECTORS.items()}
    for r in rows:
        by_sector.setdefault(inv.get(r.sector, "keuangan").title(), []).append(r.ticker)
    by_sector.setdefault("Teknologi", []).extend(FILLER)
    return des_sync.parse_xlsx(workbook(by_sector, **kw), "test.xlsx")


@pytest.fixture
def csvfile(tmp_path):
    p = tmp_path / "shariah_universe.csv"
    shutil.copy(REAL, p)
    return p


def test_parser_reads_codes_sectors_decree_and_indonesian_date():
    des = official()
    assert des.decree == "KEP-99/PM.01/2027" and str(des.decree_date) == "2027-05-26"
    assert des.stocks["TLKM"][1] == "Infrastructure" and des.stocks["BRIS"][1] == "Financials"
    assert des.stocks["QAAQ"][1] == "Technology" and len(des.stocks) > 400


def test_parser_rejects_a_short_or_broken_file():
    with pytest.raises(des_sync.SyncError):
        des_sync.parse_xlsx(workbook({"Energi": ["ADRO", "PTBA"]}))


def test_links_are_found_newest_first():
    html = ('<a href="/id/kanal/syariah/data-dan-statistik/daftar-efek-syariah/Pages/Daftar-Efek-Syariah-KEP99.aspx">'
            '<a href="/id/kanal/syariah/data-dan-statistik/daftar-efek-syariah/Pages/Daftar-Efek-Syariah-KEP31.aspx">'
            '<a href="/x/Documents/Pages/KEP99/SK DES (Lampiran II).xlsx">')
    assert des_sync.decree_pages(html)[0].endswith("KEP99.aspx")
    assert des_sync.xlsx_links(html) == ["https://ojk.go.id/x/Documents/Pages/KEP99/SK%20DES%20(Lampiran%20II).xlsx"]


def test_new_decree_flips_removed_rows_and_backs_up(csvfile, monkeypatch):
    msg = des_sync.apply(official(drop=("UNVR", "SMGR")), csvfile)
    assert "Left the DES: SMGR, UNVR" in msg
    header, rows = des_sync.read_csv(csvfile)
    by = {r["ticker"]: r for r in rows}
    assert by["UNVR"]["des"] == "0" and by["TLKM"]["des"] == "1" and by["TLKM"]["review_date"] == "2027-05-26"
    assert by["ASII"]["des"] == "0"  # was never on the DES
    assert des_sync.current_decree(header)[0] == "KEP-99/PM.01/2027"
    assert len(list((csvfile.parent / "backups").glob("*.csv"))) == 1
    assert "QAAQ" in (csvfile.parent / "des_codes.txt").read_text()
    assert "up to date" in des_sync.apply(official(drop=("UNVR", "SMGR")), csvfile)  # idempotent


def test_removed_stock_becomes_unbuyable(csvfile, monkeypatch):
    des_sync.apply(official(drop=("KLBF",)), csvfile)
    monkeypatch.setattr(shariah, "UNIVERSE_CSV", csvfile)
    assert not shariah.is_eligible("KLBF")[0] and shariah.is_eligible("TLKM")[0]


def test_older_decree_is_ignored(csvfile):
    des_sync.apply(official(), csvfile)
    before = csvfile.read_text()
    msg = des_sync.apply(official(drop=("TLKM",), decree="KEP-10/D.04/2026", tanggal="20 Mei 2026"), csvfile)
    assert "older" in msg and csvfile.read_text() == before


def test_mass_removal_is_not_applied(csvfile):
    before = csvfile.read_text()
    keep = {"TLKM", "ICBP"}
    drop = [t for t, r in shariah.universe().items() if r.des and t not in keep]
    msg = des_sync.apply(official(drop=drop), csvfile)
    assert "Not applied" in msg and csvfile.read_text() == before
    assert "Updated" in des_sync.apply(official(drop=drop), csvfile, max_removal=1.0)


def test_network_failure_leaves_csv_alone(monkeypatch):
    before = REAL.read_text()

    def boom(client=None):
        raise des_sync.SyncError("OJK site unreachable: test")

    monkeypatch.setattr(des_sync, "fetch_latest", boom)
    monkeypatch.setattr(des_sync, "_status", lambda *a, **k: None)
    assert "failed, CSV unchanged" in des_sync.run(force=True)
    assert REAL.read_text() == before
