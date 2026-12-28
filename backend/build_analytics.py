"""
PROMPT 1 — Pengisi lapisan analitik.
Jalankan dari folder backend/ SETELAH menjalankan analytics_schema.sql di Supabase:
    python build_analytics.py

Alur: fetch transaksi bersih -> build semua dim_/agg_ di Python -> validasi
rekonsiliasi (gagal bila selisih revenue > 0.01%) -> upsert ke tabel.
"""
import sys, os, time, pickle
import statistics
from datetime import date
from collections import defaultdict
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
sys.path.insert(0, os.path.dirname(__file__))

import config
from utils.calculations import get_customer_tier
from sales_targets import match_salesperson

SWEEP = 1000
TOL = 0.0001   # 0.01%
PLACEHOLDER_SLP = "-No Sales Employee-"
_TOKO_CHANNELS = {"SUKSES JAYA", "NAMI", "BLOOMIE"}   # kelompok omset TOKO (Report Center)

COLS = ("id,document_number,posting_date,year,customer_code,customer_name,item_no,"
        "item_description,kategori,quantity,unit,harga_awal,harga_jual,"
        "disc_per_row,disc_for_document,new_row_total,slp_name,branch")


# ============================ FETCH ============================
def _retry(fn, tries=5):
    """Ulangi operasi jaringan dengan backoff (2,4,8,16s) — tahan kedip koneksi."""
    delay = 2
    for i in range(tries):
        try:
            return fn()
        except Exception as e:
            if i == tries - 1:
                raise
            print(f"\n  (koneksi error, retry {i+1}/{tries-1} setelah {delay}s: {str(e)[:70]})")
            time.sleep(delay); delay *= 2


import json
_D = os.path.dirname(__file__)
CJSONL = os.path.join(_D, ".rows_cache.jsonl")
CPOS   = os.path.join(_D, ".rows_cache.pos")
CDONE  = os.path.join(_D, ".rows_cache.done")

