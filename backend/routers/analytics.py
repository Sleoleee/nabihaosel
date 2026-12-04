"""
Endpoint Overview berbasis lapisan analitik baru (agg_* PROMPT 1).
Mendukung filter MULTI-select: banyak tahun & banyak channel sekaligus.
"""
import os, sys
from fastapi import APIRouter, Query
from typing import Optional
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils.db import get_client
import config
from sales_targets import SALESPERSONS, TEAMS, match_salesperson
import settings_store

router = APIRouter()
MONTHS = ["Jan","Feb","Mar","Apr","Mei","Jun","Jul","Agu","Sep","Okt","Nov","Des"]


def _csv(v):
    return [x.strip() for x in (v or "").split(",") if x.strip()]


def _fetch(table, cols, years=None, channels=None, months=None):
    db = get_client()
    q = db.table(table).select(cols)
    if years:    q = q.in_("tahun", [int(y) for y in years])
    if channels: q = q.in_("channel", channels)
    if months:   q = q.in_("bulan", [int(m) for m in months])
    return q.execute().data or []


def _holder_codes(holders):
    """Set kode customer yang PERNAH dipegang salah satu SP di 'holders' (csv nama SP),
    via salesperson_utama + salesperson_history. None = tanpa batasan."""
    hset = {h.strip().lower() for h in (holders or "").split(",") if h.strip()}
    if not hset:
        return None
    out = set()
    for c in _fetch_all_rows("dim_customer", "customer_code,salesperson_utama,salesperson_history"):
        ever = {(c.get("salesperson_utama") or "").strip().lower()}
        ever |= {(h.get("slp_name") or "").strip().lower() for h in (c.get("salesperson_history") or [])}
        if ever & hset:
            out.add(c["customer_code"])
    return out


@router.get("/customer-filter-options")
def customer_filter_options():
    """Opsi filter SPV & SP untuk Customer Dashboard, dari tabel mapping.
    Tim SPV = semua SP yang pernah memegang Kode C yang pernah dibawahi SPV itu."""
    c_spv = defaultdict(set); c_sp = defaultdict(set)
    for r in _fetch_all_rows("map_c_spv", "kode_c,spv"):
        if r.get("spv"): c_spv[r["kode_c"]].add(r["spv"])
    for r in _fetch_all_rows("map_c_salesperson", "kode_c,slp_name"):
        if r.get("slp_name"): c_sp[r["kode_c"]].add(r["slp_name"])
    team = defaultdict(set)
    for kc, spvs in c_spv.items():
        for v in spvs:
            team[v] |= c_sp.get(kc, set())
    sps = sorted({n for v in c_sp.values() for n in v}, key=str.lower)
    return {"spvs": [{"spv": k, "members": sorted(v, key=str.lower)} for k, v in sorted(team.items())],
            "sps": sps}


@router.get("/filters")
def filters():
    """Daftar tahun & channel yang tersedia untuk filter global."""
    rows = _fetch("agg_category_month", "tahun")
    years = sorted({int(r["tahun"]) for r in rows if r.get("tahun")}, reverse=True)
    present = {r for r in [c for c in config.BRANCH_GROUP_ORDER]}  # urutan tetap
    ch_rows = _fetch("agg_category_month", "channel")
    ch_have = {r["channel"] for r in ch_rows if r.get("channel")}
    channels = [c for c in config.BRANCH_GROUP_ORDER if c in ch_have]
    return {"years": years, "channels": channels}


def _kpi_from_rows(rows):
    rev = sum(float(r.get("revenue") or 0) for r in rows)
    bills = sum(int(r.get("bills") or 0) for r in rows)
    custs = len({r.get("customer_code") for r in rows})
    return {"revenue": round(rev), "bills": bills, "customers": custs,
            "aov": round(rev / bills) if bills else 0}


def _pct(cur, prev):
    return round((cur - prev) / prev * 100, 1) if prev else None


# Status recency (jendela tetap, relatif ke tanggal transaksi terbaru dataset):
#   AKTIF <=90 hari · TIDAK AKTIF 91-180 hari · HILANG >180 hari (atau tak pernah).
STATUS_ORDER = ["Aktif", "Tidak Aktif", "Hilang"]


def status_recency(days):
    if days is None:
        return "Hilang"
    d = float(days)
    if d <= 90:
        return "Aktif"
    if d <= 180:
        return "Tidak Aktif"
    return "Hilang"


@router.get("/overview")
def overview(years: Optional[str] = Query(None), channels: Optional[str] = Query(None),
             months: Optional[str] = Query(None), compare: bool = Query(False)):
    yrs = _csv(years)
    chs = _csv(channels)
    mos = _csv(months)

    # Ambil sekali: agg_customer_month untuk KPI + trend + donut channel.
    # Bila compare, ambil juga tahun-1 agar delta YoY bisa dihitung dalam satu fetch.
    fetch_years = set(int(y) for y in yrs) if yrs else None
    if fetch_years and compare:
        fetch_years = fetch_years | {y - 1 for y in fetch_years}
    fy = [str(y) for y in sorted(fetch_years)] if fetch_years else None

    cm = _fetch("agg_customer_month", "tahun,bulan,channel,customer_code,revenue,bills",
                years=fy, channels=chs, months=mos)

    sel_years = set(int(y) for y in yrs) if yrs else {int(r["tahun"]) for r in cm}
    sel_rows = [r for r in cm if int(r["tahun"]) in sel_years]
    kpi = _kpi_from_rows(sel_rows)

    # KPI compare (tahun-1)
    if compare and yrs:
        prev_years = {y - 1 for y in sel_years}
        prev_rows = [r for r in cm if int(r["tahun"]) in prev_years]
        pk = _kpi_from_rows(prev_rows)
        kpi["revenue_change"]   = _pct(kpi["revenue"], pk["revenue"])
        kpi["bills_change"]     = _pct(kpi["bills"], pk["bills"])
        kpi["customers_change"] = _pct(kpi["customers"], pk["customers"])
        kpi["aov_change"]       = _pct(kpi["aov"], pk["aov"])

    # Revenue trend: bulan × tahun (hanya tahun terpilih)
    trend_map = defaultdict(lambda: defaultdict(float))   # bulan -> {tahun: rev}
    for r in sel_rows:
        trend_map[int(r["bulan"])][str(r["tahun"])] += float(r.get("revenue") or 0)
    years_in = sorted({str(y) for y in sel_years})
    trend = []
    for m in range(1, 13):
        row = {"month": MONTHS[m-1], "month_num": m}
        for y in years_in:
            row[y] = round(trend_map[m].get(y, 0))
        trend.append(row)
    primary = years_in[-1] if years_in else None

    # Donut per channel
    by_ch = defaultdict(float)
    for r in sel_rows:
        by_ch[r.get("channel") or "OTHER CHANNEL"] += float(r.get("revenue") or 0)
    by_channel = sorted(({"channel": k, "revenue": round(v)} for k, v in by_ch.items()),
                        key=lambda x: -x["revenue"])

    # Donut per kategori (dari agg_category_month terfilter)
    catrows = _fetch("agg_category_month", "kategori,tahun,revenue",
                     years=yrs or None, channels=chs, months=mos)
    by_kat = defaultdict(float)
    for r in catrows:
        by_kat[r.get("kategori") or "Lainnya"] += float(r.get("revenue") or 0)
    by_kategori = sorted(({"kategori": k, "revenue": round(v)} for k, v in by_kat.items()),
                        key=lambda x: -x["revenue"])

    # Bills vs AOV per bulan (gabungan tahun terpilih)
    ba = defaultdict(lambda: {"bills": 0, "rev": 0.0})
    for r in sel_rows:
        b = ba[int(r["bulan"])]; b["bills"] += int(r.get("bills") or 0); b["rev"] += float(r.get("revenue") or 0)
    bills_aov = [{"month": MONTHS[m-1], "bills": ba[m]["bills"],
                  "aov": round(ba[m]["rev"]/ba[m]["bills"]) if ba[m]["bills"] else 0}
                 for m in range(1, 13)]

    return {"kpi": kpi, "trend": {"data": trend, "years": years_in, "primary": primary},
            "bills_aov": bills_aov, "by_channel": by_channel, "by_kategori": by_kategori}


# ============================ SALES PERFORMANCE ============================
def _fetch_all_rows(table, cols, years=None):
    """Fetch tabel kecil sekaligus (db_max_rows tinggi)."""
    db = get_client()
    q = db.table(table).select(cols)
    if years:
        q = q.in_("tahun", [int(y) for y in years])
    return q.execute().data or []


def _month_set(months):
    """'1,2,10' -> {1,2,10}; kosong -> None (= semua bulan)."""
    ms = {int(m) for m in _csv(months) if str(m).strip().isdigit() and 1 <= int(m) <= 12}
    return ms or None


@router.get("/sales-months")
def sales_months(year: Optional[int] = Query(None)):
    """Tahun & bulan yang punya data salesperson (untuk filter periode Sales Performance)."""
    rows = _fetch_all_rows("agg_salesperson_month", "tahun,bulan,revenue")
    have = defaultdict(set)
    for r in rows:
        if float(r.get("revenue") or 0):
            have[int(r["tahun"])].add(int(r.get("bulan") or 0))
    years = sorted(have, reverse=True)
    y = year or (years[0] if years else None)
    return {"years": years, "year": y, "months": sorted(have.get(y, set()) - {0})}


