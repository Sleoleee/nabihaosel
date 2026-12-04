"""
Penghubung PostgreSQL yang meniru subset API klien Supabase (postgrest) yang dipakai aplikasi ini:

    db.table("t").select("a,b").eq("x", 1).in_("y", [..]).is_("z", "null")
      .order("a", desc=True).range(0, 999).limit(10).execute().data
    db.table("t").insert(rows) / .upsert(rows, on_conflict="a,b") / .update({...}).eq(..) / .delete().eq(..)

Dipakai otomatis oleh utils.db.get_client() bila env DATABASE_URL terisi, sehingga seluruh kode lama
(router, build_analytics, loader) berjalan di PostgreSQL mana pun (laptop / server TPF) tanpa diubah.

Bentuk hasil disamakan dengan respons JSON Supabase: numeric -> int/float, date/timestamp -> string ISO,
jsonb -> dict/list.
"""
import os
import re
import threading
from datetime import date, datetime, time
from decimal import Decimal

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _ident(name):
    name = str(name).strip()
    if not _IDENT.match(name):
        raise ValueError(f"Nama kolom/tabel tidak valid: {name!r}")
    return sql.Identifier(name)


def _to_json_value(v):
    """Samakan dengan nilai yang dikembalikan Supabase (JSON)."""
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, (date, time)):
        return v.isoformat()
    return v


def _to_db_value(v):
    if isinstance(v, (dict, list)):
        return Jsonb(v)
    return v


class _Result:
    def __init__(self, data):
        self.data = data
        self.count = None


class _Query:
    def __init__(self, client, table):
        self._c = client
        self._table = table
        self._op = "select"
        self._cols = "*"
        self._where = []          # list of (sql.Composable, params)
        self._order = []
        self._limit = None
        self._offset = None
        self._payload = None
        self._on_conflict = None
        self._count = None

    # ---------- operasi ----------
    def select(self, cols="*", count=None, **_):
        self._op = "select"; self._cols = cols or "*"; self._count = count; return self

    def insert(self, rows, **_):
        self._op = "insert"; self._payload = rows; return self

    def upsert(self, rows, on_conflict=None, **_):
        self._op = "upsert"; self._payload = rows; self._on_conflict = on_conflict; return self

    def update(self, values, **_):
        self._op = "update"; self._payload = values; return self

    def delete(self, **_):
        self._op = "delete"; return self

    # ---------- filter ----------
    def _cmp(self, col, op, val):
        self._where.append((sql.SQL("{} " + op + " %s").format(_ident(col)), [_to_db_value(val)]))
        return self

    def eq(self, col, val):  return self._cmp(col, "=", val)
    def neq(self, col, val): return self._cmp(col, "<>", val)
    def gt(self, col, val):  return self._cmp(col, ">", val)
    def gte(self, col, val): return self._cmp(col, ">=", val)
    def lt(self, col, val):  return self._cmp(col, "<", val)
    def lte(self, col, val): return self._cmp(col, "<=", val)
    def like(self, col, pat):  return self._cmp(col, "LIKE", pat)
    def ilike(self, col, pat): return self._cmp(col, "ILIKE", pat)

    def in_(self, col, values):
        values = list(values or [])
        if not values:
            self._where.append((sql.SQL("FALSE"), []))
        else:
            self._where.append((sql.SQL("{} = ANY(%s)").format(_ident(col)), [values]))
        return self

    def is_(self, col, val):
        v = str(val).lower() if val is not None else "null"
        word = {"null": "NULL", "true": "TRUE", "false": "FALSE"}.get(v)
        if word is None:
            raise ValueError(f"is_ tidak mendukung nilai {val!r}")
        self._where.append((sql.SQL("{} IS " + word).format(_ident(col)), []))
        return self

    def or_(self, expr):
        """Format postgrest: 'kol.op.nilai,kol.op.nilai' (op: eq, neq, gt, gte, lt, lte, like, ilike, is)."""
        ops = {"eq": "=", "neq": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "like": "LIKE", "ilike": "ILIKE"}
        parts, params = [], []
        for term in [t for t in expr.split(",") if t.strip()]:
            col, op, val = term.strip().split(".", 2)
            if op == "is":
                parts.append(sql.SQL("{} IS " + {"null": "NULL", "true": "TRUE", "false": "FALSE"}[val.lower()]).format(_ident(col)))
                continue
            if op in ("like", "ilike"):
                val = val.replace("*", "%")
            parts.append(sql.SQL("{} " + ops[op] + " %s").format(_ident(col))); params.append(val)
        if parts:
            self._where.append((sql.SQL("(") + sql.SQL(" OR ").join(parts) + sql.SQL(")"), params))
        return self

    # ---------- urutan & batas ----------
    def order(self, col, desc=False, **_):
        self._order.append(sql.SQL("{} " + ("DESC" if desc else "ASC")).format(_ident(col))); return self

    def limit(self, n, **_):
        self._limit = int(n); return self

    def range(self, start, end, **_):
        self._offset = int(start); self._limit = int(end) - int(start) + 1; return self

    # ---------- eksekusi ----------
    def _where_sql(self):
        if not self._where:
            return sql.SQL(""), []
        params = []
        for _, p in self._where:
            params += p
        return sql.SQL(" WHERE ") + sql.SQL(" AND ").join(w for w, _ in self._where), params

    def execute(self):
        t = _ident(self._table)
        if self._op == "select":
            cols = self._cols.strip()
            colsql = sql.SQL("*") if cols == "*" else sql.SQL(", ").join(_ident(c) for c in cols.split(",") if c.strip())
            w, params = self._where_sql()
            q = sql.SQL("SELECT {} FROM {}").format(colsql, t) + w
            if self._order:
                q += sql.SQL(" ORDER BY ") + sql.SQL(", ").join(self._order)
            if self._limit is not None:
                q += sql.SQL(" LIMIT %s"); params.append(self._limit)
            if self._offset:
                q += sql.SQL(" OFFSET %s"); params.append(self._offset)
            res = _Result(self._c._run(q, params, fetch=True))
            if self._count:                      # select(..., count="exact") -> jumlah baris total (tanpa limit)
                w2, p2 = self._where_sql()
                res.count = self._c._run(sql.SQL("SELECT COUNT(*) AS n FROM {}").format(t) + w2, p2, fetch=True)[0]["n"]
            return res

        if self._op in ("insert", "upsert"):
            rows = self._payload
            rows = [rows] if isinstance(rows, dict) else list(rows or [])
            if not rows:
                return _Result([])
            cols = []
            for r in rows:                      # union kolom; yang tak ada -> NULL (seperti default_to_null)
                for k in r:
                    if k not in cols:
                        cols.append(k)
            q = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                t, sql.SQL(", ").join(_ident(c) for c in cols), sql.SQL(", ").join(sql.Placeholder() * len(cols)))
            if self._op == "upsert":
                keys = [k.strip() for k in (self._on_conflict or "").split(",") if k.strip()] or self._c._pk(self._table)
                upd = [c for c in cols if c not in keys]
                q += sql.SQL(" ON CONFLICT ({}) ").format(sql.SQL(", ").join(_ident(k) for k in keys))
                q += (sql.SQL("DO UPDATE SET ") + sql.SQL(", ").join(
                    sql.SQL("{} = EXCLUDED.{}").format(_ident(c), _ident(c)) for c in upd)) if upd else sql.SQL("DO NOTHING")
            data = [[_to_db_value(r.get(c)) for c in cols] for r in rows]
            self._c._run_many(q, data)
            return _Result(rows)

        if self._op == "update":
            vals = dict(self._payload or {})
            if not vals:
                return _Result([])
            w, params = self._where_sql()
            q = sql.SQL("UPDATE {} SET {}").format(
                t, sql.SQL(", ").join(sql.SQL("{} = %s").format(_ident(k)) for k in vals)) + w + sql.SQL(" RETURNING *")
            return _Result(self._c._run(q, [_to_db_value(v) for v in vals.values()] + params, fetch=True))

        if self._op == "delete":
            w, params = self._where_sql()
            if not self._where:
                raise ValueError("delete() tanpa filter ditolak (sama seperti Supabase).")
            return _Result(self._c._run(sql.SQL("DELETE FROM {}").format(t) + w + sql.SQL(" RETURNING *"), params, fetch=True))

        raise ValueError(f"Operasi tak dikenal: {self._op}")


