"""
Salin SELURUH isi tabel dari Supabase ke PostgreSQL (laptop / server TPF), lalu cek kecocokan.

  cd backend
  python migrate_from_supabase.py                    # siapkan skema + salin semua tabel + cek
  python migrate_from_supabase.py --check            # hanya cek kecocokan (tidak menyalin)
  python migrate_from_supabase.py --skip transactions upload_history   # lewati tabel tertentu
  python migrate_from_supabase.py --only target_c map_c_salesperson    # salin tabel tertentu saja

Butuh di backend/.env:
  SUPABASE_URL, SUPABASE_SERVICE_KEY   (sumber; sama seperti sekarang)
  DATABASE_URL                         (tujuan)

Tabel tujuan DIKOSONGKAN dulu lalu diisi ulang, supaya isinya persis sama dengan Supabase.
Supabase TIDAK diubah sama sekali (hanya dibaca).
"""
import os
import sys
import json
import argparse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except Exception:
    pass

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

import setup_postgres

PAGE = 1000

# Tipe kolom dari spesifikasi OpenAPI Supabase -> tipe PostgreSQL (utk kolom yang belum ada di skema lokal)
_TYPE = {"text": "text", "character varying": "text", "integer": "integer", "bigint": "bigint", "smallint": "smallint",
         "numeric": "numeric", "double precision": "double precision", "real": "real", "boolean": "boolean",
         "date": "date", "timestamp with time zone": "timestamptz", "timestamp without time zone": "timestamp",
         "jsonb": "jsonb", "json": "json", "uuid": "uuid"}


def supabase_conf():
    url = (os.getenv("SUPABASE_URL") or "").strip().strip('"').strip("'").rstrip("/")
    key = (os.getenv("SUPABASE_SERVICE_KEY") or "").strip().strip('"').strip("'")
    if not url or not key:
        raise SystemExit("SUPABASE_URL / SUPABASE_SERVICE_KEY belum ada di backend/.env (dibutuhkan sebagai sumber).")
    return url, key


def supabase_client():
    from supabase import create_client
    url, key = supabase_conf()
    return create_client(url, key)


def openapi_tables():
    """{tabel: {kolom: (tipe, is_pk)}} dari spesifikasi OpenAPI PostgREST Supabase."""
    url, key = supabase_conf()
    req = urllib.request.Request(url + "/rest/v1/", headers={"apikey": key, "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        spec = json.loads(r.read().decode("utf-8"))
    out = {}
    for t, d in (spec.get("definitions") or {}).items():
        cols = {}
        for c, p in (d.get("properties") or {}).items():
            fmt = (p.get("format") or "text").replace("public.", "")
            cols[c] = (_TYPE.get(fmt, "text"), "<pk/>" in (p.get("description") or ""))
        out[t] = cols
    return out


def local_columns(conn, table):
    with conn.cursor() as cur:
        cur.execute("SELECT column_name, data_type FROM information_schema.columns "
                    "WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position", [table])
        return {r[0]: r[1] for r in cur.fetchall()}


def ensure_table(conn, table, cols):
    """Buat tabel yang belum ada / tambah kolom yang hanya ada di Supabase (skema bisa sudah bergeser)."""
    have = local_columns(conn, table)
    with conn.cursor() as cur:
        if not have:
            pk = [c for c, (_, ispk) in cols.items() if ispk]
            parts = [sql.SQL("{} {}").format(sql.Identifier(c), sql.SQL(t)) for c, (t, _) in cols.items()]
            if pk:
                parts.append(sql.SQL("PRIMARY KEY ({})").format(sql.SQL(", ").join(map(sql.Identifier, pk))))
            cur.execute(sql.SQL("CREATE TABLE {} ({})").format(sql.Identifier(table), sql.SQL(", ").join(parts)))
            print(f"  + tabel baru dibuat: {table}")
            return
        for c, (t, _) in cols.items():
            if c not in have:
                cur.execute(sql.SQL("ALTER TABLE {} ADD COLUMN IF NOT EXISTS {} {}").format(
                    sql.Identifier(table), sql.Identifier(c), sql.SQL(t)))
                print(f"  + kolom ditambahkan: {table}.{c} ({t})")


def pk_of(conn, table):
    with conn.cursor() as cur:
        cur.execute("SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid=i.indrelid "
                    "AND a.attnum = ANY(i.indkey) WHERE i.indrelid = to_regclass(%s) AND i.indisprimary", [table])
        return [r[0] for r in cur.fetchall()]


def sb_count(sb, table):
    r = sb.table(table).select("*", count="exact").limit(1).execute()
    return r.count or 0


def copy_table(sb, conn, table, order_cols):
    cols_local = local_columns(conn, table)
    with conn.cursor() as cur:
        cur.execute(sql.SQL("TRUNCATE {}").format(sql.Identifier(table)))
    total, start = 0, 0
    while True:
        q = sb.table(table).select("*")
        for c in order_cols:
            q = q.order(c)
        rows = q.range(start, start + PAGE - 1).execute().data or []
        if rows:
            cols = [c for c in rows[0].keys() if c in cols_local]
            stmt = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, cols)),
                sql.SQL(", ").join(sql.Placeholder() * len(cols)))
            data = [[Jsonb(v) if isinstance(v, (dict, list)) else v for v in (r.get(c) for c in cols)] for r in rows]
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.executemany(stmt, data)
            total += len(rows)
            print(f"\r  {table}: {total:,} baris", end="", flush=True)
        if len(rows) < PAGE:
            break
        start += PAGE
    # kolom id berurutan (serial) -> lanjutkan nomornya setelah data lama
    with conn.cursor() as cur:
        seq = None
        if "id" in cols_local:
            cur.execute("SELECT pg_get_serial_sequence(%s, 'id')", [table])
            seq = cur.fetchone()[0]
        if seq:
            cur.execute(sql.SQL("SELECT setval(%s, GREATEST(COALESCE((SELECT MAX(id) FROM {}), 0), 1))").format(
                sql.Identifier(table)), [seq])
    print(f"\r  {table}: {total:,} baris ✓" + " " * 10)
    return total


