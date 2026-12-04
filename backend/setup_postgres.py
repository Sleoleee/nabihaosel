"""
Siapkan tabel di PostgreSQL (laptop / server TPF) dari schema_postgres.sql.
AMAN dijalankan berulang: hanya membuat tabel/index yang belum ada, tidak menghapus data.

  cd backend
  python setup_postgres.py

Butuh DATABASE_URL di backend/.env, contoh:
  DATABASE_URL=postgresql://postgres:PASSWORD@localhost:5432/sales_dashboard
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except Exception:
    pass

import psycopg

SCHEMA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema_postgres.sql")


def dsn():
    d = (os.getenv("DATABASE_URL") or "").strip().strip('"').strip("'")
    if not d:
        raise SystemExit("DATABASE_URL belum diisi di backend/.env\n"
                         "Contoh: DATABASE_URL=postgresql://postgres:PASSWORD@localhost:5432/sales_dashboard")
    return d


def apply_schema(conn):
    with open(SCHEMA, encoding="utf-8") as f:
        text = f.read()
    with conn.cursor() as cur:
        cur.execute(text)


def list_tables(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY 1")
        return [r[0] for r in cur.fetchall()]


def main():
    with psycopg.connect(dsn(), autocommit=True) as conn:
        apply_schema(conn)
        t = list_tables(conn)
    print(f"✓ Skema siap: {len(t)} tabel di database.")
    print("Lanjut: python migrate_from_supabase.py   (salin data dari Supabase)")


if __name__ == "__main__":
    main()