@router.get("/sales-performance")
def sales_performance(years: Optional[str] = Query(None), channels: Optional[str] = Query(None),
                      months: Optional[str] = Query(None)):
    """Metrik per salesperson dari agg_salesperson_month + dim_customer + target.
    Selalu hitung YoY (tahun terpilih vs tahun-1, BULAN YANG SAMA). Frontend menyaring per scope.
    months: periode bulan -> revenue, target, % achievement, gap & skor hanya bulan tsb."""
    yrs = [int(y) for y in _csv(years)]
    mset = _month_set(months)
    if not yrs:
        rows0 = _fetch_all_rows("agg_salesperson_month", "tahun")
        yrs = sorted({int(r["tahun"]) for r in rows0}) or [2026]
    chs = _csv(channels)
    prev = {y - 1 for y in yrs}
    fetch_years = [str(y) for y in sorted(set(yrs) | prev)]

    asp = _fetch_all_rows("agg_salesperson_month",
        "slp_name,tahun,bulan,channel,revenue,bills,customer_new,customer_repeat,customer_reactivated,"
        "revenue_new,revenue_repeat,revenue_reactivated", years=fetch_years)
    if chs:
        asp = [r for r in asp if r.get("channel") in chs]

    sel = set(yrs)
    tgt_months = settings_store.get_target_months(yrs)   # bulan yang punya target (achievement scope)
    if mset:
        tgt_months = set(tgt_months) & mset
    months_present = set()   # (tahun,bulan) di periode terpilih -> jumlah bulan
    months_available = sorted({int(r.get("bulan") or 0) for r in asp
                               if int(r["tahun"]) == max(yrs) and float(r.get("revenue") or 0)} - {0})
    agg = defaultdict(lambda: {"rev":0.0,"rev_prev":0.0,"bills_prev":0,"rev_tgt":0.0,"bills":0,
                               "new":0,"repeat":0,"react":0,"rev_new":0.0})
    for r in asp:
        y = int(r["tahun"]); s = r["slp_name"]
        if mset and int(r.get("bulan") or 0) not in mset:
            continue
        a = agg[s]
        rev = float(r.get("revenue") or 0)
        if y in sel:
            b = int(r.get("bulan") or 0)
            if 1 <= b <= 12 and rev:
                months_present.add((y, b))
            if b in tgt_months:
                a["rev_tgt"] += rev
            a["rev"] += rev; a["bills"] += int(r.get("bills") or 0)
            a["new"] += int(r.get("customer_new") or 0)
            a["repeat"] += int(r.get("customer_repeat") or 0)
            a["react"] += int(r.get("customer_reactivated") or 0)
            a["rev_new"] += float(r.get("revenue_new") or 0)
        elif y in prev:
            a["rev_prev"] += rev; a["bills_prev"] += int(r.get("bills") or 0)

    # Portofolio (kondisi per tanggal data terakhir, TIDAK ikut periode) dari dim_customer:
    # pernah = pernah dipegang (riwayat); now = dipegang saat ini = aktif + followup + hilang.
    # Value at Risk / Lost = Σ avg belanja per bulan aktif customer followup / hilang.
    dc = _fetch_all_rows("dim_customer", "salesperson_utama,salesperson_history,days_since_last_order,"
                                         "interval_normal_hari,avg_spending_per_month_active")
    port = defaultdict(lambda: {"pernah":0,"now":0,"aktif":0,"followup":0,"hilang":0,"var":0.0,"lost":0.0,"aktif90":0})
    for c in dc:
        cur = c.get("salesperson_utama")
        ever = {cur} if cur else set()
        ever |= {h.get("slp_name") for h in (c.get("salesperson_history") or []) if h.get("slp_name")}
        for e in ever:
            port[e]["pernah"] += 1
        if not cur: continue
        p = port[cur]; p["now"] += 1
        k = config.kondisi_ritme(c.get("days_since_last_order"), c.get("interval_normal_hari"))
        p[k] += 1
        if status_recency(c.get("days_since_last_order")) == "Aktif":   # transaksi <= 3 bulan (90 hari) terakhir
            p["aktif90"] += 1
        mon = float(c.get("avg_spending_per_month_active") or 0)
        if k == "followup": p["var"] += mon
        elif k == "hilang": p["lost"] += mon

    # Grup & target dibaca LIVE dari settings (per tahun terpilih terbaru).
    # Kalau beberapa tahun dipilih, pengelompokan memakai tahun terbaru agar tak ambigu.
    # Health per SP (tenure, churn, net avg/cust, breakdown status) dari dim_salesperson.
    dsp = {r["slp_name"]: r for r in _fetch_all_rows("dim_salesperson",
        "slp_name,tipe,kode_sp,tenure_bulan,n_customer,n_aktif,n_tidak_aktif,n_hilang,churn_rate,"
        "net_avg_cust,first_txn,pct_cust_tumbuh,aov_tahun_ini,aov_tahun_lalu,aov_trend,retention_rate,retensi_aktif,spv")}

    gyear = max(yrs)
    gmap = settings_store.get_group_map(gyear)
    reg = settings_store.get_registry(gyear)
    tmap = settings_store.get_target_map(gyear)
    # Target per-branch (opsi 2b): Σ settings_target_branch utk bulan bertarget YANG ADA datanya.
    pmonths = {b for (_, b) in months_present}
    tgt_scope = (tgt_months & pmonths) or None
    btmap = settings_store.get_branch_target_map(yrs, months=tgt_scope, channels=(chs or None))

    # Target per salesperson dari target_c (mapping): Σ target pos yang dia pegang per bulan.
    _asg = defaultdict(list)
    for r in _fetch_all_rows("map_c_salesperson", "kode_c,slp_name,valid_from,valid_to"):
        _asg[r["kode_c"]].append((r["valid_from"], r.get("valid_to"), r["slp_name"]))
    def _hold(kc, y, mo):
        ref = f"{y:04d}-{mo:02d}-01"
        for vf, vt, nm in _asg.get(kc, []):
            if ref >= vf and (vt is None or ref <= vt):
                return nm
        return None
    slp_target = defaultdict(float)
    for r in _fetch_all_rows("target_c", "kode_c,tahun,bulan,target"):
        if int(r["tahun"]) != gyear:
            continue
        if mset and int(r["bulan"]) not in mset:
            continue
        nm = _hold(r["kode_c"], gyear, int(r["bulan"]))
        if nm:
            slp_target[nm] += float(r.get("target") or 0)
    use_map_target = bool(slp_target)   # kalau target_c terisi -> target basis mapping

    # Data pembanding Growth AOV: customer yg dilayani tiap SP di periode ini + revenue/nota customer tsb tahun lalu
    served = defaultdict(set)
    for r in _fetch_paged("agg_salesperson_customer_month", "slp_name,customer_code,bulan,channel,revenue", year=gyear):
        if mset and int(r.get("bulan") or 0) not in mset: continue
        if chs and r.get("channel") not in chs: continue
        if float(r.get("revenue") or 0) > 0: served[r["slp_name"]].add(r["customer_code"])
    cust_prev = defaultdict(lambda: [0.0, 0])
    for r in _fetch_paged("agg_customer_month", "customer_code,bulan,channel,revenue,bills", year=gyear - 1):
        if mset and int(r.get("bulan") or 0) not in mset: continue
        if chs and r.get("channel") not in chs: continue
        x = cust_prev[r["customer_code"]]; x[0] += float(r.get("revenue") or 0); x[1] += int(r.get("bills") or 0)

    salespeople = []
    for s, a in agg.items():
        m = match_salesperson(s)
        name = m["name"] if m else s
        _raw_spv = (dsp.get(s, {}) or {}).get("spv")
        spv = _raw_spv or "Tanpa SPV"   # murni mapping: tak ada lagi fallback grup lama (Tim 1/2/3)
        org_channel = settings_store.effective_channel(s, reg)
        target = slp_target.get(s, 0) if use_map_target else btmap.get(s, settings_store.effective_target(s, tmap) if s in tmap else 0)
        rev = round(a["rev"])
        ach_rev = rev if use_map_target else a["rev_tgt"]   # basis pencapaian
        pf = port.get(s) or {"pernah":0,"now":0,"aktif":0,"followup":0,"hilang":0,"var":0.0,"lost":0.0,"aktif90":0}
        # Growth AOV: AOV periode ini (atribusi dia) vs AOV customer YANG SAMA, bulan yg sama tahun lalu
        # (2025 belum ada pemegang -> pembanding per customer, bukan per atribusi SP).
        _pv = [0.0, 0]
        for _c in served.get(s, ()):
            _x = cust_prev.get(_c)
            if _x: _pv[0] += _x[0]; _pv[1] += _x[1]
        aov_prev = (_pv[0] / _pv[1]) if _pv[1] else None
        aov_cur = (rev / a["bills"]) if a["bills"] else None
        salespeople.append({
            "slp_name": s, "name": name, "spv": spv, "org_channel": org_channel,
            "aktif": settings_store.is_aktif(s, reg),
            "is_core": bool(_raw_spv),
            "is_non_person": config.is_non_person_slp(s),
            "revenue": rev, "revenue_prev": round(a["rev_prev"]),
            "growth_yoy": _pct(rev, a["rev_prev"]),
            "bills": a["bills"], "aov": round(rev/a["bills"]) if a["bills"] else 0,
            "customers": pf["now"], "customer_new": a["new"],
            "n_pernah": pf["pernah"], "n_dipegang": pf["now"], "n_aktif_r": pf["aktif"],
            "n_followup": pf["followup"], "n_hilang_r": pf["hilang"], "n_aktif90": pf["aktif90"],
            "value_at_risk": round(pf["var"]), "value_lost": round(pf["lost"]),
            "aov_prev": round(aov_prev) if aov_prev else None,
            "aov_growth": round((aov_cur - aov_prev) / aov_prev * 100, 1) if (aov_prev and aov_cur) else None,
            "customer_repeat": a["repeat"], "customer_reactivated": a["react"],
            "revenue_new": round(a["rev_new"]),
            "overdue_customers": pf["followup"], "revenue_at_risk": round(pf["var"]),
            "revenue_bulan_target": round(ach_rev),
            "target": round(target), "pct": round(ach_rev/target*100, 1) if target else None,
            "gap": max(0, round(target - ach_rev)) if target else None,   # sudah tercapai -> 0
            "tenure_bulan": (dd := dsp.get(s, {})).get("tenure_bulan"),
            "first_txn": dd.get("first_txn"), "tipe": dd.get("tipe"),
            "n_customer_portfolio": dd.get("n_customer"), "n_aktif": dd.get("n_aktif"),
            "n_tidak_aktif": dd.get("n_tidak_aktif"), "n_hilang": dd.get("n_hilang"),
            "churn_rate": dd.get("churn_rate"), "net_avg_cust": dd.get("net_avg_cust"),
            "pct_cust_tumbuh": dd.get("pct_cust_tumbuh"), "aov_trend": dd.get("aov_trend"),
            "aov_tahun_ini": dd.get("aov_tahun_ini"), "aov_tahun_lalu": dd.get("aov_tahun_lalu"),
            "retention_rate": dd.get("retention_rate"),
            "retensi_aktif": dd.get("retensi_aktif"),
        })
    salespeople.sort(key=lambda x: -x["revenue"])

    # ---------- SCORING SALES (0-100): Ketercapaian 50 / %Active 30 / AOV 20 ----------
    # Dihitung SEKALI atas cohort (AOV = peringkat persentil antar-SP). "Tanpa Pemegang",
    # non-person, dan SP tanpa target dikeluarkan dari penilaian (score=None).
    # Komponen 'retensi aktif' (Opsi 2): % customer masih dalam ritme beli (<=2x interval).
    # Fallback ke n_aktif/total (90 hari) kalau retensi_aktif belum ada di cache.
    for s in salespeople:
        nc = s.get("n_customer_portfolio") or 0
        # % customer aktif = customer dipegang yg masih transaksi dlm 3 bulan (90 hari) terakhir ÷ dipegang.
        s["pct_active"] = round(s["n_aktif90"] / s["n_dipegang"] * 100, 1) if s.get("n_dipegang") else None
    scored = [s for s in salespeople
              if not s["is_non_person"] and s["slp_name"] != "Tanpa Pemegang"
              and s.get("target") and s.get("pct") is not None]
    AOV_GROWTH_MAX = 10.0   # growth AOV >= 10% -> skor penuh (acuan sementara)
    for s in salespeople:
        s["score"] = s["score_ach"] = s["score_active"] = s["score_aov"] = s["grade"] = None
    for s in scored:
        sa   = max(0.0, min(s["pct"], 100.0))                       # ketercapaian (cap 100)
        sact = max(0.0, min(s.get("pct_active") or 0.0, 100.0))     # % active customers
        g = s.get("aov_growth")                                     # growth AOV (%), 0..10% -> 0..100
        saov = None if g is None else max(0.0, min(g / AOV_GROWTH_MAX * 100, 100.0))
        # tanpa pembanding tahun lalu -> komponen AOV tak dinilai, bobot dibagi ke 2 komponen lain
        comp = (0.5 * sa + 0.3 * sact + 0.2 * saov) if saov is not None else (0.5 * sa + 0.3 * sact) / 0.8
        s["score_ach"], s["score_active"] = round(sa, 1), round(sact, 1)
        s["score_aov"] = round(saov, 1) if saov is not None else None
        s["score"] = round(comp, 1)
        s["grade"] = "A" if comp >= 80 else "B" if comp >= 65 else "C" if comp >= 50 else "D"
        s["score_weights"] = {"ach": 50, "active": 30, "aov": 20}

    # Daftar tim dari grup yang benar-benar ada (Lainnya paling akhir).
    team_names = sorted({s["spv"] for s in salespeople if s["spv"]},
                        key=lambda g: (g in (settings_store.GROUP_LAINNYA, "Tanpa SPV"), g))
    teams = []
    for t in team_names:
        members = [s for s in salespeople if s["spv"] == t]
        trev = sum(m["revenue"] for m in members)
        trev_tgt = sum(m.get("revenue_bulan_target", 0) for m in members)
        ttgt = sum(m["target"] for m in members)
        teams.append({"team": t, "revenue": round(trev), "target": round(ttgt),
                      "pct": round(trev_tgt/ttgt*100, 1) if ttgt else None,
                      "gap": max(0, round(ttgt - trev_tgt)), "members": len(members)})

    return {"salespeople": salespeople, "teams": teams, "group_year": gyear,
            "n_months": len(months_present) or 1,
            "months_available": months_available, "months": sorted(mset) if mset else None,
            "grand_total_revenue": round(sum(s["revenue"] for s in salespeople))}


RFM_ORDER = ["At Risk","Lost","Need Attention","Promising","Loyal","Champions"]
TIER_ORDER = ["Tier 1 — ≥30jt","Tier 2 — 20–30jt","Tier 3 — 15–20jt","Tier 4 — 10–15jt","Tier 5 — 7–10jt","Tier 6 — 6–7jt","Tier 7 — 5–6jt","Tier 8 — 4–5jt","Tier 9 — 3–4jt","Tier 10 — 2–3jt","Tier 11 — 1–2jt","Tier 12 — 500rb–1jt","Tier 13 — <500rb"]


@router.get("/product")
def product(years: Optional[str] = Query(None), channels: Optional[str] = Query(None),
            core_only: bool = Query(True)):
    yrs = [int(y) for y in _csv(years)]
    if not yrs:
        yrs = sorted({int(r["tahun"]) for r in _fetch_all_rows("agg_category_month","tahun")}) or [2026]
    prev = {y-1 for y in yrs}; selset = set(yrs)
    fy = [str(y) for y in sorted(selset | prev)]
    rows = _fetch("agg_category_month", "kategori,tahun,channel,revenue", years=fy, channels=_csv(channels))
    cat = defaultdict(lambda: {"rev":0.0,"prev":0.0})
    chan = defaultdict(lambda: defaultdict(float))
    for r in rows:
        k = r.get("kategori") or "Lainnya"
        if core_only and not config.is_produk_inti(k): continue
        y = int(r["tahun"]); rev = float(r.get("revenue") or 0)
        if y in selset: cat[k]["rev"] += rev; chan[k][r.get("channel") or "OTHER CHANNEL"] += rev
        elif y in prev: cat[k]["prev"] += rev
    total = sum(v["rev"] for v in cat.values()) or 1
    matrix = [{"kategori":k,"revenue":round(v["rev"]),"share":round(v["rev"]/total*100,1),
               "growth_yoy":_pct(v["rev"],v["prev"])} for k,v in cat.items() if v["rev"] > 0]
    movers = sorted(({"kategori":k,"delta":round(v["rev"]-v["prev"]),"growth":_pct(v["rev"],v["prev"]),
                      "revenue":round(v["rev"])} for k,v in cat.items() if v["rev"] or v["prev"]),
                    key=lambda x: x["delta"])
    cat_channel = [{"kategori":k, **{ch:round(rv) for ch,rv in chan[k].items()}} for k in chan]
    biggest = max(matrix, key=lambda x:x["revenue"]) if matrix else None
    tg = [m for m in matrix if m["growth_yoy"] is not None]
    top_growth = max(tg, key=lambda x:x["growth_yoy"]) if tg else None
    return {"kpi":{"n_kategori":len(matrix),"biggest":biggest,"top_growth":top_growth},
            "matrix":matrix, "movers":{"up":movers[-10:][::-1],"down":movers[:10]},
            "cat_channel":cat_channel,
            "channels_present":[c for c in config.BRANCH_GROUP_ORDER if any(c in cc for cc in chan.values())]}


