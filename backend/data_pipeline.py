"""
Proses upload data penjualan (hasil tarikan SAP) — berjalan di belakang layar.

Alur satu upload (satu baris di tabel data_jobs):
  1. baca file (.csv / .xlsx) -> tampung sementara di transactions_staging
  2. cek kesehatan data:
       - PENGAMAN: revenue suatu channel di bulan yang SUDAH ADA turun > DROP_LIMIT (10%) dibanding data lama
         (dibandingkan pada rentang tanggal yang sama) -> proses DITAHAN, menunggu konfirmasi
       - peringatan: kode branch baru yang tak dikenal, customer baru tanpa Kode C, nama salesperson baru
  3. ganti data: hapus transaksi pada rentang tanggal file, masukkan isi file (anti-dobel)
  4. hitung ulang dashboard: build_analytics.py + build_territory.py --from-db

Dijalankan oleh API sebagai proses terpisah (tidak ikut mati bila request web selesai):
  python data_pipeline.py run <job_id>       # langkah 1-2, lalu 3-4 bila lolos
  python data_pipeline.py apply <job_id>     # lanjutkan job yang ditahan (setelah dikonfirmasi)
"""
import os
import subprocess
import sys
import time
import traceback
from collections import defaultdict
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(HERE, ".env"))
except Exception:
    pass

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

import config
from utils.parser import FileRecords

DROP_LIMIT = 0.10          # turun > 10% -> ditahan
MIN_BASE = 10_000_000      # abaikan pembanding yang terlalu kecil (< Rp 10 jt) agar tak gampang tertahan
UPLOAD_DIR = os.path.join(HERE, "uploads")
ACTIVE = ("queued", "parsing", "applying", "rebuilding")
COLS = ["document_number", "posting_date", "due_date", "customer_code", "customer_name", "item_no",
        "item_description", "kategori", "warehouse_code", "quantity", "unit", "harga_awal", "disc_per_row",
        "harga_jual", "row_total", "disc_for_document", "new_row_total", "slp_name", "branch",
        "status_payment", "sub_item", "year"]


def dsn():
    d = (os.getenv("DATABASE_URL") or "").strip().strip('"').strip("'")
    if not d:
        raise SystemExit("DATABASE_URL belum diisi di backend/.env")
    return d


def connect():
    return psycopg.connect(dsn(), autocommit=True, row_factory=dict_row)


# ------------------------------------------------------------------ job helpers ----
def job_update(conn, job_id, **f):
    f["updated_at"] = "now()"
    sets, vals = [], []
    for k, v in f.items():
        if v == "now()":
            sets.append(f"{k} = now()")
        else:
            sets.append(f"{k} = %s"); vals.append(Jsonb(v) if isinstance(v, (dict, list)) else v)
    conn.execute(f"UPDATE data_jobs SET {', '.join(sets)} WHERE id = %s", vals + [job_id])


