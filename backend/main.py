from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
import os

# baca backend/.env secara eksplisit (tidak tergantung folder tempat uvicorn dijalankan)
_ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
load_dotenv(_ENV)
_sec = (os.getenv("AUTH_SECRET") or "").strip()
print(f"[config] .env: {_ENV} ({'ada' if os.path.exists(_ENV) else 'TIDAK ADA'}) | "
      f"AUTH_SECRET: {'OK' if len(_sec) >= 32 else 'BELUM ADA / terlalu pendek'} | "
      f"database: {'PostgreSQL (DATABASE_URL)' if (os.getenv('DATABASE_URL') or '').strip() else 'Supabase'}", flush=True)

from routers import upload, overview, customers, products, sales, discounts, analytics, settings, export, mapping, data

app = FastAPI(title="Sales Analytics API")

import auth

# 1) Penjaga API: semua /api/* wajib token & dicek hak aksesnya (lihat auth.py)
app.middleware("http")(auth.guard)

# 2) CORS (paling luar, supaya respons 401/403 tetap terbaca browser).
#    ALLOWED_ORIGINS = daftar domain front end, pisahkan koma. Kosong -> semua origin (mode lama).
_origins = [o.strip().rstrip("/") for o in (os.getenv("ALLOWED_ORIGINS") or "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/auth")
app.include_router(upload.router, prefix="/api")
app.include_router(overview.router, prefix="/api/overview")
app.include_router(customers.router, prefix="/api/customers")
app.include_router(products.router, prefix="/api/products")
app.include_router(sales.router, prefix="/api/sales")
app.include_router(discounts.router, prefix="/api/discounts")
app.include_router(analytics.router, prefix="/api/analytics")
app.include_router(settings.router, prefix="/api/settings")
app.include_router(export.router, prefix="/api/export")
app.include_router(mapping.router, prefix="/api/mapping")
app.include_router(data.router, prefix="/api/data")

@app.get("/")
def root():
    return {"status": "ok"}
