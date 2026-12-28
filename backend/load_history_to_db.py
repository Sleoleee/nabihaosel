"""
SEKALI SAJA: pindahkan seluruh data mentah dari SQLite laptop (data_local/transactions.db)
ke tabel `transactions` di PostgreSQL (DATABASE_URL). Setelah ini, update data cukup lewat
halaman Upload Data di dashboard, dan laptop tidak lagi menjadi syarat.

  cd backend
  python load_history_to_db.py              # isi tabel transactions (ditolak bila sudah berisi)
  python load_history_to_db.py --replace    # kosongkan tabel transactions dulu, lalu isi ulang

Di akhir, script mencocokkan jumlah baris & total revenue SQLite vs PostgreSQL.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(HERE, ".env"))
except Exception:
    pass

import psycopg

import local_store
from utils.parser import _date_any, _num_any, _to_int

COLS = ["document_number", "posting_date", "due_date", "customer_code", "customer_name", "item_no",
        "item_description", "kategori", "warehouse_code", "quantity", "unit", "harga_awal", "disc_per_row",
        "harga_jual", "row_total", "disc_for_document", "new_row_total", "slp_name", "branch",
        "status_payment", "sub_item", "year"]
NUM = {"harga_awal", "disc_per_row", "harga_jual", "row_total", "disc_for_document", "new_row_total"}
INT = {"document_number", "quantity", "year"}
DATE = {"posting_date", "due_date"}


def conv(c, v):
    if v in (None, ""):
        return None
    if c in NUM:
        return _num_any(v)
    if c in INT:
        return _to_int(_num_any(v) if isinstance(v, str) else v)
    if c in DATE:
        return _date_any(v)
    return str(v)


def main():
    dsn = (os.getenv("DATABASE_URL") or "").strip().strip('"').strip("'")
    if not dsn:
        raise SystemExit("DATABASE_URL belum diisi di backend/.env")
    lite = local_store.connect(); local_store.ensure_schema(lite)
    n_src = local_store.count(lite)
    if not n_src:
        raise SystemExit(f"SQLite kosong: {local_store.db_path()}")
    with psycopg.connect(dsn, autocommit=True) as pg:
        have = pg.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        if have and "--replace" not in sys.argv:
            raise SystemExit(f"Tabel transactions sudah berisi {have:,} baris. Pakai --replace untuk mengisi ulang.")
        if have:
            pg.execute("TRUNCATE transactions")
        print(f"Memindahkan {n_src:,} baris dari {local_store.db_path()} ...")
        n = 0
        with pg.cursor() as cur:
            with cur.copy(f"COPY transactions ({', '.join(COLS)}) FROM STDIN") as cp:
                for r in local_store.iter_rows(lite, cols=COLS):
                    cp.write_row([conv(c, r.get(c)) for c in COLS])
                    n += 1
                    if n % 100000 == 0:
                        print(f"  {n:,} baris...", flush=True)
        # cocokkan
        src_rev = lite.execute("SELECT SUM(CAST(new_row_total AS REAL)) FROM transactions").fetchone()[0] or 0
        dst_n, dst_rev = pg.execute("SELECT COUNT(*), COALESCE(SUM(new_row_total),0) FROM transactions").fetchone()
    lite.close()
    ok = dst_n == n_src and abs(float(dst_rev) - float(src_rev)) <= max(1.0, abs(src_rev) * 1e-9)
    print(f"\nSQLite   : {n_src:,} baris, revenue {src_rev:,.0f}")
    print(f"Database : {dst_n:,} baris, revenue {float(dst_rev):,.0f}")
    print("✓ COCOK. Data historis sudah di database." if ok else "✗ BERBEDA — jangan lanjut, kabari pengembang.")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