class PgClient:
    """Satu koneksi per thread (FastAPI menjalankan endpoint sync di thread pool)."""

    def __init__(self, dsn):
        self._dsn = dsn
        self._local = threading.local()
        self._pk_cache = {}

    def _conn(self):
        c = getattr(self._local, "conn", None)
        if c is None or c.closed:
            c = psycopg.connect(self._dsn, autocommit=True, row_factory=dict_row)
            self._local.conn = c
        return c

    def _run(self, q, params, fetch=False):
        for attempt in (1, 2):
            try:
                with self._conn().cursor() as cur:
                    cur.execute(q, params)
                    if fetch and cur.description:
                        return [{k: _to_json_value(v) for k, v in row.items()} for row in cur.fetchall()]
                    return []
            except psycopg.OperationalError:
                self._local.conn = None          # koneksi putus -> buka ulang sekali
                if attempt == 2:
                    raise

    def _run_many(self, q, data):
        with self._conn().transaction():
            with self._conn().cursor() as cur:
                cur.executemany(q, data)

    def _pk(self, table):
        if table not in self._pk_cache:
            rows = self._run(sql.SQL(
                "SELECT a.attname AS col FROM pg_index i "
                "JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
                "WHERE i.indrelid = to_regclass(%s) AND i.indisprimary"), [table], fetch=True)
            self._pk_cache[table] = [r["col"] for r in rows]
            if not self._pk_cache[table]:
                raise ValueError(f"Tabel {table} tidak punya primary key; upsert butuh on_conflict.")
        return self._pk_cache[table]

    def table(self, name):
        return _Query(self, name)

    from_ = table


def make_client():
    dsn = (os.getenv("DATABASE_URL") or "").strip().strip('"').strip("'")
    return PgClient(dsn)