def job_log(conn, job_id, msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    conn.execute("UPDATE data_jobs SET log = COALESCE(log,'') || %s || E'\\n', updated_at = now() WHERE id = %s",
                 [line, job_id])


def get_job(conn, job_id):
    return conn.execute("SELECT * FROM data_jobs WHERE id = %s", [job_id]).fetchone()


# ---------------------------------------------------------------- 1. baca file ----
def stage_file(conn, job):
    job_id = job["id"]
    path = os.path.join(UPLOAD_DIR, job["report"]["stored_as"])
    conn.execute("DELETE FROM transactions_staging WHERE job_id = %s", [job_id])
    fr = FileRecords(path)
    n = 0
    collist = ", ".join(["job_id"] + COLS)
    with conn.cursor() as cur:
        with cur.copy(f"COPY transactions_staging ({collist}) FROM STDIN") as cp:
            for rec in fr:
                cp.write_row([job_id] + [rec.get(c) for c in COLS])
                n += 1
                if n % 50000 == 0:
                    job_update(conn, job_id, stage=f"Membaca file... {n:,} baris")
    if fr.read == 0 or n == 0:
        raise ValueError("Tidak ada baris transaksi yang terbaca. Pastikan file berisi kolom 'Posting Date' dan "
                         "'New_Row_Total' seperti format tarikan SAP biasanya.")
    skip_ratio = fr.skipped / fr.read if fr.read else 0
    return {"read": fr.read, "rows": n, "skipped": fr.skipped, "skip_ratio": round(skip_ratio, 4),
            "sheets": fr.sheets, "decimal": fr.decimal}


# ---------------------------------------------------------------- 2. cek data ----
def _month_windows(d_from, d_to, old_max):
    """[(ym, awal, akhir)] tiap bulan dalam rentang file, dipotong s.d. tanggal data lama terakhir."""
    out = []
    cur = date(d_from.year, d_from.month, 1)
    while cur <= d_to:
        nxt = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
        a = max(cur, d_from)
        b = min(nxt - timedelta(days=1), d_to, old_max) if old_max else None
        if b and a <= b:
            out.append((cur.strftime("%Y-%m"), a, b))
        cur = nxt
    return out


def _rev_by_channel(conn, table, a, b, job_id=None):
    where = "posting_date BETWEEN %s AND %s" + (" AND job_id = %s" if job_id else "")
    params = [a, b] + ([job_id] if job_id else [])
    rows = conn.execute(f"SELECT branch, SUM(new_row_total) AS rev FROM {table} WHERE {where} GROUP BY branch",
                        params).fetchall()
    out = defaultdict(float)
    for r in rows:
        out[config.branch_group(r["branch"])] += float(r["rev"] or 0)
    return out


def analyze(conn, job_id, stats):
    rng = conn.execute("SELECT MIN(posting_date) AS a, MAX(posting_date) AS b FROM transactions_staging "
                       "WHERE job_id = %s", [job_id]).fetchone()
    # rentang yang diganti: dari TANGGAL 1 bulan pertama di file s.d. tanggal transaksi terakhir di file
    # (tarikan SAP berbasis bulan -> nota lama di awal bulan yang sudah dibatalkan ikut terhapus)
    d_from, d_to = rng["a"].replace(day=1), rng["b"]
    old_max = conn.execute("SELECT MAX(posting_date) AS m FROM transactions").fetchone()["m"]

    # ringkasan isi file per channel per bulan
    per = conn.execute("SELECT to_char(posting_date,'YYYY-MM') AS ym, branch, SUM(new_row_total) AS rev, "
                       "COUNT(*) AS n FROM transactions_staging WHERE job_id = %s GROUP BY 1, 2", [job_id]).fetchall()
    summary = defaultdict(lambda: defaultdict(float))
    for r in per:
        summary[r["ym"]][config.branch_group(r["branch"])] += float(r["rev"] or 0)

    # PENGAMAN: bandingkan bulan yang sudah ada datanya, pada rentang tanggal yang sama
    drops = []
    for ym, a, b in _month_windows(d_from, d_to, old_max):
        old = _rev_by_channel(conn, "transactions", a, b)
        new = _rev_by_channel(conn, "transactions_staging", a, b, job_id)
        for ch, ov in old.items():
            if ov < MIN_BASE:
                continue
            nv = new.get(ch, 0.0)
            chg = (nv - ov) / ov
            if chg < -DROP_LIMIT:
                drops.append({"bulan": ym, "channel": ch, "lama": round(ov), "baru": round(nv),
                              "persen": round(chg * 100, 1), "rentang": f"{a.isoformat()} s.d. {b.isoformat()}"})

    # peringatan (tidak menahan)
    new_branches = [r["branch"] for r in conn.execute(
        "SELECT DISTINCT s.branch FROM transactions_staging s WHERE s.job_id = %s AND s.branch IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM transactions t WHERE t.branch = s.branch)", [job_id]).fetchall()]
    unknown_branches = [b for b in new_branches if config.branch_group(b) == "OTHER CHANNEL"]
    new_slp = [r["slp_name"] for r in conn.execute(
        "SELECT DISTINCT s.slp_name FROM transactions_staging s WHERE s.job_id = %s AND s.slp_name IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM transactions t WHERE t.slp_name = s.slp_name)", [job_id]).fetchall()]
    no_c = conn.execute(
        "SELECT s.customer_code, MAX(s.customer_name) AS name, SUM(s.new_row_total) AS rev "
        "FROM transactions_staging s WHERE s.job_id = %s AND s.customer_code IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM transactions t WHERE t.customer_code = s.customer_code) "
        "AND NOT EXISTS (SELECT 1 FROM map_customer_c m WHERE m.customer_code = s.customer_code AND m.valid_to IS NULL) "
        "GROUP BY s.customer_code ORDER BY rev DESC", [job_id]).fetchall()

    warnings = []
    if unknown_branches:
        warnings.append({"jenis": "branch_baru", "judul": f"{len(unknown_branches)} kode branch baru belum dikenal "
                         "(masuk ke OTHER CHANNEL)", "isi": unknown_branches[:50]})
    if no_c:
        warnings.append({"jenis": "customer_tanpa_kode_c", "judul": f"{len(no_c)} customer baru belum punya Kode C "
                         "(tampil sebagai 'Tanpa Pemegang')",
                         "isi": [f"{r['customer_code']} · {r['name'] or ''}" for r in no_c[:50]]})
    if new_slp:
        warnings.append({"jenis": "salesperson_baru", "judul": f"{len(new_slp)} nama salesperson baru", "isi": new_slp[:50]})
    if stats["skip_ratio"] > 0.2:
        warnings.append({"jenis": "banyak_dilewati", "judul": f"{stats['skipped']:,} dari {stats['read']:,} baris dilewati "
                         "(nota canceled / nilai 0). Mohon dicek bila tidak wajar.", "isi": []})

    return {"range_from": d_from, "range_to": d_to, "data_lama_s_d": old_max.isoformat() if old_max else None,
            "drops": drops, "warnings": warnings,
            "per_bulan": {ym: {ch: round(v) for ch, v in chs.items()} for ym, chs in sorted(summary.items())}}


# ---------------------------------------------------- 3-4. ganti data & hitung ulang ----
def apply_job(conn, job_id):
    job = get_job(conn, job_id)
    a, b = job["range_from"], job["range_to"]
    job_update(conn, job_id, status="applying", stage=f"Mengganti data {a} s.d. {b}...")
    with conn.transaction():
        deleted = conn.execute("DELETE FROM transactions WHERE posting_date BETWEEN %s AND %s", [a, b]).rowcount
        cl = ", ".join(COLS)
        inserted = conn.execute(f"INSERT INTO transactions ({cl}) SELECT {cl} FROM transactions_staging "
                                f"WHERE job_id = %s", [job_id]).rowcount
        conn.execute("DELETE FROM transactions_staging WHERE job_id = %s", [job_id])
    job_log(conn, job_id, f"Data diganti: {deleted:,} baris lama dihapus, {inserted:,} baris baru dimasukkan "
                          f"(rentang {a} s.d. {b}).")
    rep = dict(job["report"] or {}); rep.update({"deleted": deleted, "inserted": inserted})
    job_update(conn, job_id, report=rep)

    job_update(conn, job_id, status="rebuilding", stage="Menghitung ulang angka dashboard...")
    for step, args in (("Menghitung ulang angka dashboard", ["build_analytics.py", "--source", "db"]),
                       ("Menghitung ulang data wilayah", ["build_territory.py", "--from-db"])):
        job_update(conn, job_id, stage=step + "...")
        p = subprocess.run([sys.executable] + args, cwd=HERE, capture_output=True, text=True,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        tail = "\n".join((p.stdout or "").strip().splitlines()[-8:])
        job_log(conn, job_id, f"{step}: {'selesai' if p.returncode == 0 else 'GAGAL'}\n{tail}")
        if p.returncode != 0:
            err = "\n".join((p.stderr or "").strip().splitlines()[-15:])
            raise RuntimeError(f"{step} gagal.\n{err}")
    job_update(conn, job_id, status="done", stage="Selesai", finished_at="now()")
    _cleanup_file(job)


def _cleanup_file(job):
    try:
        os.remove(os.path.join(UPLOAD_DIR, (job["report"] or {}).get("stored_as", "")))
    except Exception:
        pass


def run_job(job_id):
    conn = connect()
    try:
        job = get_job(conn, job_id)
        job_update(conn, job_id, status="parsing", stage="Membaca file...")
        stats = stage_file(conn, job)
        job_log(conn, job_id, f"File terbaca: {stats['rows']:,} baris dipakai, {stats['skipped']:,} dilewati "
                              f"(sheet: {', '.join(stats['sheets'])}).")
        job_update(conn, job_id, stage="Memeriksa kesehatan data...")
        res = analyze(conn, job_id, stats)
        rep = dict(job["report"] or {}); rep.update(stats); rep.update(
            {k: v for k, v in res.items() if k not in ("range_from", "range_to")})
        job_update(conn, job_id, range_from=res["range_from"], range_to=res["range_to"], n_rows=stats["rows"],
                   n_skipped=stats["skipped"], report=rep)
        if res["drops"]:
            job_update(conn, job_id, status="held", stage="Ditahan: ada penurunan revenue > 10%")
            job_log(conn, job_id, f"DITAHAN: {len(res['drops'])} penurunan revenue > {int(DROP_LIMIT*100)}%. "
                                  "Menunggu konfirmasi.")
            return
        apply_job(conn, job_id)
    except Exception as e:
        _fail(conn, job_id, e)
    finally:
        conn.close()


def resume_job(job_id):
    conn = connect()
    try:
        apply_job(conn, job_id)
    except Exception as e:
        _fail(conn, job_id, e)
    finally:
        conn.close()


def _fail(conn, job_id, e):
    traceback.print_exc()
    try:
        conn.execute("DELETE FROM transactions_staging WHERE job_id = %s", [job_id])
        job_log(conn, job_id, f"GAGAL: {e}")
        job_update(conn, job_id, status="failed", stage=str(e)[:500], finished_at="now()")
        job = get_job(conn, job_id)
        if job:
            _cleanup_file(job)
    except Exception:
        traceback.print_exc()


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("run", "apply"):
        raise SystemExit(__doc__)
    (run_job if sys.argv[1] == "run" else resume_job)(int(sys.argv[2]))
