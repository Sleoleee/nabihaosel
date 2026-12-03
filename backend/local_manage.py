"""
Kelola data mentah LOKAL (SQLite). Menggantikan fitur hapus/cek di dashboard
yang dulu menyentuh Supabase (kini Supabase hanya agregat).

  python local_manage.py --status                         # cakupan per channel & tahun
  python local_manage.py --delete --channel BLOOMIE --year 2026
  python local_manage.py --delete --all --year 2026       # hapus overall tahun 2026
  python local_manage.py --delete --channel K25 --from 2026-01-01 --to 2026-06-30
  python local_manage.py --inspect --from 2026-07-01       # rincian per branch mentah, per bulan & cek duplikat

Setelah menghapus, jalankan build_analytics.py agar agregat di Supabase sinkron.
"""
import sys, os, argparse
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
import local_store


def status(conn):
    rows = local_store.iter_rows(conn, cols=["branch", "posting_date", "document_number", "year"])
    per = defaultdict(lambda: {"docs": set(), "min": None, "max": None})
    for r in rows:
        ch = config.branch_group(r.get("branch"))
        e = per[ch]
        if r.get("document_number"): e["docs"].add(r["document_number"])
        d = r.get("posting_date")
        if d:
            e["min"] = d if e["min"] is None else min(e["min"], d)
            e["max"] = d if e["max"] is None else max(e["max"], d)
    print(f'{"Channel":16} {"Nota":>8}  {"Awal":>12}  {"Akhir":>12}')
    print("-" * 54)
    for ch in config.BRANCH_GROUP_ORDER:
        e = per.get(ch)
        if e:
            print(f'{ch:16} {len(e["docs"]):>8}  {str(e["min"]):>12}  {str(e["max"]):>12}')
        else:
            print(f'{ch:16} {"-":>8}  {"-":>12}  {"-":>12}')


def delete(conn, channel, year, dfrom, dto, allch):
    clauses, params = [], []
    if not allch:
        cw = local_store.channel_where(channel)
        if cw is None:
            raise SystemExit(f"Channel '{channel}' tak bisa ditarget (OTHER CHANNEL).")
        clauses.append(cw[0]); params += cw[1]
    if year:
        clauses.append("CAST(year AS INTEGER) = ?"); params.append(int(year))
    if dfrom:
        clauses.append("posting_date >= ?"); params.append(dfrom)
    if dto:
        clauses.append("posting_date <= ?"); params.append(dto)
    if not clauses:
        raise SystemExit("Beri minimal satu filter (channel/tahun/tanggal).")
    where = " AND ".join(clauses)
    n = local_store.count(conn, where, params)
    print(f"Akan menghapus {n} baris (WHERE {where}).")
    if input("Ketik 'HAPUS' untuk konfirmasi: ").strip() != "HAPUS":
        print("Dibatalkan."); return
    conn.execute(f"DELETE FROM transactions WHERE {where}", params); conn.commit()
    print(f"✓ {n} baris dihapus. Jalankan build_analytics.py agar agregat sinkron.")


def inspect(conn, dfrom, dto):
    """Rincian per branch mentah (-> channel) + baris per channel per bulan + cek duplikat baris."""
    clauses, params = [], []
    if dfrom: clauses.append("posting_date >= ?"); params.append(dfrom)
    if dto:   clauses.append("posting_date <= ?"); params.append(dto)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    print(f"\n== Per branch mentah {dfrom or ''}..{dto or ''} ==")
    print(f'{"Branch mentah":22} {"-> Channel":15} {"Baris":>9} {"Nota":>7} {"Awal":>11} {"Akhir":>11}')
    q = (f"SELECT COALESCE(branch,'(KOSONG)'), COUNT(*), COUNT(DISTINCT document_number), MIN(posting_date), MAX(posting_date) "
         f"FROM transactions{where} GROUP BY 1 ORDER BY 2 DESC")
    for b, n, d, mn, mx in conn.execute(q, params):
        ch = config.branch_group(None if b == "(KOSONG)" else b)
        print(f"{str(b)[:22]:22} {ch:15} {n:>9} {d:>7} {str(mn):>11} {str(mx):>11}")
    print(f"\n== Baris per channel per bulan ==")
    per = defaultdict(lambda: defaultdict(int)); months = set()
    for r in conn.execute(f"SELECT branch, substr(posting_date,1,7) FROM transactions{where}", params):
        ch = config.branch_group(r[0]); per[ch][r[1]] += 1; months.add(r[1])
    months = sorted(m for m in months if m)
    print(f'{"Channel":15}' + "".join(f"{m:>10}" for m in months))
    for ch in config.BRANCH_GROUP_ORDER:
        if ch in per:
            print(f"{ch:15}" + "".join(f"{per[ch].get(m,0):>10}" for m in months))
    q = (f"SELECT COUNT(*), COALESCE(SUM(c-1),0) FROM (SELECT COUNT(*) c FROM transactions{where} "
         f"GROUP BY document_number, posting_date, customer_code, item_no, quantity, new_row_total, branch HAVING COUNT(*)>1)")
    grp, extra = conn.execute(q, params).fetchone()
    print(f"\n== Cek duplikat == {grp} kombinasi baris identik muncul >1x; kelebihan {extra} baris.")
    print("(Sedikit duplikat bisa wajar dari sumbernya; ribuan = kemungkinan file ter-input dua kali.)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--delete", action="store_true")
    ap.add_argument("--inspect", action="store_true")
    ap.add_argument("--channel", default=None)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--year", type=int, default=None)
    ap.add_argument("--from", dest="dfrom", default=None)
    ap.add_argument("--to", dest="dto", default=None)
    args = ap.parse_args()

    conn = local_store.connect(); local_store.ensure_schema(conn)
    if args.status:
        status(conn)
    elif args.inspect:
        inspect(conn, args.dfrom, args.dto)
    elif args.delete:
        delete(conn, args.channel, args.year, args.dfrom, args.dto, args.all)
    else:
        print("Pakai --status, --inspect atau --delete. Lihat --help.")
    conn.close()


if __name__ == "__main__":
    main()
