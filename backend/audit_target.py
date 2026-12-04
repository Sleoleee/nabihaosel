"""
Audit target Sales Performance: dari mana angka 'target' di KPI berasal & ke mana sisanya.
Hanya MEMBACA Supabase (tidak menulis apa pun).

  cd backend
  python audit_target.py                     # tahun 2026, Jan s.d. bulan data terakhir (YTD)
  python audit_target.py --full              # setahun penuh Jan-Des
"""
import sys, os, argparse
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from dotenv import load_dotenv; load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
except Exception:
    pass
import config
from routers import analytics as A

M = lambda v: f"{v/1e9:,.1f} M"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=2026)
    ap.add_argument("--full", action="store_true")
    a = ap.parse_args(); Y = a.year

    tg = [r for r in A._fetch_all_rows("target_c", "kode_c,tahun,bulan,target") if int(r["tahun"]) == Y]
    mi = A.sales_months(year=Y)
    last = max(mi["months"]) if mi["months"] else 12
    months = set(range(1, 13)) if a.full else set(range(1, last + 1))
    ns = {r["kode_c"] for r in A._fetch_all_rows("kode_c_meta", "kode_c,is_non_sales") if r.get("is_non_sales")}
    is_ns = lambda k: k in ns or config.is_non_sales_c(k)

    tot_year = sum(float(r["target"] or 0) for r in tg)
    per_m = defaultdict(float)
    for r in tg: per_m[int(r["bulan"])] += float(r["target"] or 0)
    print(f"=== target_c {Y} (isi database) ===")
    print(f"Kode C bertarget : {len({r['kode_c'] for r in tg})}")
    print(f"Total setahun    : {M(tot_year)}")
    print("Per bulan        : " + " | ".join(f"{m}:{M(per_m[m])}" for m in range(1, 13)))
    per = sum(per_m[m] for m in months)
    print(f"\nPeriode dihitung : bulan {min(months)}-{max(months)}  -> {M(per)}")

    # pecah: non-sales / tanpa pemegang / dipegang SP
    assign = defaultdict(list)
    for r in A._fetch_all_rows("map_c_salesperson", "kode_c,slp_name,valid_from,valid_to"):
        assign[r["kode_c"]].append((r["valid_from"], r.get("valid_to"), r["slp_name"]))
    def holder(kc, m):
        ref = f"{Y:04d}-{m:02d}-01"
        for vf, vt, nm in assign.get(kc, []):
            if ref >= vf and (vt is None or ref <= vt): return nm
        return None
    b_ns = b_none = b_held = 0.0; none_codes = defaultdict(float)
    for r in tg:
        m = int(r["bulan"]); v = float(r["target"] or 0)
        if m not in months: continue
        if is_ns(r["kode_c"]): b_ns += v
        elif not holder(r["kode_c"], m): b_none += v; none_codes[r["kode_c"]] += v
        else: b_held += v
    print(f"  - Kode C non-sales (dikecualikan) : {M(b_ns)}")
    print(f"  - Bulan tanpa pemegang SP         : {M(b_none)}" + (f"  ({', '.join(sorted(none_codes))})" if none_codes else ""))
    print(f"  - Dipegang SP                     : {M(b_held)}")

    pa = A.pos_achievement(year=Y, channels=None, months=",".join(map(str, sorted(months))))
    p_tgt = sum(p["target"] for p in pa["persons"]); p_sisa = sum(p["target_sisa"] for p in pa["persons"])
    print(f"\n=== yang dipakai dashboard (per orang) ===")
    print(f"Σ target bulan dipegang : {M(p_tgt)}")
    print(f"Σ target Opsi A (sisa gap saat serah-terima) : {M(p_sisa)}   <- ini yang dijumlah di KPI")
    for p in sorted(pa["persons"], key=lambda x: -x["target_sisa"]):
        print(f"   {p['slp_name'][:28]:28} target {M(p['target']):>9}  sisa-gap {M(p['target_sisa']):>9}  pos {','.join(p['pos'])}")


if __name__ == "__main__":
    main()
