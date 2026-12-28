import openpyxl
import re
from datetime import datetime
from typing import Dict, List, Tuple


COLUMN_MAP = {
    "Document Status": "document_status",
    "Canceled": "canceled",
    "Document Number": "document_number",
    "Posting Date": "posting_date",
    "Due Date": "due_date",
    "Customer/Vendor_Code": "customer_code",
    "Customer/Vendor_Name": "customer_name",
    "Item_No.": "item_no",
    "Item/Service_Description": "item_description",
    "Kategori": "kategori",
    "Warehouse Code": "warehouse_code",
    "Quantity": "quantity",
    "Unit": "unit",
    "harga_awal": "harga_awal",
    "Disc % Per Row": "disc_per_row",
    "harga_jual": "harga_jual",
    "Row Total": "row_total",
    "Disc % For Document": "disc_for_document",
    "New_Row_Total": "new_row_total",
    "SlpName": "slp_name",
    "Branch": "branch",
    "Status_payment": "status_payment",
    # Varian nama kolom pada file AR (2026)
    "Due_Date": "due_date",
    "Disc% For Document": "disc_for_document",
    # Sub item (hanya tersedia di file AR 2026)
    "U_Sub_Item": "sub_item",
}

NUMERIC_COLS = {"harga_awal", "disc_per_row", "harga_jual", "row_total",
                "disc_for_document", "new_row_total"}
# quantity kolom DB bertipe INTEGER -> harus dikirim sebagai int, bukan 1.0
INT_COLS = {"document_number", "quantity"}
DATE_COLS = {"posting_date", "due_date"}
OUTPUT_COLS = [
    "document_number", "posting_date", "due_date", "customer_code",
    "customer_name", "item_no", "item_description", "kategori",
    "warehouse_code", "quantity", "unit", "harga_awal", "disc_per_row",
    "harga_jual", "row_total", "disc_for_document", "new_row_total",
    "slp_name", "branch", "status_payment", "sub_item", "year",
]


def _to_float(val):
    if val is None:
        return 0.0
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


def _to_int(val):
    if val is None:
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def _to_date(val):
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date().isoformat()
    if hasattr(val, 'isoformat'):
        return val.isoformat()
    try:
        return datetime.fromisoformat(str(val)).date().isoformat()
    except Exception:
        return None


def _fixed_year_from_name(sheet_name):
    """Tahun dari nama sheet 'sales detail YYYY', atau None (tahun diambil per baris)."""
    m = re.match(r"sales detail (\d{4})", sheet_name, re.IGNORECASE)
    return int(m.group(1)) if m else None