@router.get("/product-pairing")
def product_pairing(years: Optional[str] = Query(None)):
    yrs = set(int(y) for y in _csv(years))
    rows = _fetch_all_rows("agg_category_pairing",
        "kategori_a,kategori_b,tahun,jumlah_nota_bersama,support,confidence,lift")
    agg = defaultdict(lambda: {"cnt":0,"lift":0.0,"conf":0.0,"n":0})
    for r in rows:
        if yrs and int(r["tahun"]) not in yrs: continue
        k = (r["kategori_a"], r["kategori_b"]); a = agg[k]
        a["cnt"] += int(r.get("jumlah_nota_bersama") or 0)
        a["lift"] += float(r.get("lift") or 0); a["conf"] += float(r.get("confidence") or 0); a["n"] += 1
    out = [{"kategori_a":a,"kategori_b":b,"count":v["cnt"],
            "lift":round(v["lift"]/v["n"],2) if v["n"] else 0,
            "confidence":round(v["conf"]/v["n"],3) if v["n"] else 0} for (a,b),v in agg.items()]
    out.sort(key=lambda x:-x["lift"])
    return out[:40]


@router.get("/product-penetration")
def product_penetration(channels: Optional[str] = Query(None), core_only: bool = Query(True)):
    chs = _csv(channels)
    dc = _fetch_all_rows("dim_customer", "customer_code,tier,channel_utama")
    if chs: dc = [c for c in dc if c.get("channel_utama") in chs]
    tier_of = {c["customer_code"]: c.get("tier") for c in dc}
    tier_total = defaultdict(set)
    for c in dc:
        if c.get("tier"): tier_total[c["tier"]].add(c["customer_code"])
    acc = _fetch_all_rows("agg_customer_category", "customer_code,kategori")
    buyers = defaultdict(set)   # (tier,kat) -> customers
    kats = set()
    for r in acc:
        code = r["customer_code"]; kat = r.get("kategori") or "Lainnya"
        if core_only and not config.is_produk_inti(kat): continue
        t = tier_of.get(code)
        if not t: continue
        buyers[(t,kat)].add(code); kats.add(kat)
    tiers = [t for t in TIER_ORDER if t in tier_total]
    kat_list = sorted(kats)
    cells = []
    for t in tiers:
        tot = len(tier_total[t]) or 1
        for k in kat_list:
            b = len(buyers[(t,k)])
            cells.append({"tier":t.split(" — ")[0],"kategori":k,"pct":round(b/tot*100,1),"buyers":b,"total":tot})
    return {"tiers":[t.split(" — ")[0] for t in tiers], "kategori":kat_list, "cells":cells}

@router.get("/customer-analytics")
def customer_analytics(channels: Optional[str] = Query(None), holders: Optional[str] = Query(None)):
    """KPI, tier, RFM bubble, segmen, konsentrasi, reorder — dari dim_customer (lifetime).
    Filter channel via channel_utama. (RFM/tier bersifat lifetime, tak difilter tahun.)"""
    chs = _csv(channels)
    dc = _fetch_all_rows("dim_customer",
        "customer_code,total_revenue,monetary,interval_normal_hari,days_since_last_order,"
        "recency_ratio,frequency,tier,segmen_rfm,status,channel_utama,jumlah_bills,revenue_at_risk")
    if chs:
        dc = [c for c in dc if c.get("channel_utama") in chs]
    hc = _holder_codes(holders)
    if hc is not None:
        dc = [c for c in dc if c["customer_code"] in hc]
    n = len(dc)
    total_rev = sum(float(c.get("total_revenue") or 0) for c in dc)
    ints = [float(c["interval_normal_hari"]) for c in dc if c.get("interval_normal_hari")]
    # Status recency (Aktif / Tidak Aktif / Hilang)
    st_agg = defaultdict(lambda: {"count":0,"revenue":0.0})
    for c in dc:
        s = status_recency(c.get("days_since_last_order"))
        st_agg[s]["count"]+=1; st_agg[s]["revenue"]+=float(c.get("total_revenue") or 0)
    status_dist = [{"status":s,"count":st_agg[s]["count"],"revenue":round(st_agg[s]["revenue"]),
                    "pct":round(st_agg[s]["count"]/n*100,1) if n else 0} for s in STATUS_ORDER]
    kpi = {
        "total_customers": n,
        "avg_rev_per_customer": round(total_rev/n) if n else 0,
        "avg_retention_days": round(sum(ints)/len(ints),1) if ints else 0,
        "aktif": st_agg["Aktif"]["count"],
        "tidak_aktif": st_agg["Tidak Aktif"]["count"],
        "hilang": st_agg["Hilang"]["count"],
    }
    # Tier distribution (urut Tier 1 -> Tier 13)
    tier = defaultdict(lambda: {"count":0,"revenue":0.0,"mon":0.0})
    for c in dc:
        t = tier[c.get("tier") or "-"]; t["count"]+=1
        t["revenue"]+=float(c.get("total_revenue") or 0); t["mon"]+=float(c.get("monetary") or 0)
    tier_dist = [{"tier":k,"count":tier[k]["count"],"revenue":round(tier[k]["revenue"]),
                  "avg_monthly":round(tier[k]["mon"]/tier[k]["count"]) if tier[k]["count"] else 0,
                  "pct_rev":round(tier[k]["revenue"]/total_rev*100,1) if total_rev else 0}
                 for k in TIER_ORDER if k in tier]
    # RFM bubble + segmen
    seg = defaultdict(lambda: {"count":0,"revenue":0.0,"rec":0.0,"freq":0.0})
    for c in dc:
        s = c.get("segmen_rfm")
        if not s: continue
        v = seg[s]; v["count"]+=1; v["revenue"]+=float(c.get("total_revenue") or 0)
        v["rec"]+=float(c.get("days_since_last_order") or 0); v["freq"]+=float(c.get("frequency") or 0)
    rfm_bubble = [{"segment":k,"count":v["count"],"revenue":round(v["revenue"]),
                   "avg_recency_days":round(v["rec"]/v["count"]) if v["count"] else 0,
                   "avg_frequency":round(v["freq"]/v["count"],1) if v["count"] else 0}
                  for k,v in seg.items()]
    # Konsentrasi (pareto customer)
    revs = sorted((float(c.get("total_revenue") or 0) for c in dc), reverse=True)
    top10 = round(sum(revs[:10])/total_rev*100,1) if total_rev else 0
    cum=0; pareto=[]
    for i,r in enumerate(revs[:50]):
        cum+=r; pareto.append({"rank":i+1,"cum":round(cum/total_rev*100,1) if total_rev else 0})
    # Reorder behaviour
    bills_dist = defaultdict(int)
    for c in dc:
        b = int(c.get("jumlah_bills") or 0)
        key = "1" if b<=1 else "2-3" if b<=3 else "4-6" if b<=6 else "7-12" if b<=12 else "13+"
        bills_dist[key]+=1
    repeat_rate = round(sum(1 for c in dc if int(c.get("jumlah_bills") or 0)>1)/n*100,1) if n else 0
    interval_dist = defaultdict(int)
    for iv in ints:
        key = "<7h" if iv<7 else "7-14h" if iv<14 else "15-30h" if iv<30 else "31-60h" if iv<60 else "61-90h" if iv<90 else ">90h"
        interval_dist[key]+=1

    return {"kpi":kpi, "tier_dist":tier_dist, "status_dist":status_dist,
            "concentration":{"top10_pct":top10,"pareto":pareto},
            "reorder":{"repeat_rate":repeat_rate,
                       "bills_dist":[{"k":k,"v":bills_dist[k]} for k in ["1","2-3","4-6","7-12","13+"]],
                       "interval_dist":[{"k":k,"v":interval_dist[k]} for k in ["<7h","7-14h","15-30h","31-60h","61-90h",">90h"]]}}


LC_STATUSES = ("New", "Aktif", "Tidak Aktif", "Hilang")


def _lc_load(channels, holders):
    """Riwayat beli per customer dari agg_customer_month (SEMUA tahun):
    {customer: {indeks_bulan: revenue}}; indeks = tahun*12 + (bulan-1)."""
    chs = _csv(channels) if isinstance(channels, (str, type(None))) else channels
    db = get_client(); rows, i, step = [], 0, 1000
    while True:                                  # paging: semua tahun (>1000 baris)
        q = db.table("agg_customer_month").select("tahun,bulan,channel,customer_code,revenue")
        if chs: q = q.in_("channel", chs)
        d = q.range(i, i + step - 1).execute().data or []
        rows.extend(d)
        if len(d) < step: break
        i += step
    hc = _holder_codes(holders)
    act = defaultdict(lambda: defaultdict(float))
    for r in rows:
        if hc is not None and r.get("customer_code") not in hc:
            continue
        rv = float(r.get("revenue") or 0)
        if rv <= 0:
            continue
        act[r["customer_code"]][int(r["tahun"]) * 12 + int(r["bulan"]) - 1] += rv
    return act


def _lc_prepare(act):
    """Per customer: bulan-bulan beli terurut + prefix sum revenue (untuk avg belanja per bulan aktif s.d. k)."""
    prep = {}
    for c, m in act.items():
        ks = sorted(m); pref = [0.0]
        for k in ks: pref.append(pref[-1] + m[k])
        prep[c] = (ks, pref)
    return prep


def _lc_state(ks, pref, k):
    """Status customer di akhir bulan k + avg belanja/bulan aktif s.d. k. None = belum jadi customer."""
    import bisect
    if not ks or ks[0] > k:
        return None, 0.0
    j = bisect.bisect_right(ks, k)
    avg = pref[j] / j
    if ks[0] == k:
        return "New", avg
    g = k - ks[j - 1]
    return ("Aktif" if g <= 2 else "Tidak Aktif" if g <= 5 else "Hilang"), avg


def _lifecycle_codes(lc_month, lc_status, channels, holders):
    """Kode customer berstatus lc_status di akhir bulan lc_month ('YYYY-MM'). None = tanpa filter."""
    if not lc_month or lc_status not in LC_STATUSES:
        return None
    y, m = (int(x) for x in lc_month.split("-")[:2]); k = y * 12 + m - 1
    out = set()
    for c, (ks, pref) in _lc_prepare(_lc_load(channels, holders)).items():
        st, _ = _lc_state(ks, pref, k)
        if st == lc_status:
            out.add(c)
    return out


@router.get("/customer-lifecycle")
def customer_lifecycle(years: Optional[str] = Query(None), channels: Optional[str] = Query(None),
                       holders: Optional[str] = Query(None)):
    """Potret status customer per bulan (saling lepas, bisa ditumpuk):
    New = pembelian pertama sepanjang sejarah di bulan itu;
    Aktif = beli terakhir <=2 bulan sebelum (bulan itu, -1, -2), bukan New;
    Tidak Aktif = beli terakhir 3-5 bulan sebelumnya; Hilang = >=6 bulan sebelumnya.
    Nilai: rev_* = revenue BULAN ITU (New/Aktif); val_* = Σ avg belanja per bulan aktif s.d. bulan itu
    (Tidak Aktif = value at risk, Hilang = value lost).
    Riwayat dihitung dari SEMUA tahun yang tersedia; bulan yang ditampilkan ikut filter tahun."""
    yrs = {int(y) for y in _csv(years)}
    act = _lc_load(channels, holders)
    if not act:
        return []
    prep = _lc_prepare(act)
    rev_m = defaultdict(float)
    for m in act.values():
        for k, v in m.items(): rev_m[k] += v
    lo = min(ks[0] for ks, _ in prep.values()); hi = max(ks[-1] for ks, _ in prep.values())
    MONTHS_ = ["Jan","Feb","Mar","Apr","Mei","Jun","Jul","Agu","Sep","Okt","Nov","Des"]
    out = []
    for k in range(lo, hi + 1):
        y, mo = divmod(k, 12); mo += 1
        if yrs and y not in yrs:
            continue
        cnt = {s_: 0 for s_ in LC_STATUSES}; rev = {s_: 0.0 for s_ in LC_STATUSES}; val = {s_: 0.0 for s_ in LC_STATUSES}
        for c, (ks, pref) in prep.items():
            st, avg = _lc_state(ks, pref, k)
            if st is None:
                continue
            cnt[st] += 1; rev[st] += act[c].get(k, 0.0); val[st] += avg
        out.append({"label": f"{MONTHS_[mo-1]} {str(y)[2:]}", "tahun": y, "bulan": mo,
                    **cnt, "total": sum(cnt.values()), "revenue": round(rev_m.get(k, 0.0)),
                    "rev_new": round(rev["New"]), "rev_aktif": round(rev["Aktif"]),
                    "val_tidak_aktif": round(val["Tidak Aktif"]), "val_hilang": round(val["Hilang"]),
                    "riwayat_bulan": k - lo})   # bulan sejak data mulai (utk tanda data awal)
    return out


@router.get("/customer-cohort")
def customer_cohort():
    rows = _fetch_all_rows("agg_cohort_retention", "cohort_bulan,bulan_ke_n,customer_aktif,pct_retained")
    return sorted(rows, key=lambda r:(r["cohort_bulan"], r["bulan_ke_n"]))