def local_stats(conn, table):
    with conn.cursor() as cur:
        cur.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(table)))
        n = cur.fetchone()[0]
        rev = None
        if "revenue" in local_columns(conn, table):
            cur.execute(sql.SQL("SELECT COALESCE(SUM(revenue),0) FROM {}").format(sql.Identifier(table)))
            rev = float(cur.fetchone()[0])
    return n, rev


def sb_revenue_sum(sb, table):
    tot, start = 0.0, 0
    while True:
        rows = sb.table(table).select("revenue").range(start, start + PAGE - 1).execute().data or []
        tot += sum(float(r.get("revenue") or 0) for r in rows)
        if len(rows) < PAGE:
            return tot
        start += PAGE


def check(sb, conn, tables):
    print("\n=== CEK KECOCOKAN: Supabase vs PostgreSQL ===")
    print(f"{'Tabel':38} {'Supabase':>10} {'PostgreSQL':>11}  Revenue")
    bad = 0
    for t in tables:
        n_sb = sb_count(sb, t)
        n_pg, rev_pg = local_stats(conn, t)
        ok = n_sb == n_pg
        rv = ""
        if rev_pg is not None:
            rev_sb = sb_revenue_sum(sb, t)
            ok = ok and abs(rev_sb - rev_pg) <= max(1.0, abs(rev_sb) * 1e-9)
            rv = f"{rev_sb:,.0f} vs {rev_pg:,.0f}"
        bad += 0 if ok else 1
        print(f"{t:38} {n_sb:>10,} {n_pg:>11,}  {rv} {'✓' if ok else '✗ BEDA'}")
    print("\n" + ("✓ SEMUA TABEL COCOK." if not bad else f"✗ {bad} tabel berbeda — jalankan ulang penyalinan untuk tabel tsb (--only ...)."))
    return bad == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="hanya cek kecocokan")
    ap.add_argument("--skip", nargs="*", default=[], help="tabel yang dilewati")
    ap.add_argument("--only", nargs="*", default=None, help="hanya tabel ini")
    a = ap.parse_args()

    sb = supabase_client()
    spec = openapi_tables()
    tables = sorted(t for t in spec if (a.only is None or t in a.only) and t not in a.skip)
    with psycopg.connect(setup_postgres.dsn(), autocommit=True) as conn:
        if not a.check:
            print("Menyiapkan skema...")
            setup_postgres.apply_schema(conn)
            for t in tables:
                ensure_table(conn, t, spec[t])
            print(f"\nMenyalin {len(tables)} tabel dari Supabase (Supabase hanya dibaca)...")
            for t in tables:
                order = pk_of(conn, t) or [c for c in spec[t]][:1]
                copy_table(sb, conn, t, order)
        ok = check(sb, conn, tables)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