def _load_jsonl(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows

def fetch_clean(db, use_cache=False):
    """Baca data mentah dari SQLite LOKAL (bukan Supabase). Supabase hanya untuk agregat."""
    import local_store
    conn = local_store.connect()
    local_store.ensure_schema(conn)
    total = local_store.count(conn)
    if total == 0:
        print("SQLite lokal kosong. Jalankan dulu: python local_ingest.py <file.xlsx>")
        conn.close(); return []
    print(f"Membaca {total} baris dari SQLite lokal (tahun >= {config.MIN_YEAR})...")
    rows = []
    for r in local_store.iter_rows(conn, where="CAST(year AS INTEGER) >= ?", params=(config.MIN_YEAR,)):
        rows.append(r)
    conn.close()
    print(f"{len(rows)} baris siap diproses.")
    return rows


class DbRows:
    """Data mentah dari tabel `transactions` di PostgreSQL, dibaca streaming (server-side cursor).
    Bisa diiterasi berkali-kali (build_all & validate membaca lebih dari sekali) tanpa memuat
    seluruh baris ke memori — hanya hasil agregasinya yang disimpan."""
    COLS = ["document_number", "posting_date", "due_date", "customer_code", "customer_name",
            "item_no", "item_description", "kategori", "warehouse_code", "quantity", "unit",
            "harga_awal", "disc_per_row", "harga_jual", "row_total", "disc_for_document",
            "new_row_total", "slp_name", "branch", "status_payment", "sub_item", "year"]

    def __init__(self, dsn, min_year):
        self.dsn, self.min_year = dsn, int(min_year)
        self._n = None

    def __len__(self):
        if self._n is None:
            import psycopg
            with psycopg.connect(self.dsn) as c:
                self._n = c.execute("SELECT COUNT(*) FROM transactions WHERE year >= %s", [self.min_year]).fetchone()[0]
        return self._n

    def __bool__(self):
        return len(self) > 0

    def __iter__(self):
        import psycopg
        from decimal import Decimal
        from psycopg.rows import dict_row
        cols = ", ".join(self.COLS)
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor(name="tx_stream", row_factory=dict_row) as cur:
                cur.itersize = 20000
                cur.execute(f"SELECT {cols} FROM transactions WHERE year >= %s", [self.min_year])
                for r in cur:
                    for k in ("posting_date", "due_date"):
                        if r[k] is not None:
                            r[k] = r[k].isoformat()
                    for k, v in r.items():
                        if isinstance(v, Decimal):
                            r[k] = float(v)
                    if r["document_number"] is not None:
                        r["document_number"] = str(r["document_number"])
                    yield r


def raw_source():
    """'db' bila DATABASE_URL terisi (data mentah di server PostgreSQL), selain itu 'sqlite' (laptop)."""
    if "--source" in sys.argv:
        return sys.argv[sys.argv.index("--source") + 1]
    return "db" if (os.getenv("DATABASE_URL") or "").strip() and (os.getenv("DB_TARGET") or "").lower() != "supabase" else "sqlite"


def fetch_rows(db, use_cache=False):
    if raw_source() == "db":
        rows = DbRows(os.getenv("DATABASE_URL").strip().strip('"').strip("'"), config.MIN_YEAR)
        n = len(rows)
        if n == 0:
            print("Tabel transactions di database masih kosong.\n"
                  "Isi dulu: upload file lewat halaman Upload Data, atau (sekali saja) python load_history_to_db.py")
            return []
        print(f"Membaca {n:,} baris dari database (tabel transactions, tahun >= {config.MIN_YEAR}), streaming...")
        return rows
    return fetch_clean(db, use_cache=use_cache)


# ============================ HELPERS ============================
def _f(v):
    try: return float(v)
    except (TypeError, ValueError): return 0.0

def _month_diff(cohort, ym):
    (y0, m0), (y1, m1) = map(lambda s: (int(s[:4]), int(s[5:7])), (cohort, ym))
    return (y1 - y0) * 12 + (m1 - m0)

def q4(val, vals, rev=False):
    n = len(vals)
    if n == 0: return 1
    q25, q50, q75 = vals[n//4], vals[n//2], vals[min(n-1, 3*n//4)]
    if rev:  # nilai kecil = skor tinggi (dipakai untuk Recency ratio)
        return 4 if val<=q25 else 3 if val<=q50 else 2 if val<=q75 else 1
    return 4 if val>=q75 else 3 if val>=q50 else 2 if val>=q25 else 1

def rfm_segment(r, f, m):
    if r>=3 and f>=3 and m>=3: return "Champions"
    if f>=3 and m>=3:          return "Loyal"
    if r<=2 and f>=2 and m>=2: return "At Risk"
    if r==1 and f<=2:          return "Lost"
    if r>=3 and f<=2:          return "Promising"
    return "Need Attention"


# ============================ BUILD ============================
def build_all(rows, sp_master=None, resolver=None, holder_fn=None):
    sp_master = sp_master or {}
    # akumulator
    cust = defaultdict(lambda: {"rev":0.0,"names":defaultdict(float),"months":set(),"docs":set(),
                                "first":"","last":"","slp_rev":defaultdict(float),
                                "ch_rev":defaultdict(float),"kats":set(),"doc_date":{}})
    cm_firstdate = defaultdict(dict)                 # code -> {ym -> min tanggal}
    cm_slp_rev   = defaultdict(lambda: defaultdict(float))  # (code,y,m) -> slp -> rev

    asp   = defaultdict(lambda: {"rev":0.0,"docs":set(),"custs":set()})   # (slp,y,m,ch)
    ascust= defaultdict(lambda: {"rev":0.0,"docs":set()})                 # (slp,code,y,m,ch) -> File 1 detail
    acckm = defaultdict(lambda: {"rev":0.0,"docs":set()})                 # (code,kat,y,m,ch) -> File 2 detail
    abcm  = defaultdict(lambda: {"rev":0.0,"docs":set()})                 # (brand,code,y,m) -> reorder/File 3
    arbm  = defaultdict(float)                                            # (kelompok,y,m,ch) -> KPI omset
    ascm  = defaultdict(lambda: {"rev":0.0,"docs":set()})                 # (slp,kat,y,m,ch)
    askum_year = defaultdict(lambda: {"rev":0.0,"qty":0.0,"unit":"","custs":set()})  # (item,y)
    cm_ch_rev = defaultdict(lambda: defaultdict(float))                   # (code,y,m) -> ch -> rev
    acm   = defaultdict(lambda: {"rev":0.0,"docs":set(),"custs":set()})   # (kat,y,m,ch)
    askum = defaultdict(lambda: {"rev":0.0,"qty":0.0,"unit":"","custs":set()})  # (item,y,m)
    acustm= defaultdict(lambda: {"rev":0.0,"docs":set()})                 # (code,y,m,ch)
    cm_rev = defaultdict(float)                                           # (code,y,m) -> rev (semua channel)
    acc_cat = defaultdict(lambda: {"rev":0.0,"docs":set(),"last":""})     # (code,kat)
    disc  = defaultdict(lambda: {"gross":0.0,"net":0.0})                  # (kat,y,m)

    docdata = {}                     # doc -> {"cats":set,"year":y}
    katyear_docs = defaultdict(set)  # (kat,year) -> docs
    year_docs = defaultdict(set)     # year -> docs

    total_rev = 0.0
    slp_total = defaultdict(float)
    slp_first = {}                                             # slp -> tanggal transaksi pertama (tenure)
    slp_branch_rev = defaultdict(lambda: defaultdict(float))   # slp -> branch mentah -> rev (utk branch-mayoritas)
    cust_yr = defaultdict(lambda: defaultdict(float))          # code -> tahun -> rev (utk YoY tumbuh)
    slp_year_rev = defaultdict(lambda: defaultdict(float))     # slp -> tahun -> rev (utk AOV trend)
    slp_year_docs = defaultdict(lambda: defaultdict(set))      # slp -> tahun -> set(nota)
    cust_item_rev = defaultdict(float)                         # (code,item) -> rev (utk item favorit)
    cust_subitem_rev = defaultdict(float)                      # (code,sub_item) -> rev (utk sub item favorit, data 2026)
    slp_spv_rev = defaultdict(lambda: defaultdict(float))      # slp -> spv -> rev (utk SPV dominan, mode mapping)

    for r in rows:
        rev  = _f(r.get(config.REVENUE_COLUMN))
        total_rev += rev
        code = r.get("customer_code") or "UNKNOWN"
        doc  = r.get("document_number")
        pd_s = r.get("posting_date") or ""
        if len(pd_s) < 7:
            continue
        y, mo = int(pd_s[:4]), int(pd_s[5:7])
        ym = pd_s[:7]
        kat = (r.get("kategori") or "Lainnya")
        item = r.get("item_no")
        if resolver:
            slp, _spv = resolver(code, pd_s)
            slp_spv_rev[slp][_spv or "(Tanpa SPV)"] += rev
        else:
            slp = r.get("slp_name") or PLACEHOLDER_SLP
        ch  = config.branch_group(r.get("branch"))
        qty = _f(r.get("quantity"))
        hawal = _f(r.get("harga_awal"))

        c = cust[code]
        c["rev"] += rev
        c["names"][(r.get("customer_name") or "").strip() or code] += rev   # gabung nama per revenue
        c["months"].add(ym); c["kats"].add(kat)
        c["slp_rev"][slp] += rev; c["ch_rev"][ch] += rev
        if doc: c["docs"].add(doc)
        if pd_s:
            if pd_s > c["last"]: c["last"] = pd_s
            if not c["first"] or pd_s < c["first"]: c["first"] = pd_s
        if doc and pd_s:
            d = c["doc_date"].get(doc)
            if not d or pd_s < d: c["doc_date"][doc] = pd_s
            fd = cm_firstdate[code].get(ym)
            if not fd or pd_s < fd: cm_firstdate[code][ym] = pd_s
        cm_slp_rev[(code,y,mo)][slp] += rev

        slp_total[slp] += rev
        if pd_s and (slp not in slp_first or pd_s < slp_first[slp]):
            slp_first[slp] = pd_s
        slp_branch_rev[slp][r.get("branch") or "(KOSONG)"] += rev
        cust_yr[code][y] += rev
        slp_year_rev[slp][y] += rev
        if doc: slp_year_docs[slp][y].add(doc)
        if item: cust_item_rev[(code, item)] += rev
        sub = (r.get("sub_item") or "").strip()
        if sub and sub.lower() not in ("none", "nan"): cust_subitem_rev[(code, sub)] += rev
        cm_ch_rev[(code,y,mo)][ch] += rev
        a = asp[(slp,y,mo,ch)]; a["rev"]+=rev; a["custs"].add(code)
        if doc: a["docs"].add(doc)
        sc = ascust[(slp,code,y,mo,ch)]; sc["rev"]+=rev
        if doc: sc["docs"].add(doc)
        brand = config.brand_of(kat)
        kelompok = "TOKO" if ch in _TOKO_CHANNELS else ("BRAND" if brand else "LAINNYA")
        ck = acckm[(code,kat,y,mo,ch)]; ck["rev"]+=rev
        if doc: ck["docs"].add(doc)
        if brand:
            bc = abcm[(brand,code,y,mo)]; bc["rev"]+=rev
            if doc: bc["docs"].add(doc)
        arbm[(kelompok,y,mo,ch)] += rev
        s2 = ascm[(slp,kat,y,mo,ch)]; s2["rev"]+=rev
        if doc: s2["docs"].add(doc)
        k = acm[(kat,y,mo,ch)]; k["rev"]+=rev; k["custs"].add(code)
        if doc: k["docs"].add(doc)
        if item:
            sk = askum[(item,y,mo)]; sk["rev"]+=rev; sk["qty"]+=qty; sk["unit"]=r.get("unit") or sk["unit"]; sk["custs"].add(code)
            sy = askum_year[(item,y)]; sy["rev"]+=rev; sy["qty"]+=qty; sy["unit"]=r.get("unit") or sy["unit"]; sy["custs"].add(code)
        cmm = acustm[(code,y,mo,ch)]; cmm["rev"]+=rev
        if doc: cmm["docs"].add(doc)
        cm_rev[(code,y,mo)] += rev
        cc = acc_cat[(code,kat)]; cc["rev"]+=rev
        if doc: cc["docs"].add(doc)
        if pd_s > cc["last"]: cc["last"] = pd_s
        dd = disc[(kat,y,mo)]; dd["gross"] += hawal*qty; dd["net"] += rev

        if doc:
            dg = docdata.setdefault(doc, {"cats":set(),"year":y})
            dg["cats"].add(kat)
            katyear_docs[(kat,y)].add(doc)
            year_docs[y].add(doc)

    # ---------- dim_customer ----------
    cutoff = max((c["last"] for c in cust.values() if c["last"]), default=date.today().isoformat())
    cutoff_d = date.fromisoformat(cutoff)
    intervals_all = []
    dim_customer = {}
    for code, c in cust.items():
        months_active = len(c["months"]) or 1
        bills = len(c["docs"])
        avg_monthly = c["rev"]/months_active
        udates = sorted(set(c["doc_date"].values()))
        gaps = [ (date.fromisoformat(udates[i]) - date.fromisoformat(udates[i-1])).days
                 for i in range(1, len(udates)) ]
        gaps = [g for g in gaps if g > 0]
        interval = statistics.median(gaps) if gaps else None
        if interval: intervals_all.append(interval)
        days_since = (cutoff_d - date.fromisoformat(c["last"])).days if c["last"] else 9999
        if interval:
            ratio = round(days_since/interval, 3)
            status = "Lost" if days_since > config.LOST_MULTIPLIER*interval else ("Overdue" if days_since > interval else "Active")
        else:
            ratio, status = None, "Active"
        monetary = avg_monthly
        frequency = round(bills/months_active, 3)
        if holder_fn:
            _cur, _kc, _hist = holder_fn(code, c["last"])
            _hu = _cur or "Tanpa Pemegang"
        else:
            _hu = max(c["slp_rev"].items(), key=lambda x:x[1])[0] if c["slp_rev"] else None
            _kc, _hist = None, None
        dim_customer[code] = {
            "customer_code":code,
            "customer_name": "/".join(n for n,_ in sorted(c["names"].items(), key=lambda x:-x[1]) if n) or code,
            "first_order_date":c["first"] or None, "last_order_date":c["last"] or None,
            "total_revenue":round(c["rev"]), "jumlah_bulan_aktif":months_active,
            "avg_spending_per_month_active":round(avg_monthly),
            "tier":get_customer_tier(avg_monthly),
            "interval_normal_hari": round(interval,1) if interval is not None else None,
            "days_since_last_order":days_since, "recency_ratio":ratio,
            "frequency":frequency, "monetary":round(monetary),
            "segmen_rfm":"", "status":status,
            "salesperson_utama": _hu, "kode_c": _kc, "salesperson_history": _hist,
            "channel_utama": max(c["ch_rev"].items(), key=lambda x:x[1])[0] if c["ch_rev"] else None,
            # Revenue at Risk = avg belanja/bln aktif customer yang PERLU FOLLOW UP (kondisi_ritme)
            "revenue_at_risk": round(monetary) if config.kondisi_ritme(days_since, interval) == "followup" else 0,
            "jumlah_bills":bills, "jumlah_kategori_pernah_dibeli":len(c["kats"]),
        }

    # ---------- kategori favorit per customer (revenue tertinggi) ----------
    fav = {}   # code -> (kat, rev)
    for (code, kat), v in acc_cat.items():
        if code not in fav or v["rev"] > fav[code][1]:
            fav[code] = (kat, v["rev"])
    for code, d in dim_customer.items():
        d["kategori_favorit"] = fav[code][0] if code in fav else ""

    # ---------- SP HEALTH (portofolio by status 90/180 + YoY tumbuh) ----------
    _years = sorted({yy for c in cust_yr.values() for yy in c}) or [config.MIN_YEAR]
    CY = max(_years); PY = CY - 1
    sp_port = defaultdict(lambda: {"n": 0, "aktif": 0, "tidak": 0, "hilang": 0, "n_yoy": 0, "grown": 0, "retained": 0, "ret_aktif": 0})
    for code, d in dim_customer.items():
        sp = d.get("salesperson_utama")
        if not sp:
            continue
        days = d.get("days_since_last_order")
        p = sp_port[sp]; p["n"] += 1
        # Satu definisi (config.kondisi_ritme): aktif / perlu follow up / hilang. n = aktif + tidak + hilang.
        _k = config.kondisi_ritme(days, d.get("interval_normal_hari"))
        if _k == "aktif":
            p["aktif"] += 1; p["ret_aktif"] += 1
        elif _k == "followup":
            p["tidak"] += 1
        else:
            p["hilang"] += 1
        r_py = cust_yr[code].get(PY, 0); r_cy = cust_yr[code].get(CY, 0)
        if r_py > 0:
            p["n_yoy"] += 1
            if r_cy > 0:
                p["retained"] += 1          # beli tahun lalu DAN tahun ini = tertahan
            if r_cy > r_py:
                p["grown"] += 1

    # ---------- RFM (definisi terkoreksi: R=rasio, F=bills/bulan, M=avg/bulan) ----------
    gmed = statistics.median(intervals_all) if intervals_all else 30
    scored = list(dim_customer.values())
    def eff_r(d):
        return d["recency_ratio"] if d["recency_ratio"] is not None else round(d["days_since_last_order"]/gmed, 3)
    rvals = sorted(eff_r(d) for d in scored)
    fvals = sorted(d["frequency"] for d in scored)
    mvals = sorted(d["monetary"] for d in scored)
    seg_shift_old, seg_shift_new = {}, {}
    # perbandingan metode lama (recency mentah, bills mentah, revenue total) untuk laporan
    old_rvals = sorted(d["days_since_last_order"] for d in scored)
    old_fvals = sorted(d["jumlah_bills"] for d in scored)
    old_mvals = sorted(d["total_revenue"] for d in scored)
    for d in scored:
        r = q4(eff_r(d), rvals, rev=True); f = q4(d["frequency"], fvals); m = q4(d["monetary"], mvals)
        d["segmen_rfm"] = rfm_segment(r, f, m)
        seg_shift_new[d["customer_code"]] = d["segmen_rfm"]
        ro = q4(d["days_since_last_order"], old_rvals, rev=True); fo = q4(d["jumlah_bills"], old_fvals); mo_ = q4(d["total_revenue"], old_mvals)
        seg_shift_old[d["customer_code"]] = rfm_segment(ro, fo, mo_)
    moved = sum(1 for k in seg_shift_new if seg_shift_new[k] != seg_shift_old.get(k))

    # ---------- status lifecycle per (customer, tahun, bulan) ----------
    cm_status = {}
    for code, mdict in cm_firstdate.items():
        interval = dim_customer.get(code, {}).get("interval_normal_hari")
        months_sorted = sorted(mdict.items())                     # [(ym, firstdate)]
        for i, (ym, fd) in enumerate(months_sorted):
            y2, mo2 = int(ym[:4]), int(ym[5:7])
            if i == 0:
                st = "new"
            elif interval:
                gap = (date.fromisoformat(fd) - date.fromisoformat(months_sorted[i-1][1])).days
                st = "reactivated" if gap >= config.REACTIVATE_MULTIPLIER*interval else "repeat"
            else:
                st = "repeat"
            cm_status[(code, y2, mo2)] = st
    lifecycle_by_cm = cm_status

    # ---------- agg_customer_month (per channel) ----------
    agg_customer_month = [{"customer_code":code,"tahun":y,"bulan":mo,"channel":ch,
        "revenue":round(v["rev"]),"bills":len(v["docs"]),
        "status_lifecycle":cm_status.get((code,y,mo),"repeat")}
        for (code,y,mo,ch),v in acustm.items()]

    # ---------- agg_salesperson_month (+ lifecycle via slp dominan customer-bulan) ----------
    asp_life = defaultdict(lambda: {"new":0,"repeat":0,"react":0,"rev_new":0.0,"rev_repeat":0.0,"rev_react":0.0})
    for (code,y,mo), slp_rev in cm_slp_rev.items():
        dom = max(slp_rev.items(), key=lambda x:x[1])[0]
        chrev = cm_ch_rev[(code,y,mo)]
        dom_ch = max(chrev.items(), key=lambda x:x[1])[0] if chrev else "OTHER CHANNEL"
        st = lifecycle_by_cm.get((code,y,mo), "repeat")
        rev = sum(slp_rev.values())
        L = asp_life[(dom,y,mo,dom_ch)]
        if st=="new": L["new"]+=1; L["rev_new"]+=rev
        elif st=="reactivated": L["react"]+=1; L["rev_react"]+=rev
        else: L["repeat"]+=1; L["rev_repeat"]+=rev
    agg_salesperson_month = []
    for (slp,y,mo,ch), v in asp.items():
        bills = len(v["docs"]); L = asp_life.get((slp,y,mo,ch), {})
        agg_salesperson_month.append({"slp_name":slp,"tahun":y,"bulan":mo,"channel":ch,
            "revenue":round(v["rev"]),"bills":bills,
            "aov":round(v["rev"]/bills) if bills else 0,"customer_aktif":len(v["custs"]),
            "customer_new":L.get("new",0),"customer_repeat":L.get("repeat",0),
            "customer_reactivated":L.get("react",0),"customer_lost":0,
            "revenue_new":round(L.get("rev_new",0)),"revenue_repeat":round(L.get("rev_repeat",0)),
            "revenue_reactivated":round(L.get("rev_react",0)),"revenue_lost":0})

    # ---------- agg lain ----------
    agg_salesperson_category_month = [{"slp_name":s,"kategori":k,"tahun":y,"bulan":mo,"channel":ch,
        "revenue":round(v["rev"]),"bills":len(v["docs"])} for (s,k,y,mo,ch),v in ascm.items()]
    agg_sku_year = [{"item_no":it,"tahun":y,"revenue":round(v["rev"]),"quantity":round(v["qty"],2),
        "unit":v["unit"],"jumlah_customer":len(v["custs"]),
        "harga_rata2":round(v["rev"]/v["qty"]) if v["qty"] else 0} for (it,y),v in askum_year.items()]
    agg_category_month = [{"kategori":k,"tahun":y,"bulan":mo,"channel":ch,"revenue":round(v["rev"]),
        "bills":len(v["docs"]),"customer_aktif":len(v["custs"])} for (k,y,mo,ch),v in acm.items()]
    agg_sku_month = [{"item_no":it,"tahun":y,"bulan":mo,"revenue":round(v["rev"]),
        "quantity":round(v["qty"],2),"unit":v["unit"],"jumlah_customer":len(v["custs"]),
        "harga_rata2":round(v["rev"]/v["qty"]) if v["qty"] else 0} for (it,y,mo),v in askum.items()]
    agg_customer_category = [{"customer_code":c,"kategori":k,"revenue":round(v["rev"]),
        "qty_bills":len(v["docs"]),"last_purchase_date":v["last"] or None} for (c,k),v in acc_cat.items()]
    agg_salesperson_customer_month = [{"slp_name":slp,"customer_code":c,"tahun":y,"bulan":mo,
        "channel":ch,"revenue":round(v["rev"]),"bills":len(v["docs"])}
        for (slp,c,y,mo,ch),v in ascust.items()]
    agg_customer_category_month = [{"customer_code":c,"kategori":k,"tahun":y,"bulan":mo,"channel":ch,
        "revenue":round(v["rev"]),"bills":len(v["docs"])} for (c,k,y,mo,ch),v in acckm.items()]
    agg_brand_customer_month = [{"brand":b,"customer_code":c,"tahun":y,"bulan":mo,
        "revenue":round(v["rev"]),"bills":len(v["docs"])} for (b,c,y,mo),v in abcm.items()]
    agg_revenue_bucket_month = [{"kelompok":kl,"tahun":y,"bulan":mo,"channel":ch,"revenue":round(rv)}
        for (kl,y,mo,ch),rv in arbm.items()]
    agg_discount_category_month = []
    for (k,y,mo), v in disc.items():
        gross = v["gross"]; damt = gross - v["net"]
        agg_discount_category_month.append({"kategori":k,"tahun":y,"bulan":mo,
            "revenue_gross":round(gross),"revenue_net":round(v["net"]),
            "disc_amount":round(damt),"disc_pct_rata2":round(damt/gross*100,2) if gross>0 else 0})

    # ---------- agg_category_pairing ----------
    pair_count = defaultdict(int)
    for doc, dg in docdata.items():
        cats = sorted(dg["cats"]); y = dg["year"]
        for i in range(len(cats)):
            for j in range(i+1, len(cats)):
                pair_count[(cats[i],cats[j],y)] += 1
    agg_category_pairing = []
    for (a,b,y), cnt in pair_count.items():
        tot = len(year_docs[y]) or 1
        na, nb = len(katyear_docs[(a,y)]), len(katyear_docs[(b,y)])
        support = cnt/tot
        conf = cnt/na if na else 0
        lift = conf/(nb/tot) if nb else 0
        agg_category_pairing.append({"kategori_a":a,"kategori_b":b,"tahun":y,
            "jumlah_nota_bersama":cnt,"support":round(support,5),
            "confidence":round(conf,4),"lift":round(lift,3)})

    # ---------- agg_cohort_retention ----------
    cohort = defaultdict(lambda: {"custs":set(),"rev":0.0})   # (cohort_ym, n)
    cohort_size = defaultdict(set)
    for code, c in cust.items():
        if not c["first"]: continue
        cohort_ym = c["first"][:7]
        cohort_size[cohort_ym].add(code)
        for ym in c["months"]:
            n = _month_diff(cohort_ym, ym)
            cohort[(cohort_ym,n)]["custs"].add(code)
            cohort[(cohort_ym,n)]["rev"] += cm_rev[(code, int(ym[:4]), int(ym[5:7]))]
    agg_cohort_retention = []
    for (cym,n), v in cohort.items():
        size = len(cohort_size[cym]) or 1
        agg_cohort_retention.append({"cohort_bulan":cym,"bulan_ke_n":n,
            "customer_aktif":len(v["custs"]),"revenue":round(v["rev"]),
            "pct_retained":round(len(v["custs"])/size*100,2)})

    # ---------- dim_salesperson (resolusi dari sp_master + fallback branch-mayoritas) ----------
    dim_salesperson = []
    for slp, rev in slp_total.items():
        m = sp_master.get(slp)
        if m:
            tipe = m.get("tipe"); kode = m.get("kode_sp"); tim = m.get("tim")
            aktif = bool(m.get("aktif_q4")); bu = m.get("branch_utama")
        else:
            bu = max(slp_branch_rev[slp].items(), key=lambda x: x[1])[0] if slp_branch_rev[slp] else "(KOSONG)"
            tipe = config.sp_tipe_fallback(slp, bu)
            kode = None; tim = None; aktif = False
        is_core = (tipe == "SP lapangan" and aktif)
        if tipe == "SP lapangan":
            display = slp
        elif tipe == "Staf toko":
            display = f"Toko {config.branch_core(bu)}"
        else:
            display = "Tidak teratribusi"
        ph = sp_port.get(slp, {"n": 0, "aktif": 0, "tidak": 0, "hilang": 0, "n_yoy": 0, "grown": 0, "retained": 0, "ret_aktif": 0})
        first = slp_first.get(slp)
        tenure = _month_diff(first[:7], cutoff[:7]) + 1 if first else 0
        nd_cy = len(slp_year_docs[slp].get(CY, set())); nd_py = len(slp_year_docs[slp].get(PY, set()))
        aov_cy = slp_year_rev[slp].get(CY, 0) / nd_cy if nd_cy else 0
        aov_py = slp_year_rev[slp].get(PY, 0) / nd_py if nd_py else 0
        if resolver and slp in slp_spv_rev:                    # mode mapping: SPV dominan dari mapping
            spv_val = max(slp_spv_rev[slp].items(), key=lambda x: x[1])[0]
            if spv_val == "(Tanpa SPV)": spv_val = None
        else:
            spv_val = tim or None
        dim_salesperson.append({"slp_name":slp,"spv":spv_val,
            "is_tim_inti_k25":is_core,"is_non_person":(tipe == "Generik"),
            "total_revenue":round(rev),"tipe":tipe,"kode_sp":kode,"tim":tim,
            "aktif_q4":aktif,"branch_utama":bu,"display_group":display,
            "first_txn":first,"tenure_bulan":tenure,"n_customer":ph["n"],
            "n_aktif":ph["aktif"],"n_tidak_aktif":ph["tidak"],"n_hilang":ph["hilang"],
            "churn_rate":round(ph["hilang"]/ph["n"], 4) if ph["n"] else None,
            "net_avg_cust":round(rev/ph["n"]) if ph["n"] else 0,
            "pct_cust_tumbuh":round(ph["grown"]/ph["n_yoy"], 4) if ph["n_yoy"] else None,
            "retention_rate":round(ph["retained"]/ph["n_yoy"], 4) if ph["n_yoy"] else None,
            "retensi_aktif":round(ph["ret_aktif"]/ph["n"], 4) if ph["n"] else None,
            "aov_tahun_ini":round(aov_cy),"aov_tahun_lalu":round(aov_py),
            "aov_trend":round((aov_cy-aov_py)/aov_py, 4) if aov_py else None})

    # dim_item (dulu VIEW dari transactions; kini tabel agar Supabase lepas dari data mentah)
    _item = {}
    for r in rows:
        it = r.get("item_no")
        if not it:
            continue
        kat = r.get("kategori")
        d = r.get("posting_date")
        e = _item.get(it)
        if e is None:
            e = _item[it] = {"item_no": it, "item_desc": r.get("item_description"),
                             "kategori": kat, "is_produk_inti": config.is_produk_inti(kat),
                             "brand": config.brand_of(kat),
                             "first_sold": d, "last_sold": d}
        else:
            if r.get("item_description"): e["item_desc"] = r.get("item_description")
            if kat:
                e["kategori"] = kat
                e["brand"] = config.brand_of(kat)
            if config.is_produk_inti(kat): e["is_produk_inti"] = True
            if d and (e["first_sold"] is None or d < e["first_sold"]): e["first_sold"] = d
            if d and (e["last_sold"] is None or d > e["last_sold"]): e["last_sold"] = d

    # ---------- item favorit per customer (revenue tertinggi) ----------
    cust_topitem = {}
    for (code, item), rv in cust_item_rev.items():
        cur = cust_topitem.get(code)
        if cur is None or rv > cur[1]:
            cust_topitem[code] = (item, rv)
    # ---------- sub item favorit per customer (revenue tertinggi; data 2026) ----------
    cust_topsub = {}
    for (code, sub), rv in cust_subitem_rev.items():
        cur = cust_topsub.get(code)
        if cur is None or rv > cur[1]:
            cust_topsub[code] = (sub, rv)
    for code, d in dim_customer.items():
        it = cust_topitem.get(code, ("", 0))[0]
        d["item_favorit"] = it
        d["item_favorit_desc"] = (_item.get(it, {}) or {}).get("item_desc", "") if it else ""
        d["sub_item_favorit"] = cust_topsub.get(code, ("", 0))[0]

    tables = {
        "dim_customer": list(dim_customer.values()),
        "dim_salesperson": dim_salesperson,
        "dim_item": list(_item.values()),
        "agg_salesperson_month": agg_salesperson_month,
        "agg_salesperson_category_month": agg_salesperson_category_month,
        "agg_category_month": agg_category_month,
        "agg_sku_month": agg_sku_month,
        "agg_sku_year": agg_sku_year,
        "agg_customer_month": agg_customer_month,
        "agg_customer_category": agg_customer_category,
        "agg_salesperson_customer_month": agg_salesperson_customer_month,
        "agg_customer_category_month": agg_customer_category_month,
        "agg_brand_customer_month": agg_brand_customer_month,
        "agg_revenue_bucket_month": agg_revenue_bucket_month,
        "agg_category_pairing": agg_category_pairing,
        "agg_cohort_retention": agg_cohort_retention,
        "agg_discount_category_month": agg_discount_category_month,
    }
    report = {"total_rev": total_rev, "n_customers": len(dim_customer),
              "seg_moved": moved, "slp_total": slp_total}
    return tables, report


# ============================ VALIDATE ============================
def validate(rows, tables, report):
    total = report["total_rev"]
    msgs, ok = [], True
    def check(name, s):
        nonlocal ok
        diff = abs(s - total) / total if total else 0
        status = "LOLOS" if diff <= TOL else "GAGAL"
        if diff > TOL: ok = False
        msgs.append(f"  [{status}] {name}: {s:,.0f} (selisih {diff*100:.4f}%)")
    msgs.append(f"Total revenue (fact): {total:,.0f}")
    check("Σ agg_salesperson_month", sum(r["revenue"] for r in tables["agg_salesperson_month"]))
    check("Σ agg_category_month",     sum(r["revenue"] for r in tables["agg_category_month"]))
    check("Σ agg_customer_month",     sum(r["revenue"] for r in tables["agg_customer_month"]))
    n_distinct = len(set((r.get("customer_code") or "UNKNOWN") for r in rows
                         if len(r.get("posting_date") or "") >= 7))
    msgs.append(f"  dim_customer: {report['n_customers']} customer (distinct code di fact: {n_distinct})")
    msgs.append(f"  Segmen RFM berpindah akibat koreksi definisi: {report['seg_moved']} customer")
    # SlpName tak dikenal (bukan tim inti & bukan non-person)
    unknown = [(s,rev) for s,rev in report["slp_total"].items()
               if not match_salesperson(s) and not config.is_non_person_slp(s)]
    unknown.sort(key=lambda x:-x[1])
    msgs.append(f"  SlpName di luar tim inti & bukan non-person: {len(unknown)} (top 10 by revenue)")
    for s,rev in unknown[:10]:
        msgs.append(f"      - {s!r}: {rev:,.0f}")
    return ok, msgs


# ============================ WRITE ============================
PK = {
    "dim_customer":"customer_code", "dim_salesperson":"slp_name", "dim_item":"item_no",
    "agg_salesperson_month":"slp_name,tahun,bulan,channel",
    "agg_salesperson_category_month":"slp_name,kategori,tahun,bulan,channel",
    "agg_category_month":"kategori,tahun,bulan,channel", "agg_sku_month":"item_no,tahun,bulan",
    "agg_sku_year":"item_no,tahun",
    "agg_customer_month":"customer_code,tahun,bulan,channel",
    "agg_customer_category":"customer_code,kategori",
    "agg_salesperson_customer_month":"slp_name,customer_code,tahun,bulan,channel",
    "agg_customer_category_month":"customer_code,kategori,tahun,bulan,channel",
    "agg_brand_customer_month":"brand,customer_code,tahun,bulan",
    "agg_revenue_bucket_month":"kelompok,tahun,bulan,channel",
    "agg_category_pairing":"kategori_a,kategori_b,tahun",
    "agg_cohort_retention":"cohort_bulan,bulan_ke_n",
    "agg_discount_category_month":"kategori,tahun,bulan",
}
CHUNK = 1000

# Tabel ber-key slp_name: saat atribusi mapping, key-nya berubah (nama transaksi -> nama
# pemegang), jadi baris lama TIDAK tertimpa upsert. Wajib dihapus total sebelum tulis ulang,
# kalau tidak data lama + data mapping bercampur (nama ganda + grup "Tim" bocor).
WIPE_FULL = {
    "dim_salesperson", "agg_salesperson_month",
    "agg_salesperson_category_month", "agg_salesperson_customer_month",
}

def write_tables(db, tables, fresh=False):
    for name, recs in tables.items():
        print(f"  {name}: {len(recs)} baris...", end=" ")
        if name in WIPE_FULL:
            # hapus SEMUA baris dulu (key bisa berubah akibat mapping). Filter 'match-all'.
            try:
                if "tahun" in PK[name].split(","):
                    _retry(lambda n=name: db.table(n).delete().gte("tahun", 0).execute())
                else:
                    _retry(lambda n=name: db.table(n).delete().neq("slp_name", "___never_exists___").execute())
                print("(wipe penuh)", end=" ")
            except Exception as e:
                print(f"(GAGAL wipe: {str(e)[:40]})", end=" ")
        elif fresh and "tahun" in PK[name].split(","):
            # buang baris tahun lama (< MIN_YEAR) via filter valid; best-effort (jangan gagalkan build).
            try:
                _retry(lambda n=name: db.table(n).delete().lt("tahun", config.MIN_YEAR).execute())
                print("(tahun lama dibuang)", end=" ")
            except Exception as e:
                print(f"(lewati wipe: {str(e)[:40]})", end=" ")
        for i in range(0, len(recs), CHUNK):
            chunk = recs[i:i+CHUNK]
            _retry(lambda ch=chunk, n=name: db.table(n).upsert(ch, on_conflict=PK[n]).execute())
        print("ok")


# ============================ MAIN ============================
def main():
    from utils.db import get_client
    db = get_client()
    use_cache = "--cache" in sys.argv
    fresh = "--fresh" in sys.argv
    rows = fetch_rows(db, use_cache=use_cache)
    if not rows:
        print("Tidak ada data."); sys.exit(1)
    sp_master = {r["slp_name"]: r for r in (_retry(lambda: db.table("sp_master").select(
        "slp_name,tipe,kode_sp,tim,aktif_q4,branch_utama").limit(100000).execute().data) or [])}
    if sp_master:
        print(f"sp_master: {len(sp_master)} nama (resolusi SP dari master).")

    # Resolver atribusi MURNI MAPPING: customer->Kode C->salesperson/SPV per tanggal.
    # Unmapped (2025, non-K25, kode kosong) -> 'Tanpa Pemegang'. Bandingan tanggal string ISO.
    def _load(tbl, cols):
        out, step, i = [], 1000, 0
        while True:
            d = _retry(lambda: db.table(tbl).select(cols).range(i, i + step - 1).execute().data) or []
            out.extend(d)
            if len(d) < step:
                break
            i += step
        return out
    mcust, mslp, mspv = {}, {}, {}
    for r in _load("map_customer_c", "customer_code,kode_c,valid_from,valid_to"):
        mcust.setdefault(r["customer_code"], []).append((r["valid_from"], r.get("valid_to"), r["kode_c"]))
    for r in _load("map_c_salesperson", "kode_c,slp_name,valid_from,valid_to"):
        mslp.setdefault(r["kode_c"], []).append((r["valid_from"], r.get("valid_to"), r["slp_name"]))
    for r in _load("map_c_spv", "kode_c,spv,valid_from,valid_to"):
        mspv.setdefault(r["kode_c"], []).append((r["valid_from"], r.get("valid_to"), r["spv"]))

    def _pick(lst, pd):
        for vf, vt, val in lst:
            if pd >= vf and (vt is None or pd <= vt):
                return val
        return None
    resolver = None
    if mcust and mslp:
        def resolver(code, pd):
            kc = _pick(mcust.get(code, []), pd)
            if not kc:
                return ("Tanpa Pemegang", None)
            return (_pick(mslp.get(kc, []), pd) or "Tanpa Pemegang", _pick(mspv.get(kc, []), pd))
        print(f"mapping: {len(mcust)} customer->C, {len(mslp)} C->salesperson, {len(mspv)} C->SPV "
              f"(ATRIBUSI MURNI MAPPING; unmapped -> 'Tanpa Pemegang').")
    else:
        print("  (mapping kosong -> pakai SlpName transaksi seperti biasa)")

    # Opsi C: label pemegang customer = pemegang Kode C SAAT INI (pada tanggal nota terakhir,
    # fallback window terbaru) + riwayat pemegang Kode C tsb (nama + rentang tanggal).
    holder_fn = None
    if mcust and mslp:
        def holder_fn(code, last_date):
            windows = mcust.get(code, [])
            if not windows:
                return (None, None, [])
            kc = (_pick(windows, last_date) if last_date else None) \
                 or sorted(windows, key=lambda x: x[0])[-1][2]       # kode_c saat ini
            sp_windows = sorted(mslp.get(kc, []), key=lambda x: x[0])
            cur = (_pick(sp_windows, last_date) if last_date else None)
            if not cur and sp_windows:
                cur = sp_windows[-1][2]                              # pemegang terbaru
            hist = [{"slp_name": nm, "dari": vf, "sampai": vt} for (vf, vt, nm) in sp_windows]
            return (cur, kc, hist)

    print("Membangun agregasi...")
    tables, report = build_all(rows, sp_master, resolver, holder_fn)
    print("\n--- VALIDASI REKONSILIASI ---")
    ok, msgs = validate(rows, tables, report)
    print("\n".join(msgs))
    if not ok:
        print("\n❌ Rekonsiliasi GAGAL (selisih > 0.01%). Penulisan dibatalkan.")
        sys.exit(1)
    print("\n✓ Rekonsiliasi lolos. Menulis ke tabel...")
    write_tables(db, tables, fresh=fresh)
    print("\nDone! Lapisan analitik terisi.")


if __name__ == "__main__":
    main()