@router.get("/customer-list")
def customer_list(segment: Optional[str] = Query(None), tier: Optional[str] = Query(None),
                  status: Optional[str] = Query(None), channel: Optional[str] = Query(None),
                  search: Optional[str] = Query(None), holders: Optional[str] = Query(None),
                  ritme: Optional[str] = Query(None), kondisi: Optional[str] = Query(None),
                  lc_month: Optional[str] = Query(None), lc_status: Optional[str] = Query(None),
                  lc_channels: Optional[str] = Query(None),
                  page: int = Query(1), limit: int = Query(25)):
    dc = _fetch_all_rows("dim_customer",
        "customer_code,customer_name,tier,segmen_rfm,status,total_revenue,avg_spending_per_month_active,"
        "jumlah_bills,last_order_date,interval_normal_hari,days_since_last_order,recency_ratio,"
        "revenue_at_risk,salesperson_utama,salesperson_history,kode_c,channel_utama,"
        "kategori_favorit,item_favorit,item_favorit_desc,sub_item_favorit")
    # status recency dihitung live (menggantikan Active/Overdue/Lost lama)
    for c in dc:
        c["status"] = status_recency(c.get("days_since_last_order"))
    # cakupan pemegang (RBAC): customer masuk bila PERNAH dipegang salah satu SP di 'holders'
    # (pemegang saat ini ATAU ada di riwayat pemegang) -> satu customer bisa tampil di >1 SP.
    hset = {h.strip().lower() for h in (holders or "").split(",") if h.strip()} or None
    def ever_held(c):
        s = set()
        su = (c.get("salesperson_utama") or "").strip().lower()
        if su: s.add(su)
        for h in (c.get("salesperson_history") or []):
            nm = (h.get("slp_name") or "").strip().lower()
            if nm: s.add(nm)
        return s
    lcc = _lifecycle_codes(lc_month, lc_status, lc_channels, holders)   # klik Lifecycle Flow
    def keep(c):
        if lcc is not None and c["customer_code"] not in lcc: return False
        if hset is not None and not (ever_held(c) & hset): return False
        if ritme and _ritme(c.get("interval_normal_hari")) != ritme: return False
        if kondisi and _kondisi_ritme(c) != kondisi: return False
        if tier and tier!="all" and c.get("tier")!=tier: return False
        if status and status!="all":
            if status == "Perhatian":
                if c["status"] not in ("Tidak Aktif", "Hilang"): return False
            elif c["status"] != status: return False
        if channel and channel!="all" and c.get("channel_utama")!=channel: return False
        if search and search.lower() not in (c.get("customer_name") or "").lower(): return False
        return True
    rows = [c for c in dc if keep(c)]
    rows.sort(key=lambda c: -(float(c.get("total_revenue") or 0)))
    total = len(rows)
    start = (page-1)*limit
    return {"data": rows[start:start+limit], "total": total}


@router.get("/product-sku")
def product_sku(years: Optional[str] = Query(None), core_only: bool = Query(True)):
    """Pareto SKU (ABC) + efek volume vs harga, dari agg_sku_year."""
    yrs = [int(y) for y in _csv(years)]
    if not yrs:
        yrs = sorted({int(r["tahun"]) for r in _fetch_all_rows("agg_sku_year","tahun")}) or [2026]
    prev = {y-1 for y in yrs}; selset = set(yrs)
    fy = [str(y) for y in sorted(selset | prev)]
    rows = _fetch_all_rows("agg_sku_year", "item_no,tahun,revenue,quantity,harga_rata2,unit,jumlah_customer", years=fy)
    di = {d["item_no"]: d for d in _fetch_all_rows("dim_item", "item_no,item_desc,kategori,is_produk_inti")}
    agg = defaultdict(lambda: {"rev":0.,"prev":0.,"qty":0.,"qtyp":0.,"pr":0.,"prp":0.,"ns":0,"np":0,"unit":"","cust":0})
    for r in rows:
        it = r["item_no"]; y = int(r["tahun"]); d = di.get(it, {})
        if core_only and not d.get("is_produk_inti", True): continue
        a = agg[it]; a["unit"] = r.get("unit") or a["unit"]
        if y in selset:
            a["rev"]+=float(r.get("revenue") or 0); a["qty"]+=float(r.get("quantity") or 0)
            a["pr"]+=float(r.get("harga_rata2") or 0); a["ns"]+=1; a["cust"]=max(a["cust"], int(r.get("jumlah_customer") or 0))
        elif y in prev:
            a["prev"]+=float(r.get("revenue") or 0); a["qtyp"]+=float(r.get("quantity") or 0)
            a["prp"]+=float(r.get("harga_rata2") or 0); a["np"]+=1
    items = []
    for it, a in agg.items():
        if a["rev"] <= 0: continue
        price = a["pr"]/a["ns"] if a["ns"] else 0; pricep = a["prp"]/a["np"] if a["np"] else 0
        d = di.get(it, {})
        items.append({"item_no":it,"item_desc":d.get("item_desc"),"kategori":d.get("kategori"),
            "revenue":round(a["rev"]),"qty":round(a["qty"],1),"unit":a["unit"],"customers":a["cust"],
            "growth":_pct(a["rev"],a["prev"]),"delta":round(a["rev"]-a["prev"]),
            "vol_effect":round((a["qty"]-a["qtyp"])*pricep),"price_effect":round(a["qty"]*(price-pricep))})
    items.sort(key=lambda x:-x["revenue"])
    total = sum(i["revenue"] for i in items) or 1
    cum = 0
    for it in items:
        cum += it["revenue"]; it["cum_pct"] = round(cum/total*100,1)
        it["abc"] = "A" if it["cum_pct"]<=80 else "B" if it["cum_pct"]<=95 else "C"
    movers = sorted(items, key=lambda x:x["delta"])
    return {"pareto":items[:150], "n_sku":len(items),
            "a_count":sum(1 for it in items if it["abc"]=="A"),
            "movers":{"up":movers[-10:][::-1],"down":movers[:10]}}


@router.get("/discount")
def discount(years: Optional[str] = Query(None), core_only: bool = Query(True)):
    """PROMPT 6 — Diskon & Harga (agg_discount_category_month). Tanpa margin/HPP."""
    yrs = [int(y) for y in _csv(years)]
    prev = {y-1 for y in yrs}; selset = set(yrs)
    fy = [str(y) for y in sorted(selset | prev)] if yrs else None
    rows = _fetch_all_rows("agg_discount_category_month",
        "kategori,tahun,revenue_gross,revenue_net,disc_amount", years=fy)
    cat = defaultdict(lambda: {"gross":0.,"net":0.,"disc":0.,"netp":0.})
    tot = {"gross":0.,"net":0.,"disc":0.,"netp":0.}
    for r in rows:
        k = r["kategori"]; y = int(r["tahun"])
        if core_only and not config.is_produk_inti(k): continue
        gr=float(r.get("revenue_gross") or 0); nt=float(r.get("revenue_net") or 0); ds=float(r.get("disc_amount") or 0)
        c = cat[k]
        if (not yrs) or (y in selset):
            c["gross"]+=gr; c["net"]+=nt; c["disc"]+=ds; tot["gross"]+=gr; tot["net"]+=nt; tot["disc"]+=ds
        elif y in prev:
            c["netp"]+=nt; tot["netp"]+=nt
    by_cat = sorted(({"kategori":k,"disc_pct":round(v["disc"]/v["gross"]*100,1) if v["gross"] else 0,
                      "revenue":round(v["net"]),"disc_amount":round(v["disc"]),
                      "growth":_pct(v["net"],v["netp"])} for k,v in cat.items() if v["gross"]>0),
                     key=lambda x:-x["disc_pct"])
    kpi = {"revenue_gross":round(tot["gross"]),"revenue_net":round(tot["net"]),
           "disc_amount":round(tot["disc"]),
           "disc_pct":round(tot["disc"]/tot["gross"]*100,1) if tot["gross"] else 0,
           "disc_pct_prev": None,
           "net_growth":_pct(tot["net"],tot["netp"]) if tot["netp"] else None}
    return {"kpi":kpi, "by_cat":by_cat}


@router.get("/qa-reconcile")
def qa_reconcile():
    """PROMPT 7 — rekonsiliasi revenue lintas sumber agregat untuk beberapa filter."""
    out = []
    combos = [("2024 full",["2024"]),("2025 full",["2025"]),("2026 YTD",["2026"]),("Semua",None)]
    for label, yrs in combos:
        cat  = sum(float(r.get("revenue") or 0) for r in _fetch("agg_category_month","revenue",years=yrs))
        cust = sum(float(r.get("revenue") or 0) for r in _fetch("agg_customer_month","revenue",years=yrs))
        slp  = sum(float(r.get("revenue") or 0) for r in _fetch("agg_salesperson_month","revenue",years=yrs))
        base = cust or 1
        diff = max(abs(cat-base), abs(slp-base))/base
        out.append({"filter":label,"category":round(cat),"customer":round(cust),"salesperson":round(slp),
                    "max_diff_pct":round(diff*100,4),"status":"LOLOS" if diff<=0.0001 else "GAGAL"})
    return out


@router.get("/customer-detail")
def customer_detail(code: str = Query(...)):
    db = get_client()
    dc = db.table("dim_customer").select("*").eq("customer_code", code).limit(1).execute().data
    cats = db.table("agg_customer_category").select("kategori,revenue,qty_bills,last_purchase_date").eq("customer_code", code).execute().data or []
    months = db.table("agg_customer_month").select("tahun,bulan,revenue").eq("customer_code", code).execute().data or []
    mmap = defaultdict(float)
    for m in months: mmap[(int(m["tahun"]),int(m["bulan"]))] += float(m.get("revenue") or 0)
    timeline = [{"label":f"{y}-{mo:02d}","revenue":round(v)} for (y,mo),v in sorted(mmap.items())]
    return {"customer": dc[0] if dc else None,
            "categories": sorted(cats, key=lambda x:-(x.get("revenue") or 0)),
            "timeline": timeline}


@router.get("/customer-bridge")
def customer_bridge(years: Optional[str] = Query(None), channels: Optional[str] = Query(None),
                    holders: Optional[str] = Query(None)):
    """Revenue Bridge (waterfall) + Net Customer Growth (New - Lost)."""
    yrs = [int(y) for y in _csv(years)]
    if not yrs:
        yrs = sorted({int(r["tahun"]) for r in _fetch_all_rows("agg_customer_month","tahun")})[-1:] or [2026]
    prev = {y-1 for y in yrs}; selset = set(yrs)
    chs = _csv(channels)
    rows = _fetch("agg_customer_month", "tahun,bulan,channel,customer_code,revenue,status_lifecycle",
                  years=[str(y) for y in sorted(selset|prev)], channels=chs)
    hc = _holder_codes(holders)
    if hc is not None:
        rows = [r for r in rows if r.get("customer_code") in hc]
    cur_total=prev_total=new_rev=react_rev=0.0
    cur_cust=set(); prev_cust=set(); new_cust=set()
    for r in rows:
        y=int(r["tahun"]); rev=float(r.get("revenue") or 0); code=r.get("customer_code"); st=r.get("status_lifecycle")
        if y in selset:
            cur_total+=rev; cur_cust.add(code)
            if st=="new": new_rev+=rev; new_cust.add(code)
            elif st=="reactivated": react_rev+=rev
        elif y in prev:
            prev_total+=rev; prev_cust.add(code)
    repeat_churn_net = cur_total - prev_total - new_rev - react_rev
    bridge = [
        {"label":"Periode lalu","value":round(prev_total),"type":"base"},
        {"label":"Customer baru","value":round(new_rev),"type":"pos"},
        {"label":"Reactivated","value":round(react_rev),"type":"pos"},
        {"label":"Repeat & churn (net)","value":round(repeat_churn_net),"type":"net"},
        {"label":"Periode ini","value":round(cur_total),"type":"base"},
    ]
    lost = len(prev_cust - cur_cust)
    return {"bridge":bridge,
            "net_growth":{"new":len(new_cust),"lost":lost,"net":len(new_cust)-lost}}


@router.get("/sales-trend")
def sales_trend(years: Optional[str] = Query(None), channels: Optional[str] = Query(None)):
    """Revenue bulanan per salesperson (dijumlah lintas tahun terpilih) -> 12 nilai."""
    yrs = _csv(years); chs = _csv(channels)
    rows = _fetch_all_rows("agg_salesperson_month", "slp_name,bulan,channel,revenue", years=yrs or None)
    if chs:
        rows = [r for r in rows if r.get("channel") in chs]
    series = defaultdict(lambda: [0.0] * 12)
    for r in rows:
        b = int(r.get("bulan") or 0)
        if 1 <= b <= 12:
            m = match_salesperson(r["slp_name"])
            name = m["name"] if m else r["slp_name"]
            series[name][b-1] += float(r.get("revenue") or 0)
    return {k: [round(x) for x in v] for k, v in series.items()}


@router.get("/sales-mix")
def sales_mix(years: Optional[str] = Query(None), channels: Optional[str] = Query(None),
              months: Optional[str] = Query(None)):
    """Mix kategori per salesperson (100% stacked)."""
    yrs = _csv(years); chs = _csv(channels); mset = _month_set(months)
    rows = _fetch_all_rows("agg_salesperson_category_month", "slp_name,kategori,bulan,channel,revenue",
                           years=yrs or None)
    if chs:
        rows = [r for r in rows if r.get("channel") in chs]
    if mset:
        rows = [r for r in rows if int(r.get("bulan") or 0) in mset]
    mix = defaultdict(lambda: defaultdict(float))
    for r in rows:
        mix[r["slp_name"]][r.get("kategori") or "Lainnya"] += float(r.get("revenue") or 0)
    out = {}
    for slp, kats in mix.items():
        m = match_salesperson(slp)
        name = m["name"] if m else slp
        top = sorted(kats.items(), key=lambda x: -x[1])[:5]
        out[name] = [{"kategori": k, "revenue": round(v)} for k, v in top]
    return out


# ============================ TERRITORY (PROMPT 9) ============================
def _sel_years(years):
    yrs = [int(y) for y in _csv(years)]
    if not yrs:
        rows = _fetch_all_rows("agg_province_month", "tahun")
        yrs = sorted({int(r["tahun"]) for r in rows if r.get("tahun")})[-1:] or [2026]
    return sorted(yrs)