def parse_excel(file_bytes: bytes, only_sheet: str = None, exclude_sheet: str = None) -> Dict[int, Tuple[List[dict], int]]:
    """
    Returns dict: {year: (records, skipped_count)}
    Streams rows without building a full DataFrame to minimize memory usage.
    Sebuah sheet dianggap sheet transaksi bila header-nya memuat kolom inti
    (Posting Date + New_Row_Total) — jadi robust untuk nama sheet apa pun
    (sales detail YYYY, AR, labeled_data, Sheet1, ...). Tahun diambil dari nama
    sheet bila cocok "sales detail YYYY", selain itu dari Posting Date per baris.
    Sheet ringkasan (mis. subkategori_summary) & master (BP) otomatis dilewati.
    """
    wb = openpyxl.load_workbook(filename=file_bytes, read_only=True, data_only=True)
    acc = {}  # year -> [records_list, skipped_count]

    for sheet_name in wb.sheetnames:
        # Bila diminta, hanya proses sheet yang namanya memuat `only_sheet`.
        if only_sheet and only_sheet.strip().lower() not in str(sheet_name).lower():
            continue
        # Bila diminta, lewati sheet yang namanya memuat `exclude_sheet`.
        if exclude_sheet and exclude_sheet.strip().lower() in str(sheet_name).lower():
            continue
        ws = wb[sheet_name]
        rows_iter = ws.iter_rows(values_only=True)

        try:
            header_row = next(rows_iter)
        except StopIteration:
            continue

        # Build index map: excel column name -> db column name -> position
        col_index = {}
        for i, h in enumerate(header_row):
            if h is None:
                continue
            h_str = str(h).strip()
            db_name = COLUMN_MAP.get(h_str)
            if db_name is not None and db_name not in col_index:
                col_index[db_name] = i

        # Hanya proses sheet transaksi (punya kolom inti); lainnya dilewati
        if "posting_date" not in col_index or "new_row_total" not in col_index:
            continue
        fixed_year = _fixed_year_from_name(sheet_name)

        def get_cell(row, col):
            idx = col_index.get(col)
            if idx is None or idx >= len(row):
                return None
            return row[idx]

        for row in rows_iter:
            posting = _to_date(get_cell(row, "posting_date"))
            # Tentukan tahun: dari nama sheet, atau dari Posting Date (sheet AR)
            year = fixed_year if fixed_year is not None else (
                int(posting[:4]) if posting and len(posting) >= 4 else None)
            if year is None:
                continue  # tak bisa ditentukan tahunnya, lewati diam-diam
            bucket = acc.setdefault(year, [[], 0])

            # Filter: skip canceled rows
            canceled_val = get_cell(row, "canceled")
            if canceled_val is not None and str(canceled_val).strip().upper() != "N":
                bucket[1] += 1
                continue

            # Filter: skip zero/negative new_row_total
            nrt = _to_float(get_cell(row, "new_row_total"))
            if nrt <= 0:
                bucket[1] += 1
                continue

            rec = {"year": year}
            for col in OUTPUT_COLS:
                if col == "year":
                    continue
                if col == "posting_date":
                    rec[col] = posting
                    continue
                val = get_cell(row, col)
                if col in INT_COLS:
                    rec[col] = _to_int(val)
                elif col in NUMERIC_COLS:
                    rec[col] = _to_float(val)
                elif col in DATE_COLS:
                    rec[col] = _to_date(val)
                else:
                    rec[col] = str(val).strip() if val is not None else None

            bucket[0].append(rec)

    wb.close()
    return {y: (v[0], v[1]) for y, v in acc.items()}


# ======================= Pembaca streaming (Excel & CSV) untuk upload =======================
_DATE_FORMATS = ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y", "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S",
                 "%d-%m-%Y", "%d.%m.%Y", "%Y%m%d", "%Y/%m/%d", "%d/%m/%y")


def _date_any(val):
    """Tanggal dari Excel (datetime) atau teks CSV: ISO, dd/mm/yyyy (format Indonesia), dd.mm.yyyy, yyyymmdd."""
    if val is None or val == "":
        return None
    if not isinstance(val, str):
        return _to_date(val)
    t = val.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            pass
    return _to_date(t)


def _num_any(val):
    """Angka dari Excel atau teks CSV: '1500.5', '1,234,567.89', '1.234.567,89', 'Rp 12.000'."""
    if val is None or val == "":
        return 0.0
    if not isinstance(val, str):
        return _to_float(val)
    t = val.strip().replace("Rp", "").replace(" ", "").replace("\u00a0", "")
    if not t:
        return 0.0
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")      # 1.234.567,89
        else:
            t = t.replace(",", "")                        # 1,234,567.89
    elif "," in t:
        t = t.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+", t) else t.replace(",", ".")
    elif t.count(".") > 1:
        t = t.replace(".", "")                            # 1.234.567
    try:
        v = float(t)
    except ValueError:
        return 0.0
    return -v if neg else v


def _num_with(val, dec):
    """Teks angka dengan pemisah desimal yang SUDAH diketahui untuk seluruh file ('.' atau ',')."""
    if val is None or val == "":
        return 0.0
    if not isinstance(val, str):
        return _to_float(val)
    t = val.strip().replace("Rp", "").replace(" ", "").replace("\u00a0", "")
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    t = t.replace(".", "").replace(",", ".") if dec == "," else t.replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return 0.0
    return -v if neg else v


def detect_decimal(samples):
    """Tebak pemisah desimal file CSV dari contoh nilai uang/harga. '.' (1234.50) atau ',' (1.234,50)."""
    comma = dot = 0
    for v in samples:
        t = str(v or "").strip().replace("Rp", "").replace(" ", "")
        if not t:
            continue
        if re.search(r"\d,\d{1,2}$", t) or re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", t):
            comma += 1
        elif re.search(r"\d\.\d{1,2}$", t) or re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", t):
            dot += 1
    return "," if comma > dot else "."


