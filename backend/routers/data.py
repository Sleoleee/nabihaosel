"""
API upload data penjualan (Tahap 1). Hanya untuk peran Editor, BoE, dan Sales Manager (dicek di auth.guard).

  POST /api/data/sales/upload          upload file .csv/.xlsx -> job baru, diproses di belakang layar
  GET  /api/data/jobs                  riwayat upload (terbaru dulu)
  GET  /api/data/jobs/{id}             status & laporan satu upload
  POST /api/data/jobs/{id}/confirm     lanjutkan upload yang DITAHAN (pengaman 10%)
  POST /api/data/jobs/{id}/cancel      batalkan upload yang ditahan / gagal (data lama tetap)
  GET  /api/data/status                tanggal data terakhir + upload terakhir (utk keterangan di dashboard)
"""
import os
import subprocess
import sys
import uuid

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from utils.db import get_client

router = APIRouter()
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOAD_DIR = os.path.join(HERE, "uploads")
ACTIVE = ("queued", "parsing", "applying", "rebuilding")
MAX_MB = int(os.getenv("UPLOAD_MAX_MB") or 200)
JOB_COLS = ("id,kind,filename,uploaded_by,status,stage,range_from,range_to,n_rows,n_skipped,report,"
            "confirmed_by,created_at,updated_at,finished_at")


def _need_db():
    if not (os.getenv("DATABASE_URL") or "").strip():
        raise HTTPException(503, "Upload data butuh database PostgreSQL (DATABASE_URL) di server.")


def _spawn(action, job_id):
    """Jalankan data_pipeline.py sebagai proses terpisah agar tidak ikut berhenti saat request selesai."""
    log = open(os.path.join(UPLOAD_DIR, f"job_{job_id}.log"), "a", encoding="utf-8")
    kw = {"cwd": HERE, "stdout": log, "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL,
          "env": {**os.environ, "PYTHONIOENCODING": "utf-8"}}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200      # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen([sys.executable, os.path.join(HERE, "data_pipeline.py"), action, str(job_id)], **kw)


def _job(job_id):
    rows = get_client().table("data_jobs").select(JOB_COLS).eq("id", job_id).execute().data
    if not rows:
        raise HTTPException(404, "Upload tidak ditemukan.")
    return rows[0]


@router.post("/sales/upload")
async def upload_sales(request: Request, file: UploadFile = File(...)):
    _need_db()
    name = file.filename or "upload"
    ext = os.path.splitext(name)[1].lower()
    if ext not in (".csv", ".xlsx"):
        raise HTTPException(400, "Format file harus .csv atau .xlsx")
    db = get_client()
    busy = db.table("data_jobs").select("id,status").in_("status", list(ACTIVE)).execute().data
    if busy:
        raise HTTPException(409, f"Masih ada upload yang sedang diproses (#{busy[0]['id']}). Tunggu sampai selesai.")

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    stored = f"{uuid.uuid4().hex}{ext}"
    path = os.path.join(UPLOAD_DIR, stored)
    size = 0
    with open(path, "wb") as f:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_MB * 1024 * 1024:
                f.close(); os.remove(path)
                raise HTTPException(413, f"File terlalu besar (maks {MAX_MB} MB).")
            f.write(chunk)

    # upload baru menggantikan upload lama yang masih DITAHAN (agar file lama tak menimpa data yang lebih baru)
    for old in db.table("data_jobs").select("id").eq("status", "held").execute().data or []:
        db.table("transactions_staging").delete().eq("job_id", old["id"]).execute()
        db.table("data_jobs").update({"status": "cancelled", "stage": "Dibatalkan otomatis: ada upload yang lebih baru"}) \
          .eq("id", old["id"]).execute()

    user = request.state.user
    db.table("data_jobs").insert({"kind": "sales", "filename": name, "uploaded_by": user["username"],
                                  "status": "queued", "stage": "Menunggu diproses...",
                                  "report": {"stored_as": stored, "size_bytes": size}}).execute()
    job = db.table("data_jobs").select(JOB_COLS).order("id", desc=True).limit(1).execute().data[0]
    _spawn("run", job["id"])
    return job


@router.get("/jobs")
def list_jobs(limit: int = 20):
    _need_db()
    return get_client().table("data_jobs").select(JOB_COLS).order("id", desc=True).limit(min(limit, 100)).execute().data


@router.get("/jobs/{job_id}")
def get_job(job_id: int):
    _need_db()
    j = _job(job_id)
    j["log"] = (get_client().table("data_jobs").select("log").eq("id", job_id).execute().data[0] or {}).get("log")
    return j


@router.post("/jobs/{job_id}/confirm")
def confirm_job(request: Request, job_id: int):
    _need_db()
    j = _job(job_id)
    if j["status"] != "held":
        raise HTTPException(409, "Upload ini tidak sedang ditahan.")
    db = get_client()
    busy = db.table("data_jobs").select("id").in_("status", list(ACTIVE)).execute().data
    if busy:
        raise HTTPException(409, "Masih ada upload lain yang sedang diproses.")
    db.table("data_jobs").update({"status": "applying", "stage": "Dikonfirmasi, melanjutkan...",
                                  "confirmed_by": request.state.user["username"]}).eq("id", job_id).execute()
    _spawn("apply", job_id)
    return _job(job_id)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: int):
    _need_db()
    j = _job(job_id)
    if j["status"] in ACTIVE:
        raise HTTPException(409, "Upload sedang diproses dan tidak bisa dibatalkan di tengah jalan.")
    if j["status"] in ("done", "cancelled"):
        return j
    db = get_client()
    db.table("transactions_staging").delete().eq("job_id", job_id).execute()
    db.table("data_jobs").update({"status": "cancelled", "stage": "Dibatalkan. Data lama tetap dipakai."}).eq("id", job_id).execute()
    try:
        os.remove(os.path.join(UPLOAD_DIR, (j.get("report") or {}).get("stored_as", "")))
    except Exception:
        pass
    return _job(job_id)


@router.get("/status")
def data_status():
    _need_db()
    db = get_client()
    last = db.table("data_jobs").select("id,filename,uploaded_by,status,range_from,range_to,finished_at") \
             .eq("status", "done").order("id", desc=True).limit(1).execute().data
    mx = db.table("transactions").select("posting_date").order("posting_date", desc=True).limit(1).execute().data
    return {"data_sampai": mx[0]["posting_date"] if mx else None, "upload_terakhir": last[0] if last else None}