@router.get("/territory")
def territory(years: Optional[str] = Query(None),
              kategori: Optional[str] = Query(None),
              salesperson: Optional[str] = Query(None),
              months: Optional[str] = Query(None)):
    """Semua data page Territory kecuali drill: coverage banner, KPI, per-provinsi
    (peta/ranking/tabel/aktivasi/growth/depth), rollup pulau, rincian Non-Trade,
    heatmap coverage salesperson & penetrasi kategori."""
    yrs = _sel_years(years)
    latest = max(yrs); prev = latest - 1
    mos = set(int(m) for m in _csv(months)) if months else None

    prov_dim = {p["province_code"]: p for p in _fetch_all_rows("dim_province",
                "province_code,province_name,region_pulau")}
    apm = _fetch_all_rows("agg_province_month",
        "province_code,tahun,bulan,revenue,bills,customer_aktif,customer_baru,customer_lost,"
        "revenue_at_risk,customer_overdue,aov")
    dps = _fetch_all_rows("dim_province_stats",
        "province_code,tahun,customer_terdaftar,customer_aktif,customer_tidur,tingkat_aktivasi")
    apc = _fetch_all_rows("agg_province_category", "province_code,kategori,tahun,revenue,jumlah_customer")
    aps = _fetch_all_rows("agg_province_salesperson", "province_code,slp_name,tahun,revenue,jumlah_customer")

    # revenue per provinsi per tahun (untuk growth) + agregat periode terpilih
    rev_py = defaultdict(float)          # (pc, tahun) -> rev
    agg = defaultdict(lambda: {"rev": 0.0, "bills": 0, "overdue": 0, "at_risk": 0.0, "baru": 0})
    for r in apm:
        pc = r["province_code"]; y = int(r["tahun"]); b = int(r.get("bulan") or 0)
        rev = float(r.get("revenue") or 0)
        rev_py[(pc, y)] += rev
        if y in yrs and (mos is None or b in mos):
            a = agg[pc]
            a["rev"] += rev; a["bills"] += int(r.get("bills") or 0)
            a["overdue"] += int(r.get("customer_overdue") or 0)
            a["at_risk"] += float(r.get("revenue_at_risk") or 0)
            a["baru"] += int(r.get("customer_baru") or 0)

    dps_latest = {d["province_code"]: d for d in dps if int(d["tahun"]) == latest}

    # Status recency per provinsi (live dari dim_customer) -> % Tidak Aktif & Hilang.
    dcs = _fetch_all_rows("dim_customer", "province_code,days_since_last_order,is_territory")
    prov_status = defaultdict(lambda: {"non": 0, "total": 0})
    for c in dcs:
        pc = c.get("province_code")
        if not pc or c.get("is_territory") is False:
            continue
        ps = prov_status[pc]; ps["total"] += 1
        if status_recency(c.get("days_since_last_order")) in ("Tidak Aktif", "Hilang"):
            ps["non"] += 1

    # top kategori & salesperson dominan per provinsi (tahun terbaru)
    # kategori bersifat lifetime (agg_province_category disimpan tahun=0)
    kat_by_prov = defaultdict(list); slp_by_prov = defaultdict(list)
    for r in apc:
        kat_by_prov[r["province_code"]].append((r["kategori"], float(r.get("revenue") or 0)))
    for r in aps:
        if int(r["tahun"]) == latest:
            slp_by_prov[r["province_code"]].append((r["slp_name"], float(r.get("revenue") or 0)))

    total_rev_sel = sum(a["rev"] for a in agg.values())
    provinces_out = []
    for pc, p in prov_dim.items():
        a = agg.get(pc, {"rev": 0.0, "bills": 0, "overdue": 0, "at_risk": 0.0, "baru": 0})
        d = dps_latest.get(pc, {})
        aktif = int(d.get("customer_aktif") or 0)
        terdaftar = int(d.get("customer_terdaftar") or 0)
        tidur = int(d.get("customer_tidur") or 0)
        rev = a["rev"]
        cur = rev_py.get((pc, latest), 0.0); pre = rev_py.get((pc, prev), 0.0)
        growth = round((cur - pre) / pre * 100, 1) if pre else None
        kats = sorted(kat_by_prov.get(pc, []), key=lambda x: -x[1])
        slps = sorted(slp_by_prov.get(pc, []), key=lambda x: -x[1])
        slp_tot = sum(v for _, v in slps)
        provinces_out.append({
            "province_code": pc, "province_name": p["province_name"], "region_pulau": p["region_pulau"],
            "revenue": round(rev), "share": round(rev / total_rev_sel * 100, 1) if total_rev_sel else 0,
            "growth_yoy": growth, "bills": a["bills"],
            "aov": round(rev / a["bills"]) if a["bills"] else 0,
            "customer_aktif": aktif, "customer_terdaftar": terdaftar, "customer_tidur": tidur,
            "tingkat_aktivasi": float(d.get("tingkat_aktivasi") or 0),
            "rev_per_cust": round(rev / aktif) if aktif else 0,
            "nonaktif_rate": round(prov_status[pc]["non"] / prov_status[pc]["total"] * 100, 1) if prov_status[pc]["total"] else 0,
            "revenue_at_risk": round(a["at_risk"]), "customer_baru": a["baru"],
            "top_kategori": [k for k, _ in kats[:3]],
            "slp_dominan": slps[0][0] if slps else None,
            "slp_share": round(slps[0][1] / slp_tot * 100, 1) if slps and slp_tot else 0,
        })
    provinces_out.sort(key=lambda x: -x["revenue"])

    # rollup pulau
    reg = defaultdict(lambda: {"revenue": 0, "aktif": 0, "terdaftar": 0, "tidur": 0})
    for p in provinces_out:
        r = reg[p["region_pulau"]]
        r["revenue"] += p["revenue"]; r["aktif"] += p["customer_aktif"]
        r["terdaftar"] += p["customer_terdaftar"]; r["tidur"] += p["customer_tidur"]
    regions_out = [{"region_pulau": k, **v,
                    "tingkat_aktivasi": round(v["aktif"] / v["terdaftar"] * 100, 1) if v["terdaftar"] else 0}
                   for k, v in reg.items()]
    regions_out.sort(key=lambda x: -x["revenue"])

    # coverage banner (total = agg_category_month, agar rekonsiliasi dg Overview)
    acm = _fetch("agg_category_month", "tahun,bulan,revenue", years=[str(y) for y in yrs])
    total_all = sum(float(r.get("revenue") or 0) for r in acm
                    if (mos is None or int(r.get("bulan") or 0) in mos))
    nontrade = max(0.0, total_all - total_rev_sel)

    # rincian Non-Trade (lifetime dari dim_customer) — untuk drawer "lihat rincian"
    dc_non = _fetch_all_rows("dim_customer",
        "customer_code,customer_name,total_revenue,non_territory_type,is_territory")
    nt = defaultdict(lambda: {"revenue": 0.0, "n": 0})
    nt_entities = []
    for c in dc_non:
        if c.get("is_territory") is False:
            t = c.get("non_territory_type") or "Belum Terpetakan"
            nt[t]["revenue"] += float(c.get("total_revenue") or 0); nt[t]["n"] += 1
            nt_entities.append({"name": c.get("customer_name"), "type": t,
                                "revenue": round(float(c.get("total_revenue") or 0))})
    nt_entities.sort(key=lambda x: -x["revenue"])
    coverage_details = [{"type": k, "revenue": round(v["revenue"]), "n": v["n"]}
                        for k, v in sorted(nt.items(), key=lambda x: -x[1]["revenue"])]

    # KPI
    prov_aktif = sum(1 for p in provinces_out if p["revenue"] > 0)
    terbesar = provinces_out[0] if provinces_out else None
    growth_cand = [p for p in provinces_out if p["growth_yoy"] is not None and p["revenue"] > 0]
    growth_top = max(growth_cand, key=lambda x: x["growth_yoy"]) if growth_cand else None
    nat_terdaftar = sum(p["customer_terdaftar"] for p in provinces_out)
    nat_aktif = sum(p["customer_aktif"] for p in provinces_out)
    rpc_list = sorted([p["rev_per_cust"] for p in provinces_out if p["rev_per_cust"] > 0])
    rpc_med = rpc_list[len(rpc_list)//2] if rpc_list else 0

    # penetrasi kategori (top 12 kategori by revenue) & coverage salesperson (top 12)
    kat_tot = defaultdict(float)
    for r in apc:
        kat_tot[r["kategori"]] += float(r.get("revenue") or 0)
    top_kats = [k for k, _ in sorted(kat_tot.items(), key=lambda x: -x[1])[:12]]
    pen = {}
    for r in apc:
        if r["kategori"] not in top_kats:
            continue
        pc = r["province_code"]; d = dps_latest.get(pc, {})
        ak = int(d.get("customer_aktif") or 0)
        pen.setdefault(pc, {})[r["kategori"]] = round(int(r.get("jumlah_customer") or 0) / ak * 100, 1) if ak else 0

    slp_tot = defaultdict(float)
    for r in aps:
        if int(r["tahun"]) == latest:
            slp_tot[r["slp_name"]] += float(r.get("revenue") or 0)
    top_slps = [s for s, _ in sorted(slp_tot.items(), key=lambda x: -x[1])[:12]]
    cov = {}; single_dep = {}
    for pc, slps in slp_by_prov.items():
        tot = sum(v for _, v in slps)
        cov[pc] = {s: round(v) for s, v in slps if s in top_slps}
        single_dep[pc] = round(max((v for _, v in slps), default=0) / tot * 100, 1) if tot else 0

    return {
        "years": yrs, "latest_year": latest,
        "coverage": {"pct": round(total_rev_sel / total_all * 100, 1) if total_all else 0,
                     "territory_rev": round(total_rev_sel), "total_rev": round(total_all),
                     "nontrade_rev": round(nontrade)},
        "coverage_details": coverage_details, "nontrade_entities": nt_entities[:50],
        "kpi": {
            "prov_aktif": prov_aktif, "prov_total": len(prov_dim),
            "terbesar": {"name": terbesar["province_name"], "share": terbesar["share"]} if terbesar else None,
            "growth_top": {"name": growth_top["province_name"], "pct": growth_top["growth_yoy"]} if growth_top else None,
            "aktivasi": {"aktif": nat_aktif, "terdaftar": nat_terdaftar,
                         "pct": round(nat_aktif / nat_terdaftar * 100, 1) if nat_terdaftar else 0},
            "rev_per_aktif": round(total_rev_sel / nat_aktif) if nat_aktif else 0,
            "rev_per_aktif_median": rpc_med,
        },
        "provinces": provinces_out, "regions": regions_out,
        "penetration": {"kategori": top_kats, "data": pen},
        "coverage_salesperson": {"salespeople": top_slps, "data": cov, "single_dep": single_dep},
    }


@router.get("/territory-detail")
def territory_detail(province_code: str = Query(...), years: Optional[str] = Query(None)):
    """Drill satu provinsi: tren bulanan vs tahun lalu, akuisisi customer baru per bulan,
    daftar customer (dg flag 'tidur')."""
    yrs = _sel_years(years); latest = max(yrs); prev = latest - 1
    apm = _fetch_all_rows("agg_province_month",
        "province_code,tahun,bulan,revenue,customer_baru")
    apm = [r for r in apm if r["province_code"] == province_code]
    trend = {latest: [0.0]*12, prev: [0.0]*12}
    baru = [0]*12
    for r in apm:
        y = int(r["tahun"]); b = int(r.get("bulan") or 0)
        if 1 <= b <= 12:
            if y in trend:
                trend[y][b-1] += float(r.get("revenue") or 0)
            if y == latest:
                baru[b-1] += int(r.get("customer_baru") or 0)

    dc = _fetch_all_rows("dim_customer",
        "customer_code,customer_name,tier,segmen_rfm,salesperson_utama,status,"
        "days_since_last_order,total_revenue,province_code,is_territory")
    gmap = settings_store.get_customer_group_map()
    custs = []
    for c in dc:
        if c.get("province_code") != province_code:
            continue
        dsl = c.get("days_since_last_order")
        custs.append({
            "customer_code": c["customer_code"], "customer_name": c.get("customer_name"),
            "group": gmap.get(c["customer_code"]),
            "tier": c.get("tier"),
            "salesperson": c.get("salesperson_utama"), "status": status_recency(dsl),
            "days_since_last_order": dsl, "revenue": round(float(c.get("total_revenue") or 0)),
            "tidur": (dsl is None),   # terdaftar tapi belum pernah/lama tak beli
        })
    custs.sort(key=lambda x: -x["revenue"])
    return {"province_code": province_code,
            "trend": {"labels": MONTHS, "current": [round(x) for x in trend[latest]],
                      "prev": [round(x) for x in trend[prev]], "year": latest, "prev_year": prev},
            "acquisition": {"labels": MONTHS, "data": baru},
            "customers": custs}


@router.get("/territory-meta")
def territory_meta():
    """master_updated_at terbaru untuk footer 'Data wilayah per <tanggal>'."""
    db = get_client()
    try:
        r = db.table("customer_master").select("master_updated_at").order(
            "master_updated_at", desc=True).limit(1).execute().data
        return {"master_updated_at": (r[0]["master_updated_at"] if r else None)}
    except Exception:
        return {"master_updated_at": None}


# ============================ CUSTOMER GROUP (rollup client -> group induk) ============================
@router.get("/customer-groups")
def customer_groups(mode: str = Query("group"),
                    years: Optional[str] = Query(None),
                    channels: Optional[str] = Query(None),
                    holders: Optional[str] = Query(None)):
    """Ranking entitas customer: mode 'group' (grouped->group induk, tak ber-group tampil per nama)
    atau 'individu' (semua per customer). Hanya metrik yang bisa dijumlah (revenue, bills, customer,
    overdue, revenue_at_risk, growth). RFM/Tier tetap urusan mode individu di panel lain."""
    yrs = [int(y) for y in _csv(years)]
    if not yrs:
        r0 = _fetch_all_rows("agg_customer_month", "tahun")
        yrs = sorted({int(r["tahun"]) for r in r0}) or [2026]
    chs = _csv(channels)
    sel = set(yrs); prevset = {y - 1 for y in yrs}
    fetch_years = [str(y) for y in sorted(sel | prevset)]

    gmap = settings_store.get_customer_group_map()
    dc = {d["customer_code"]: d for d in _fetch_all_rows("dim_customer",
          "customer_code,customer_name,days_since_last_order,salesperson_utama")}

    acm = _fetch_all_rows("agg_customer_month", "customer_code,tahun,channel,revenue,bills",
                          years=fetch_years)
    if chs:
        acm = [r for r in acm if r.get("channel") in chs]
    hc = _holder_codes(holders)
    if hc is not None:                      # hanya outlet yang pernah dipegang SP terpilih
        acm = [r for r in acm if r.get("customer_code") in hc]
        dc = {k: v for k, v in dc.items() if k in hc}

    def entity_of(code):
        g = gmap.get(code)
        if mode == "group" and g:
            return ("g:" + g, g, True)
        nm = (dc.get(code, {}).get("customer_name")) or code
        return ("c:" + code, nm, False)

    # revenue per customer (periode & prev) untuk growth + rollup entitas
    ent = defaultdict(lambda: {"label": "", "is_group": False, "rev": 0.0, "rev_prev": 0.0,
                               "bills": 0, "codes": set()})
    for r in acm:
        code = r.get("customer_code")
        if not code:
            continue
        key, label, isg = entity_of(code)
        e = ent[key]; e["label"] = label; e["is_group"] = isg
        y = int(r["tahun"]); rev = float(r.get("revenue") or 0)
        if y in sel:
            e["rev"] += rev; e["bills"] += int(r.get("bills") or 0); e["codes"].add(code)
        elif y in prevset:
            e["rev_prev"] += rev

    # overdue & at-risk per entitas dari dim_customer
    for code, d in dc.items():
        key, label, isg = entity_of(code)
        if key not in ent:
            continue
        e = ent[key]
        e.setdefault("nonaktif", 0)
        e.setdefault("slp", defaultdict(float))
        if status_recency(d.get("days_since_last_order")) in ("Tidak Aktif", "Hilang"):
            e["nonaktif"] += 1
        if d.get("salesperson_utama"):
            e["slp"][d["salesperson_utama"]] += 1

    out = []
    for key, e in ent.items():
        slp = e.get("slp") or {}
        top_slp = max(slp.items(), key=lambda x: x[1])[0] if slp else None
        rev = e["rev"]
        out.append({
            "key": key, "label": e["label"], "is_group": e["is_group"],
            "revenue": round(rev), "revenue_prev": round(e["rev_prev"]),
            "growth_yoy": _pct(rev, e["rev_prev"]),
            "bills": e["bills"], "n_customers": len(e["codes"]),
            "aov": round(rev / e["bills"]) if e["bills"] else 0,
            "nonaktif": e.get("nonaktif", 0),
            "salesperson": top_slp,
        })
    out.sort(key=lambda x: -x["revenue"])

    total = sum(o["revenue"] for o in out) or 1
    for o in out:
        o["share"] = round(o["revenue"] / total * 100, 1)
    top5 = round(sum(o["revenue"] for o in out[:5]) / total * 100, 1)
    top10 = round(sum(o["revenue"] for o in out[:10]) / total * 100, 1)
    n_group = sum(1 for o in out if o["is_group"])
    return {"mode": mode, "years": yrs, "total_revenue": round(total),
            "n_entities": len(out), "n_group": n_group,
            "concentration": {"top5": top5, "top10": top10},
            "entities": out}


def _fetch_paged(table, cols, year=None):
    """Ambil semua baris (lewati batas 1000) via range paging."""
    db = get_client()
    out, step, i = [], 1000, 0
    while True:
        q = db.table(table).select(cols)
        if year is not None:
            q = q.eq("tahun", int(year))
        d = q.range(i, i + step - 1).execute().data or []
        out.extend(d)
        if len(d) < step:
            break
        i += step
    return out


@router.get("/pos-achievement")
def pos_achievement(year: Optional[int] = Query(None), channels: Optional[str] = Query(None),
                    months: Optional[str] = Query(None)):
    """FASE 3: pencapaian per Kode C (pos) & per orang, dari mapping + target_c.
    Target menempel ke POS. Achievement per pos (lanjut) + per orang (angka sendiri).
    'changes' = bulan terjadi pergantian salesperson (utk penanda di line chart)."""
    from datetime import date
    if not year:
        yl = _fetch_all_rows("target_c", "tahun")
        year = max([int(r["tahun"]) for r in yl], default=2026)
    # Target per Kode C berasal dari file K25 -> pencapaian selalu dibanding revenue K25.
    chs = {"K25"}
    # Periode: hanya bulan terpilih yang dihitung (revenue, target, sisa gap Opsi A).
    mset = _month_set(months) or set(range(1, 13))

    c2 = {}
    for r in _fetch_paged("map_customer_c", "customer_code,kode_c,valid_to"):
        if r.get("valid_to") is None:
            c2[r["customer_code"]] = r["kode_c"]

    ns = {r["kode_c"] for r in _fetch_all_rows("kode_c_meta", "kode_c,is_non_sales") if r.get("is_non_sales")}
    def is_ns(k): return k in ns or config.is_non_sales_c(k)

    tgt = defaultdict(dict)
    for r in _fetch_all_rows("target_c", "kode_c,tahun,bulan,target"):
        if int(r["tahun"]) == year:
            tgt[r["kode_c"]][int(r["bulan"])] = float(r.get("target") or 0)

    assign = defaultdict(list)
    for r in _fetch_all_rows("map_c_salesperson", "kode_c,slp_name,valid_from,valid_to"):
        assign[r["kode_c"]].append((r["valid_from"], r.get("valid_to"), r["slp_name"]))

    def holder(kc, m):
        ref = date(year, m, 1)
        for vf, vt, nm in assign.get(kc, []):
            f = date.fromisoformat(vf); t = date.fromisoformat(vt) if vt else None
            if f <= ref and (t is None or t >= ref):
                return nm
        return None
    def holder_now(kc):
        for vf, vt, nm in assign.get(kc, []):
            if vt is None:
                return nm
        return holder(kc, 12)

    spv_assign = defaultdict(list)
    for r in _fetch_all_rows("map_c_spv", "kode_c,spv,valid_from,valid_to"):
        spv_assign[r["kode_c"]].append((r["valid_from"], r.get("valid_to"), r["spv"]))
    def spv_holder(kc, m):
        ref = date(year, m, 1)
        for vf, vt, nm in spv_assign.get(kc, []):
            f = date.fromisoformat(vf); t = date.fromisoformat(vt) if vt else None
            if f <= ref and (t is None or t >= ref):
                return nm
        return None
    def spv_now(kc):
        for vf, vt, nm in spv_assign.get(kc, []):
            if vt is None:
                return nm
        return spv_holder(kc, 12)

    rev = defaultdict(lambda: defaultdict(float)); bil = defaultdict(lambda: defaultdict(int))
    for r in _fetch_paged("agg_customer_month", "customer_code,tahun,bulan,channel,revenue,bills", year=year):
        if chs and r.get("channel") not in chs:
            continue
        kc = c2.get(r["customer_code"])
        if not kc:
            continue
        m = int(r["bulan"])
        rev[kc][m] += float(r.get("revenue") or 0); bil[kc][m] += int(r.get("bills") or 0)

    pos = []
    person = defaultdict(lambda: {"rev": 0.0, "tgt": 0.0, "pos": set()})
    spv = defaultdict(lambda: {"rev": 0.0, "tgt": 0.0, "pos": set()})
    spv2 = defaultdict(lambda: {"cur": 0.0, "prev": 0.0, "none": 0.0})  # stacked: sekarang / sebelumnya / tanpa pemegang
    person_a = defaultdict(float)                                       # Opsi A: target = sisa gap saat serah-terima
    for kc in sorted(set(rev) | set(tgt)):
        if is_ns(kc):
            continue
        hb = {m: holder(kc, m) for m in range(1, 13)}
        changes = [{"bulan": m, "dari": hb[m - 1], "ke": hb[m]}
                   for m in range(2, 13) if hb[m] and hb[m - 1] and hb[m] != hb[m - 1]]
        # Satu basis utk label & bar: SPV yang memegang pos DI BULAN ITU (fallback SPV saat ini).
        # Bulan tanpa pemegang SP -> 'none' (tidak dihitung ke pencapaian).
        cur_sp = holder_now(kc); full_t = sum(t for mm, t in tgt[kc].items() if mm in mset)
        months = []; tr = tt = tn = 0.0
        for m in range(1, 13):
            if m not in mset:
                continue
            rv = rev[kc].get(m, 0.0); tg = tgt[kc].get(m, 0.0)
            if rv == 0 and tg == 0:
                continue
            h = hb[m]
            months.append({"bulan": m, "revenue": round(rv), "target": round(tg),
                           "pct": round(rv / tg * 100, 1) if tg else None, "holder": h})
            tt += tg
            sh = spv_holder(kc, m) or spv_now(kc)
            if sh:
                spv[sh]["tgt"] += tg; spv[sh]["pos"].add(kc)
            if not h:
                tn += rv
                if sh:
                    spv2[sh]["none"] += rv
                continue
            tr += rv
            person[h]["rev"] += rv; person[h]["tgt"] += tg; person[h]["pos"].add(kc)
            if sh:
                spv[sh]["rev"] += rv
                spv2[sh]["cur" if h == cur_sp else "prev"] += rv
        spv_changes = [{"bulan": m, "dari": spv_holder(kc, m - 1), "ke": spv_holder(kc, m)}
                       for m in range(2, 13) if spv_holder(kc, m) and spv_holder(kc, m - 1) and spv_holder(kc, m) != spv_holder(kc, m - 1)]
        # --- Opsi A: target tiap pemegang = target pos penuh - realisasi PEMEGANG sebelum dia ---
        # (revenue di bulan tanpa pemegang tidak mengurangi sisa gap)
        cum = 0.0; prev_h = None
        for m in range(1, 13):
            if m not in mset:
                continue
            h = hb[m]; rv = rev[kc].get(m, 0.0)
            if h and h != prev_h:
                person_a[h] += max(full_t - cum, 0.0)
                prev_h = h
            if h:
                cum += rv
        if not months:
            continue   # pos tanpa revenue & target di periode terpilih
        pos.append({"kode_c": kc, "salesperson_now": holder_now(kc), "spv_now": spv_now(kc),
                    "total_revenue": round(tr), "total_target": round(tt), "revenue_unassigned": round(tn),
                    "pct": round(tr / tt * 100, 1) if tt else None,
                    "months": months, "changes": changes, "spv_changes": spv_changes})
    pos.sort(key=lambda x: -x["total_revenue"])
    persons = [{"slp_name": k, "revenue": round(v["rev"]), "target": round(v["tgt"]),
                "pct": round(v["rev"] / v["tgt"] * 100, 1) if v["tgt"] else None,
                # Opsi A: target = sisa gap saat serah-terima; pct_sisa = realisasi / sisa gap
                "target_sisa": round(person_a.get(k, 0.0)),
                "pct_sisa": round(v["rev"] / person_a[k] * 100, 1) if person_a.get(k) else None,
                "pos": sorted(v["pos"])} for k, v in person.items()]
    persons.sort(key=lambda x: -x["revenue"])
    spvs = [{"spv": k, "revenue": round(v["rev"]), "target": round(v["tgt"]),
             "pct": round(v["rev"] / v["tgt"] * 100, 1) if v["tgt"] else None,
             # stacked: kontribusi pemegang sekarang vs sebelumnya
             "rev_cur": round(spv2.get(k, {}).get("cur", 0.0)),
             "rev_prev": round(spv2.get(k, {}).get("prev", 0.0)),
             "rev_none": round(spv2.get(k, {}).get("none", 0.0)),
             "pos": sorted(v["pos"])} for k, v in spv.items()]
    spvs.sort(key=lambda x: -x["revenue"])
    return {"year": year, "pos": pos, "persons": persons, "spvs": spvs}


@router.get("/salesperson-months")
def salesperson_months(slp: str = Query(...), year: int = Query(...),
                       channels: Optional[str] = Query(None), top: int = Query(5)):
    """Detail bulan-per-bulan untuk drawer Sales Performance:
    - revenue & target per bulan (tahun terpilih) + %ach + MoM
    - top customer penyumbang tiap bulan (utk tooltip)
    - daftar customer yang dipegang (top by revenue tahun itu)
    Target per bulan = Σ target_c pos yang DIPEGANG slp pada bulan tsb (holder effective-dated).
    """
    db = get_client()
    chs = set(_csv(channels))

    # ---- revenue per (customer, bulan) dari agg_salesperson_customer_month ----
    out, step, i = [], 1000, 0
    while True:
        q = (db.table("agg_salesperson_customer_month")
             .select("customer_code,bulan,channel,revenue")
             .eq("slp_name", slp).eq("tahun", int(year)))
        d = q.range(i, i + step - 1).execute().data or []
        out.extend(d)
        if len(d) < step:
            break
        i += step
    rev_m = defaultdict(float)                       # bulan -> revenue
    cust_m = defaultdict(lambda: defaultdict(float)) # bulan -> code -> revenue
    cust_y = defaultdict(float)                       # code -> revenue (tahun)
    for r in out:
        if chs and r.get("channel") not in chs:
            continue
        mo = int(r["bulan"]); rv = float(r.get("revenue") or 0); code = r["customer_code"]
        rev_m[mo] += rv; cust_m[mo][code] += rv; cust_y[code] += rv

    # ---- target per bulan: holder pos effective-dated ----
    asg = defaultdict(list)
    for r in _fetch_all_rows("map_c_salesperson", "kode_c,slp_name,valid_from,valid_to"):
        asg[r["kode_c"]].append((r["valid_from"], r.get("valid_to"), r["slp_name"]))
    def _hold(kc, mo):
        ref = f"{int(year):04d}-{mo:02d}-01"
        for vf, vt, nm in asg.get(kc, []):
            if ref >= vf and (vt is None or ref <= vt):
                return nm
        return None
    tgt_m = defaultdict(float)
    for r in _fetch_all_rows("target_c", "kode_c,tahun,bulan,target"):
        if int(r["tahun"]) != int(year):
            continue
        mo = int(r["bulan"])
        if _hold(r["kode_c"], mo) == slp:
            tgt_m[mo] += float(r.get("target") or 0)

    # ---- nama & status customer ----
    codes = list(cust_y.keys())
    names, status = {}, {}
    for j in range(0, len(codes), 200):
        sub = codes[j:j+200]
        dd = db.table("dim_customer").select("customer_code,customer_name,days_since_last_order,interval_normal_hari").in_("customer_code", sub).execute().data or []
        _lbl = {"aktif": "Aktif", "followup": "Follow Up", "hilang": "Hilang"}
        for c in dd:
            names[c["customer_code"]] = c.get("customer_name") or c["customer_code"]
            status[c["customer_code"]] = _lbl[config.kondisi_ritme(c.get("days_since_last_order"), c.get("interval_normal_hari"))]

    monthly, contributors = [], {}
    prev = None
    for mo in range(1, 13):
        rv = round(rev_m.get(mo, 0.0)); tg = round(tgt_m.get(mo, 0.0))
        mom = round((rv - prev) / prev * 100, 1) if prev else None
        monthly.append({"bulan": mo, "label": MONTHS[mo-1], "revenue": rv, "target": tg,
                        "pct": round(rv / tg * 100, 1) if tg else None, "mom": mom})
        prev = rv if rv else prev
        tops = sorted(cust_m.get(mo, {}).items(), key=lambda x: -x[1])[:top]
        contributors[mo] = [{"customer_code": c, "customer_name": names.get(c, c),
                             "revenue": round(v)} for c, v in tops]

    held = sorted(cust_y.items(), key=lambda x: -x[1])
    customers_held = [{"customer_code": c, "customer_name": names.get(c, c),
                       "revenue": round(v), "status": status.get(c)} for c, v in held]

    # matriks lengkap: baris = customer (urut total desc), kolom = 12 bulan, sel = revenue
    matrix = [{"customer_code": c, "customer_name": names.get(c, c), "status": status.get(c),
               "total": round(v),
               "months": [round(cust_m.get(mo, {}).get(c, 0.0)) for mo in range(1, 13)]}
              for c, v in held]
    month_totals = [round(rev_m.get(mo, 0.0)) for mo in range(1, 13)]

    yl = sorted({int(r["tahun"]) for r in _fetch_all_rows("target_c", "tahun")} |
                {int(year)})
    return {"slp_name": slp, "year": int(year), "monthly": monthly,
            "contributors": contributors, "customers_held": customers_held,
            "matrix": matrix, "month_totals": month_totals,
            "n_customers": len(codes), "years_available": yl}


@router.get("/customer-months")
def customer_months(code: str = Query(...), year: int = Query(...)):
    """Detail bulanan untuk drawer Customer Dashboard:
    - timeline semua tahun: revenue per bulan + SP PEMEGANG bulan itu (utk warna bar + tooltip).
      SP pemegang = resolusi map_customer_c -> map_c_salesperson pada tanggal tengah bulan;
      bulan tanpa mapping (2025 / non-K25) -> 'Tanpa Pemegang'.
    - matrix kategori x 12 bulan (tahun terpilih) + total per bulan.
    """
    db = get_client()
    step = 1000
    mcust, mslp = {}, {}
    for r in _fetch_all_rows("map_customer_c", "customer_code,kode_c,valid_from,valid_to"):
        mcust.setdefault(r["customer_code"], []).append((r["valid_from"], r.get("valid_to"), r["kode_c"]))
    for r in _fetch_all_rows("map_c_salesperson", "kode_c,slp_name,valid_from,valid_to"):
        mslp.setdefault(r["kode_c"], []).append((r["valid_from"], r.get("valid_to"), r["slp_name"]))
    def _pick(lst, ds):
        for vf, vt, val in lst:
            if ds >= vf and (vt is None or ds <= vt):
                return val
        return None
    def holder(y, mo):
        ds = f"{y:04d}-{mo:02d}-15"
        kc = _pick(mcust.get(code, []), ds)
        if not kc:
            return "Tanpa Pemegang"
        return _pick(mslp.get(kc, []), ds) or "Tanpa Pemegang"

    # timeline semua tahun
    out, i = [], 0
    while True:
        d = (db.table("agg_customer_month").select("tahun,bulan,revenue")
             .eq("customer_code", code).range(i, i + step - 1).execute().data) or []
        out.extend(d)
        if len(d) < step:
            break
        i += step
    mmap = defaultdict(float)
    for r in out:
        mmap[(int(r["tahun"]), int(r["bulan"]))] += float(r.get("revenue") or 0)
    timeline = [{"label": f"{y}-{mo:02d}", "tahun": y, "bulan": mo,
                 "revenue": round(mmap[(y, mo)]), "salesperson": holder(y, mo)}
                for (y, mo) in sorted(mmap)]

    # matrix kategori x bulan (tahun terpilih)
    out2, i = [], 0
    while True:
        d = (db.table("agg_customer_category_month").select("kategori,bulan,revenue")
             .eq("customer_code", code).eq("tahun", int(year)).range(i, i + step - 1).execute().data) or []
        out2.extend(d)
        if len(d) < step:
            break
        i += step
    kat_m = defaultdict(lambda: defaultdict(float)); kat_tot = defaultdict(float)
    for r in out2:
        k = r.get("kategori") or "Lainnya"; mo = int(r["bulan"]); rv = float(r.get("revenue") or 0)
        kat_m[k][mo] += rv; kat_tot[k] += rv
    cats = sorted(kat_tot, key=lambda k: -kat_tot[k])
    matrix = [{"kategori": k, "total": round(kat_tot[k]),
               "months": [round(kat_m[k].get(mo, 0.0)) for mo in range(1, 13)]} for k in cats]
    month_totals = [round(sum(kat_m[k].get(mo, 0.0) for k in cats)) for mo in range(1, 13)]

    yl = sorted({y for (y, _) in mmap} | {int(year)})
    return {"code": code, "year": int(year), "timeline": timeline,
            "matrix": matrix, "month_totals": month_totals, "years_available": yl}


@router.get("/category-month-matrix")
def category_month_matrix(year: Optional[int] = Query(None), channels: Optional[str] = Query(None),
                          status: Optional[str] = Query(None), tier: Optional[str] = Query(None),
                          search: Optional[str] = Query(None), holders: Optional[str] = Query(None),
                          core_only: bool = Query(False)):
    """Matriks revenue kategori x bulan untuk SEMUA customer yang lolos filter
    (status recency, tier, nama, cakupan pemegang). Kategori = kolom Kategori resmi."""
    db = get_client()
    yl = sorted({int(r["tahun"]) for r in _fetch_all_rows("agg_category_month", "tahun") if r.get("tahun")})
    if not year:
        year = yl[-1] if yl else 2026
    chs = _csv(channels)

    # --- pilih customer (aturan sama dgn customer-list) ---
    dc = _fetch_all_rows("dim_customer",
        "customer_code,customer_name,tier,days_since_last_order,salesperson_utama,salesperson_history")
    hset = {h.strip().lower() for h in (holders or "").split(",") if h.strip()} or None
    q = (search or "").strip().lower()
    codes = set()
    for c in dc:
        st = status_recency(c.get("days_since_last_order"))
        if status and status != "all":
            if status == "Perhatian":
                if st not in ("Tidak Aktif", "Hilang"): continue
            elif st != status: continue
        if tier and tier != "all" and c.get("tier") != tier: continue
        if q and q not in (c.get("customer_name") or "").lower(): continue
        if hset is not None:
            ever = {(c.get("salesperson_utama") or "").strip().lower()}
            ever |= {(h.get("slp_name") or "").strip().lower() for h in (c.get("salesperson_history") or [])}
            if not (ever & hset): continue
        codes.add(c["customer_code"])

    # --- agregasi kategori x bulan ---
    kat_m = defaultdict(lambda: defaultdict(float)); kat_tot = defaultdict(float)
    active = set()
    i, step = 0, 1000
    while True:
        qq = (db.table("agg_customer_category_month").select("customer_code,kategori,bulan,channel,revenue")
              .eq("tahun", int(year)))
        if chs: qq = qq.in_("channel", chs)
        d = qq.range(i, i + step - 1).execute().data or []
        for r in d:
            code = r["customer_code"]
            if code not in codes: continue
            k = r.get("kategori") or "Lainnya"
            if core_only and not config.is_produk_inti(k): continue
            rv = float(r.get("revenue") or 0)
            kat_m[k][int(r["bulan"])] += rv; kat_tot[k] += rv
            if rv > 0: active.add(code)
        if len(d) < step: break
        i += step
    cats = sorted(kat_tot, key=lambda k: -kat_tot[k])
    matrix = [{"kategori": k, "total": round(kat_tot[k]),
               "months": [round(kat_m[k].get(mo, 0.0)) for mo in range(1, 13)]} for k in cats]
    month_totals = [round(sum(kat_m[k].get(mo, 0.0) for k in cats)) for mo in range(1, 13)]
    return {"year": int(year), "matrix": matrix, "month_totals": month_totals,
            "n_customers_filter": len(codes), "n_customers_beli": len(active), "years_available": yl}


# ---------- Ritme beli (dipakai panel 'Ritme Beli' & filter tabel customer) ----------
RITME_ORDER = ["Mingguan", "2 Mingguan", "Bulanan", "2 Bulanan", ">2 Bulan"]

def _ritme(iv):
    if not iv:
        return None
    iv = float(iv)
    return ("Mingguan" if iv <= 7 else "2 Mingguan" if iv <= 14 else "Bulanan" if iv <= 30
            else "2 Bulanan" if iv <= 60 else ">2 Bulan")

def _kondisi_ritme(c):
    """sesuai / telat / baru1x / hilang — selaras config.kondisi_ritme.
    telat  = beli terakhir > ritme beli normal (median jeda) dan belum >180 hari (= perlu follow up).
    hilang = beli terakhir > 180 hari. baru1x = belum punya ritme (baru sekali beli)."""
    d = c.get("days_since_last_order"); iv = c.get("interval_normal_hari")
    if d is None:
        return "hilang"
    d = float(d)
    if d > 180:
        return "hilang"
    if not iv:
        return "baru1x"          # belum punya ritme: baru sekali beli (atau semua nota di 1 hari)
    if d > float(iv):
        return "telat"
    return "sesuai"


@router.get("/customer-action")
def customer_action(years: Optional[str] = Query(None), channels: Optional[str] = Query(None),
                    status: Optional[str] = Query(None), tier: Optional[str] = Query(None),
                    search: Optional[str] = Query(None), holders: Optional[str] = Query(None),
                    top: int = Query(10)):
    """Panel aksi Customer Dashboard: Customer Kunci (top N + risiko), konsentrasi 80%,
    ritme beli (sesuai/telat/hilang) & one-time buyer. Ikut filter halaman + cakupan akses."""
    db = get_client()
    chs = _csv(channels)
    yl = sorted({int(r["tahun"]) for r in _fetch_all_rows("agg_category_month", "tahun") if r.get("tahun")})
    ysel = [int(y) for y in _csv(years)] or ([yl[-1]] if yl else [2026])
    cy = max(ysel); py = cy - 1

    # revenue per customer (tahun terpilih) + YoY periode setara
    rows, i, step = [], 0, 1000
    while True:
        q = db.table("agg_customer_month").select("customer_code,tahun,bulan,channel,revenue").in_("tahun", sorted(set(ysel) | {py}))
        if chs: q = q.in_("channel", chs)
        d = q.range(i, i + step - 1).execute().data or []
        rows.extend(d)
        if len(d) < step: break
        i += step
    max_m_cy = max([int(r["bulan"]) for r in rows if int(r["tahun"]) == cy] or [12])
    rev_sel = defaultdict(float); rev_cy = defaultdict(float); rev_py = defaultdict(float)
    for r in rows:
        y = int(r["tahun"]); m = int(r["bulan"]); v = float(r.get("revenue") or 0); c = r["customer_code"]
        if y in ysel: rev_sel[c] += v
        if y == cy and m <= max_m_cy: rev_cy[c] += v
        if y == py and m <= max_m_cy: rev_py[c] += v

    # customer yang lolos filter (aturan sama dgn tabel customer)
    dc = _fetch_all_rows("dim_customer",
        "customer_code,customer_name,tier,days_since_last_order,interval_normal_hari,jumlah_bills,"
        "monetary,salesperson_utama,salesperson_history,channel_utama,last_order_date")
    data_cutoff = max((c.get("last_order_date") or "" for c in dc), default="") or None
    hset = {h.strip().lower() for h in (holders or "").split(",") if h.strip()} or None
    qs = (search or "").strip().lower()
    cust = []
    for c in dc:
        st = status_recency(c.get("days_since_last_order"))
        if status and status != "all":
            if status == "Perhatian":
                if st not in ("Tidak Aktif", "Hilang"): continue
            elif st != status: continue
        if tier and tier != "all" and c.get("tier") != tier: continue
        if qs and qs not in (c.get("customer_name") or "").lower(): continue
        if hset is not None:
            ever = {(c.get("salesperson_utama") or "").strip().lower()}
            ever |= {(h.get("slp_name") or "").strip().lower() for h in (c.get("salesperson_history") or [])}
            if not (ever & hset): continue
        if chs and c.get("channel_utama") not in chs and rev_sel.get(c["customer_code"], 0) <= 0: continue
        c["_st"] = st; cust.append(c)

    # ---- Customer Kunci + konsentrasi ----
    tot = sum(rev_sel.get(c["customer_code"], 0.0) for c in cust)
    ranked = sorted((c for c in cust if rev_sel.get(c["customer_code"], 0) > 0),
                    key=lambda c: -rev_sel[c["customer_code"]])
    key = []
    for c in ranked[:top]:
        code = c["customer_code"]; r = rev_sel[code]
        yoy = round((rev_cy[code] - rev_py[code]) / rev_py[code] * 100, 1) if rev_py.get(code) else None
        kond = _kondisi_ritme(c)
        risiko = (kond in ("telat", "hilang")) or (yoy is not None and yoy <= -10)
        alasan = []
        if kond == "telat": alasan.append("lewat 2x ritme beli")
        if kond == "hilang": alasan.append(">6 bln tak beli")
        if yoy is not None and yoy <= -10: alasan.append(f"turun {abs(yoy)}% YoY")
        key.append({"customer_code": code, "customer_name": c.get("customer_name") or code,
                    "salesperson": c.get("salesperson_utama"), "revenue": round(r),
                    "share": round(r / tot * 100, 1) if tot else 0, "yoy": yoy, "status": c["_st"],
                    "days_since": c.get("days_since_last_order"), "interval": c.get("interval_normal_hari"),
                    "kondisi": config.kondisi_ritme(c.get("days_since_last_order"), c.get("interval_normal_hari")),
                    "avg_bulan": round(float(c.get("monetary") or 0)), "risiko": risiko, "alasan": alasan})
    top_share = round(sum(k["revenue"] for k in key) / tot * 100, 1) if tot else 0
    cum, n80 = 0.0, 0
    for c in ranked:
        cum += rev_sel[c["customer_code"]]; n80 += 1
        if tot and cum >= 0.8 * tot: break
    n_buyers = len(ranked)
    risk_key = [k for k in key if k["risiko"]]

    # ---- Kondisi ritme beli (saling lepas) + daftar kerja: customer telat dgn risiko terbesar ----
    kondisi = {"sesuai": 0, "telat": 0, "hilang": 0, "baru1x": 0}
    baru_3bln = 0; risk_telat = 0.0; telat = []
    for c in cust:
        kd = _kondisi_ritme(c); kondisi[kd] += 1
        if kd == "baru1x" and c.get("days_since_last_order") is not None and float(c["days_since_last_order"]) <= 90:
            baru_3bln += 1
        if kd == "telat":
            m = float(c.get("monetary") or 0); risk_telat += m
            telat.append({"customer_code": c["customer_code"], "customer_name": c.get("customer_name") or c["customer_code"],
                          "salesperson": c.get("salesperson_utama"), "interval": c.get("interval_normal_hari"),
                          "days_since": c.get("days_since_last_order"), "avg_bulan": round(m),
                          "last_order_date": c.get("last_order_date")})
    telat.sort(key=lambda x: -x["avg_bulan"])
    n_telat = kondisi["telat"]

    return {
        "year": cy, "years": ysel, "data_cutoff": data_cutoff, "n_customers": len(cust), "n_buyers": n_buyers, "total_revenue": round(tot),
        "key_customers": key, "top_share": top_share,
        "n_risk_key": len(risk_key), "risk_key_avg_bulan": round(sum(k["avg_bulan"] for k in risk_key)),
        "pareto80": {"n": n80, "pct_customer": round(n80 / n_buyers * 100, 1) if n_buyers else 0},
        "kondisi": kondisi, "n_telat": n_telat, "risk_telat": round(risk_telat),
        "baru_3bln": baru_3bln, "telat_top": telat[:30], "n_telat_list": len(telat),
    }


@router.get("/customer-export")
def customer_export(part: str = Query("summary"), mode: str = Query("individu"),
                    years: Optional[str] = Query(None), channels: Optional[str] = Query(None),
                    status: Optional[str] = Query(None), tier: Optional[str] = Query(None),
                    search: Optional[str] = Query(None), holders: Optional[str] = Query(None),
                    ritme: Optional[str] = Query(None), kondisi: Optional[str] = Query(None),
                    lc_month: Optional[str] = Query(None), lc_status: Optional[str] = Query(None),
                    page: int = Query(1), size: int = Query(8000)):
    """Data export Daftar Customer (dirakit jadi Excel di browser; dipecah per 'part' & halaman
    agar tiap respons kecil). part: summary | monthly | category | group.
    Aturan pilih customer sama dgn tabel (status, tier, cari, cakupan pemegang, ritme/kondisi).
    mode=group -> hanya customer anggota group (cari = nama group atau nama customer)."""
    db = get_client(); chs = _csv(channels)
    yl = sorted({int(r["tahun"]) for r in _fetch_all_rows("agg_category_month", "tahun") if r.get("tahun")})
    ysel = [int(y) for y in _csv(years)] or ([yl[-1]] if yl else [2026])
    gmap = settings_store.get_customer_group_map() if mode == "group" else {}

    dc = _fetch_all_rows("dim_customer",
        "customer_code,customer_name,channel_utama,kode_c,salesperson_utama,salesperson_history,tier,status,"
        "total_revenue,avg_spending_per_month_active,jumlah_bills,jumlah_bulan_aktif,first_order_date,last_order_date,"
        "days_since_last_order,interval_normal_hari,segmen_rfm,revenue_at_risk,kategori_favorit,item_favorit,"
        "item_favorit_desc,sub_item_favorit,province_name")
    hset = {h.strip().lower() for h in (holders or "").split(",") if h.strip()} or None
    qs = (search or "").strip().lower()
    lcc = _lifecycle_codes(lc_month, lc_status, channels, holders)   # klik Lifecycle Flow
    pick = {}
    for c in dc:
        if lcc is not None and c["customer_code"] not in lcc: continue
        st = status_recency(c.get("days_since_last_order"))
        if status and status != "all":
            if status == "Perhatian":
                if st not in ("Tidak Aktif", "Hilang"): continue
            elif st != status: continue
        if tier and tier != "all" and c.get("tier") != tier: continue
        grp = gmap.get(c["customer_code"]) if mode == "group" else None
        if mode == "group" and not grp: continue
        if qs and qs not in (c.get("customer_name") or "").lower() and qs not in (grp or "").lower(): continue
        if hset is not None:
            ever = {(c.get("salesperson_utama") or "").strip().lower()}
            ever |= {(h.get("slp_name") or "").strip().lower() for h in (c.get("salesperson_history") or [])}
            if not (ever & hset): continue
        if ritme and _ritme(c.get("interval_normal_hari")) != ritme: continue
        if kondisi and _kondisi_ritme(c) != kondisi: continue
        c["_status"] = st; c["_group"] = grp; pick[c["customer_code"]] = c
    codes = set(pick)

    def _paged_rows(table, cols):
        out, i, step = [], 0, 1000
        while True:
            q = db.table(table).select(cols).in_("tahun", ysel)
            if chs: q = q.in_("channel", chs)
            d = q.range(i, i + step - 1).execute().data or []
            out.extend(r for r in d if r.get("customer_code") in codes)
            if len(d) < step: break
            i += step
        return out

    if part == "summary":
        rows = []
        for c in sorted(pick.values(), key=lambda x: -(float(x.get("total_revenue") or 0))):
            hist = " | ".join(f'{h.get("slp_name")} ({str(h.get("dari") or "")[:10]} s/d {str(h.get("sampai"))[:10] if h.get("sampai") else "kini"})'
                              for h in (c.get("salesperson_history") or []))
            rows.append({
                "Kode Customer": c["customer_code"], "Nama Customer": c.get("customer_name"),
                **({"Group": c["_group"]} if mode == "group" else {}),
                "Channel Utama": c.get("channel_utama"), "Kode C": c.get("kode_c"),
                "Salesperson Saat Ini": c.get("salesperson_utama"), "Riwayat Pemegang": hist,
                "Status": c["_status"], "Kondisi Ritme": _kondisi_ritme(c), "Tier": c.get("tier"),
                "Segmen RFM": c.get("segmen_rfm"), "Total Revenue": round(float(c.get("total_revenue") or 0)),
                "Avg Belanja / Bulan Aktif": round(float(c.get("avg_spending_per_month_active") or 0)),
                "Bills": c.get("jumlah_bills"), "Bulan Aktif": c.get("jumlah_bulan_aktif"),
                "Ritme Beli Normal (hari)": c.get("interval_normal_hari"),
                "Hari Sejak Beli Terakhir": c.get("days_since_last_order"),
                "Pertama Beli": c.get("first_order_date"), "Terakhir Beli": c.get("last_order_date"),
                "Revenue at Risk": round(float(c.get("revenue_at_risk") or 0)),
                "Kategori Favorit": c.get("kategori_favorit"),
                "Item Favorit": c.get("sub_item_favorit") or c.get("item_favorit_desc") or c.get("item_favorit"),
                "Provinsi": c.get("province_name"),
            })
        return {"part": part, "years": ysel, "total": len(rows), "rows": rows}

    if part == "monthly":
        # SP pemegang per bulan (resolusi mapping pada tgl 15)
        mcust, mslp = {}, {}
        for r in _fetch_all_rows("map_customer_c", "customer_code,kode_c,valid_from,valid_to"):
            if r["customer_code"] in codes:
                mcust.setdefault(r["customer_code"], []).append((r["valid_from"], r.get("valid_to"), r["kode_c"]))
        for r in _fetch_all_rows("map_c_salesperson", "kode_c,slp_name,valid_from,valid_to"):
            mslp.setdefault(r["kode_c"], []).append((r["valid_from"], r.get("valid_to"), r["slp_name"]))
        def _pk(lst, ds):
            for vf, vt, v in lst:
                if ds >= vf and (vt is None or ds <= vt): return v
            return None
        agg = defaultdict(lambda: {"rev": 0.0, "bills": 0})
        for r in _paged_rows("agg_customer_month", "customer_code,tahun,bulan,channel,revenue,bills"):
            a = agg[(r["customer_code"], int(r["tahun"]), int(r["bulan"]))]
            a["rev"] += float(r.get("revenue") or 0); a["bills"] += int(r.get("bills") or 0)
        rows = []
        for (code, y, mo) in sorted(agg, key=lambda k: (pick[k[0]].get("customer_name") or "", k[1], k[2])):
            ds = f"{y:04d}-{mo:02d}-15"; kc = _pk(mcust.get(code, []), ds)
            sp = (_pk(mslp.get(kc, []), ds) if kc else None) or "Tanpa Pemegang"
            c = pick[code]; a = agg[(code, y, mo)]
            rows.append({"Kode Customer": code, "Nama Customer": c.get("customer_name"),
                         **({"Group": c["_group"]} if mode == "group" else {}),
                         "Tahun": y, "Bulan": mo, "Periode": f"{y}-{mo:02d}", "Kode C": kc,
                         "SP Pemegang Bulan Itu": sp, "Revenue": round(a["rev"]), "Bills": a["bills"]})
        tot = len(rows); s0 = (page - 1) * size
        return {"part": part, "years": ysel, "total": tot, "rows": rows[s0:s0 + size]}

    if part == "category":
        agg = defaultdict(lambda: [0.0] * 12)
        for r in _paged_rows("agg_customer_category_month", "customer_code,kategori,tahun,bulan,channel,revenue"):
            agg[(r["customer_code"], int(r["tahun"]), r.get("kategori") or "Lainnya")][int(r["bulan"]) - 1] += float(r.get("revenue") or 0)
        MON = ["Jan","Feb","Mar","Apr","Mei","Jun","Jul","Agu","Sep","Okt","Nov","Des"]
        keys = sorted(agg, key=lambda k: (pick[k[0]].get("customer_name") or "", k[1], -sum(agg[k])))
        rows = []
        for (code, y, kat) in keys:
            ms = agg[(code, y, kat)]; c = pick[code]
            rows.append({"Kode Customer": code, "Nama Customer": c.get("customer_name"),
                         **({"Group": c["_group"]} if mode == "group" else {}),
                         "Tahun": y, "Kategori": kat, **{MON[i]: round(ms[i]) for i in range(12)},
                         "Total": round(sum(ms))})
        tot = len(rows); s0 = (page - 1) * size
        return {"part": part, "years": ysel, "total": tot, "rows": rows[s0:s0 + size]}

    if part == "group":
        rev = defaultdict(float)
        for r in _paged_rows("agg_customer_month", "customer_code,tahun,channel,revenue"):
            rev[r["customer_code"]] += float(r.get("revenue") or 0)
        rows = [{"Group": c["_group"], "Kode Customer": code, "Nama Customer": c.get("customer_name"),
                 "Salesperson Saat Ini": c.get("salesperson_utama"), "Status": c["_status"],
                 "Revenue Periode": round(rev.get(code, 0.0)), "Terakhir Beli": c.get("last_order_date")}
                for code, c in pick.items()]
        rows.sort(key=lambda r: (r["Group"] or "", -r["Revenue Periode"]))
        return {"part": part, "years": ysel, "total": len(rows), "rows": rows}

    return {"error": "part tidak dikenal"}