def _make_record(get_cell, fixed_year, dec=None):
    """Satu baris mentah -> record siap simpan, atau None bila dilewati (canceled / nilai <= 0 / tanpa tanggal)."""
    posting = _date_any(get_cell("posting_date"))
    year = fixed_year if fixed_year is not None else (int(posting[:4]) if posting and len(posting) >= 4 else None)
    if year is None:
        return None
    canceled_val = get_cell("canceled")
    if canceled_val is not None and str(canceled_val).strip() not in ("", "N", "n"):
        return None
    num = (lambda v: _num_with(v, dec)) if dec else _num_any
    if num(get_cell("new_row_total")) <= 0:
        return None
    rec = {"year": year}
    for col in OUTPUT_COLS:
        if col == "year":
            continue
        if col == "posting_date":
            rec[col] = posting
            continue
        val = get_cell(col)
        if col in INT_COLS:
            v = num(val) if isinstance(val, str) else val
            rec[col] = _to_int(v) if v not in (None, "") else None
        elif col in NUMERIC_COLS:
            rec[col] = num(val)
        elif col in DATE_COLS:
            rec[col] = _date_any(val)
        else:
            if isinstance(val, float) and val.is_integer():
                val = int(val)                     # kode angka dari Excel: 12345.0 -> "12345"
            rec[col] = str(val).strip() if val not in (None, "") else None
    return rec


def _header_index(header_row):
    idx = {}
    for i, h in enumerate(header_row):
        if h is None:
            continue
        name = COLUMN_MAP.get(str(h).strip().lstrip("\ufeff"))
        if name is not None and name not in idx:
            idx[name] = i
    return idx


class FileRecords:
    """Iterasi record dari file .xlsx atau .csv tanpa memuat semuanya ke memori.
    Setelah iterasi: .read (baris dibaca), .skipped (dilewati), .sheets (sheet/berkas transaksi yang terbaca)."""

    def __init__(self, path):
        self.path = path
        self.read = 0
        self.skipped = 0
        self.sheets = []
        self.decimal = None

    def __iter__(self):
        if self.path.lower().endswith(".csv"):
            yield from self._iter_csv()
        else:
            yield from self._iter_xlsx()

    def _consume(self, rows_iter, idx, fixed_year, dec=None):
        for row in rows_iter:
            if row is None or not any(v not in (None, "") for v in row):
                continue
            self.read += 1
            get = lambda c, _r=row: (_r[idx[c]] if c in idx and idx[c] < len(_r) else None)
            rec = _make_record(get, fixed_year, dec)
            if rec is None:
                self.skipped += 1
                continue
            yield rec

    def _iter_xlsx(self):
        wb = openpyxl.load_workbook(filename=self.path, read_only=True, data_only=True)
        try:
            for sheet_name in wb.sheetnames:
                it = wb[sheet_name].iter_rows(values_only=True)
                try:
                    header = next(it)
                except StopIteration:
                    continue
                idx = _header_index(header)
                if "posting_date" not in idx or "new_row_total" not in idx:
                    continue                       # bukan sheet transaksi
                self.sheets.append(sheet_name)
                yield from self._consume(it, idx, _fixed_year_from_name(sheet_name))
        finally:
            wb.close()

    def _iter_csv(self):
        import csv
        raw = open(self.path, "rb").read(65536)
        enc = "utf-8-sig"
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            enc = "cp1252"                         # CSV dari Excel Windows
        sample = raw.decode(enc, errors="ignore")
        try:
            delim = csv.Sniffer().sniff(sample.split("\n", 1)[0], delimiters=",;\t|").delimiter
        except csv.Error:
            delim = ","
        with open(self.path, newline="", encoding=enc) as f:
            r = csv.reader(f, delimiter=delim)
            try:
                header = next(r)
            except StopIteration:
                return
            idx = _header_index(header)
            if "posting_date" not in idx or "new_row_total" not in idx:
                raise ValueError("Kolom wajib 'Posting Date' dan 'New_Row_Total' tidak ditemukan di baris judul CSV.")
            # deteksi format angka dari 2.000 baris pertama, lalu pakai konsisten untuk seluruh file
            head = []
            for row in r:
                head.append(row)
                if len(head) >= 2000:
                    break
            cols = [idx[c] for c in ("new_row_total", "harga_jual", "row_total", "harga_awal") if c in idx]
            self.decimal = detect_decimal(row[i] for row in head for i in cols if i < len(row))
            self.sheets.append("csv")
            import itertools
            yield from self._consume(itertools.chain(head, r), idx, None, self.decimal)
