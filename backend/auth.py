"""
Autentikasi & otorisasi API (server-side).

- Login: POST /api/auth/login {username, password} -> {token, user}. Password disimpan ter-hash (PBKDF2-SHA256)
  di tabel app_users. Token = JWT HS256 (rahasia AUTH_SECRET di .env), berlaku AUTH_TOKEN_HOURS (default 12 jam).
- Middleware `guard` menjaga SEMUA endpoint /api/*:
    * tanpa token sah -> 401
    * hak per peran dicek di server (bukan di browser):
        - Editor            : semua endpoint (termasuk Setting, Mapping, Upload, Report Center)
        - BoE / Manager     : /api/analytics/* (+ anggota group)
        - SPV / Sales (SP)  : sama, kecuali Overview
    * kunci channel (K25) dipaksa di query; cakupan SPV/SP dipaksa lewat parameter `holders`
      dan hasil endpoint Sales Performance disaring ke orang yang berhak.
- Tanpa AUTH_SECRET server menolak semua request (fail-closed).
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from urllib.parse import parse_qsl, urlencode

import jwt  # PyJWT
from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from utils.db import get_client

ROLES = {
    "editor":  {"label": "Editor",        "pages": "all",         "channelLock": None,  "scope": "all",  "canEdit": True, "canUpload": True},
    "boe":     {"label": "BoE",           "pages": "all",         "channelLock": None,  "scope": "all",  "canEdit": False, "canUpload": True},
    "manager": {"label": "Sales Manager", "pages": "all",         "channelLock": "K25", "scope": "all",  "canEdit": False, "canUpload": True},
    "spv":     {"label": "SPV",           "pages": "no-overview", "channelLock": "K25", "scope": "spv",  "canEdit": False, "canUpload": False},
    "sp":      {"label": "Team Sales",    "pages": "no-overview", "channelLock": "K25", "scope": "self", "canEdit": False, "canUpload": False},
}
TOKEN_HOURS = float(os.getenv("AUTH_TOKEN_HOURS") or 12)
NONE_HOLDER = "__tidak_ada__"

# ----------------------------------------------------------------- password ----
_ITER = 200_000


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, _ITER)
    return f"pbkdf2_sha256${_ITER}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, it, salt, dk = (stored or "").split("$")
        if algo != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), base64.b64decode(salt), int(it))
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except Exception:
        return False


# -------------------------------------------------------------------- users ----
_cache = {"t": 0.0, "users": {}}
_lock = threading.Lock()


def _secret():
    s = (os.getenv("AUTH_SECRET") or "").strip()
    if len(s) < 32:
        raise HTTPException(503, "Server belum dikonfigurasi: AUTH_SECRET (min. 32 karakter) belum diisi di .env")
    return s


def load_users(force=False):
    """{username_lower: row} dari tabel app_users (cache 60 detik -> akun yang dinonaktifkan cepat berlaku)."""
    with _lock:
        if force or time.time() - _cache["t"] > 60:
            rows = get_client().table("app_users").select(
                "username,password_hash,role,name,spv,self_name,aktif").execute().data or []
            _cache["users"] = {r["username"].strip().lower(): r for r in rows}
            _cache["t"] = time.time()
        return _cache["users"]


def scope_names(u, users=None):
    """Nama SP yang boleh dilihat: None = semua; SPV = anggota timnya; SP = dirinya."""
    scope = ROLES.get(u["role"], ROLES["sp"])["scope"]
    if scope == "all":
        return None
    if scope == "self":
        return [u["self_name"]] if u.get("self_name") else []
    users = users or load_users()
    return sorted({x["self_name"] for x in users.values()
                   if x.get("role") == "sp" and x.get("spv") == u.get("spv") and x.get("self_name") and x.get("aktif") is not False})


def public_user(u):
    r = ROLES.get(u["role"], ROLES["sp"])
    return {"username": u["username"], "name": u.get("name") or u["username"], "role": u["role"], "roleLabel": r["label"],
            "spv": u.get("spv"), "self": u.get("self_name"), "pages": r["pages"], "channelLock": r["channelLock"],
            "scope": r["scope"], "canEdit": r["canEdit"], "canUpload": r.get("canUpload", False),
            "scopeNames": scope_names(u)}


# ------------------------------------------------------- login throttling ----
_fails = {}   # key -> [count, until_ts]


def _throttled(key):
    c = _fails.get(key)
    return bool(c and c[1] > time.time())


def _fail(key):
    c = _fails.setdefault(key, [0, 0.0])
    c[0] += 1
    if c[0] >= 5:                      # 5x salah -> kunci 5 menit
        c[1] = time.time() + 300; c[0] = 0


# ------------------------------------------------------------------ routes ----
router = APIRouter()


@router.post("/login")
def login(request: Request, payload: dict = Body(...)):
    uname = (payload.get("username") or "").strip().lower()
    pw = payload.get("password") or ""
    key = f"{uname}|{request.client.host if request.client else ''}"
    if _throttled(key):
        raise HTTPException(429, "Terlalu banyak percobaan gagal. Coba lagi 5 menit lagi.")
    u = load_users(force=True).get(uname)
    if not u or u.get("aktif") is False or not verify_password(pw, u.get("password_hash")):
        _fail(key)
        raise HTTPException(401, "Username atau password salah.")
    _fails.pop(key, None)
    now = int(time.time())
    token = jwt.encode({"sub": u["username"], "role": u["role"], "iat": now, "exp": now + int(TOKEN_HOURS * 3600)},
                       _secret(), algorithm="HS256")
    return {"token": token, "user": public_user(u), "expires_in": int(TOKEN_HOURS * 3600)}


@router.get("/me")
def me(request: Request):
    return public_user(request.state.user)


# -------------------------------------------------------------- middleware ----
OPEN_PATHS = {"/api/auth/login"}
ALL_ROLE_PREFIXES = ("/api/analytics/", "/api/auth/")
ALL_ROLE_EXACT = {"/api/mapping/group-members"}
OVERVIEW_PATHS = {"/api/analytics/overview"}
SALES_FILTER_PATHS = {"/api/analytics/sales-performance", "/api/analytics/pos-achievement",
                      "/api/analytics/sales-trend", "/api/analytics/sales-mix"}


def _deny(code, msg):
    return JSONResponse({"detail": msg}, status_code=code)


def _user_from_request(request):
    h = request.headers.get("authorization") or ""
    if not h.lower().startswith("bearer "):
        return None, "Butuh login (token tidak ada)."
    try:
        claims = jwt.decode(h[7:].strip(), _secret(), algorithms=["HS256"])
    except HTTPException:
        raise
    except jwt.ExpiredSignatureError:
        return None, "Sesi berakhir, silakan login lagi."
    except Exception:
        return None, "Token tidak sah."
    u = load_users().get(str(claims.get("sub", "")).lower())
    if not u or u.get("aktif") is False:
        return None, "Akun tidak aktif."
    return u, None


def _norm(v):
    return (v or "").strip().lower()


def _filter_sales_json(path, data, allowed, spv):
    al = {_norm(x) for x in allowed}
    ok = lambda name: _norm(name) in al
    if path.endswith("/sales-performance"):
        data["salespeople"] = [s for s in data.get("salespeople", []) if ok(s.get("slp_name")) or ok(s.get("name"))]
        data["teams"] = [t for t in data.get("teams", []) if spv and t.get("team") == spv]
        data["grand_total_revenue"] = sum(s.get("revenue") or 0 for s in data["salespeople"])
    elif path.endswith("/pos-achievement"):
        data["persons"] = [p for p in data.get("persons", []) if ok(p.get("slp_name"))]
        data["spvs"] = [s for s in data.get("spvs", []) if spv and s.get("spv") == spv]
        data["pos"] = [p for p in data.get("pos", []) if ok(p.get("salesperson_now"))
                       or any(ok(m.get("holder")) for m in p.get("months", []))]
    elif isinstance(data, dict):                      # sales-trend / sales-mix: {nama: ...}
        data = {k: v for k, v in data.items() if ok(k)}
    return data


async def guard(request: Request, call_next):
    path = request.url.path
    if request.method == "OPTIONS" or not path.startswith("/api/") or path in OPEN_PATHS:
        return await call_next(request)
    try:
        u, err = _user_from_request(request)
    except HTTPException as e:
        return _deny(e.status_code, e.detail)
    if not u:
        return _deny(401, err)
    role = ROLES.get(u["role"], ROLES["sp"])
    request.state.user = u

    # Upload data penjualan & riwayatnya: Editor, BoE, Sales Manager
    if path.startswith("/api/data/"):
        if not role.get("canUpload"):
            return _deny(403, "Akses ditolak: upload data hanya untuk Editor, BoE, dan Sales Manager.")
        return await call_next(request)

    if not role["canEdit"]:
        if request.method != "GET":
            return _deny(403, "Akses ditolak: hanya Editor yang boleh mengubah data.")
        if not (path.startswith(ALL_ROLE_PREFIXES) or path in ALL_ROLE_EXACT):
            return _deny(403, "Akses ditolak untuk peran ini.")
        if path in OVERVIEW_PATHS and role["pages"] != "all":
            return _deny(403, "Akses ditolak: Overview tidak tersedia untuk peran ini.")

        # paksa kunci channel & cakupan orang lewat query string
        q = dict(parse_qsl(request.url.query, keep_blank_values=True))
        if role["channelLock"]:
            q["channels"] = role["channelLock"]
            if "channel" in q or "lc_channels" in q:
                q["channel"] = role["channelLock"]
                q["lc_channels"] = role["channelLock"]
        allowed = scope_names(u)
        if allowed is not None:
            asked = [x for x in (q.get("holders") or "").split(",") if x.strip()]
            pick = [x for x in asked if _norm(x) in {_norm(a) for a in allowed}] if asked else list(allowed)
            q["holders"] = ",".join(pick) if pick else NONE_HOLDER
            if path.endswith("/salesperson-months") and _norm(q.get("slp")) not in {_norm(a) for a in allowed}:
                return _deny(403, "Akses ditolak: salesperson di luar cakupan Anda.")
            if path.endswith(("/customer-detail", "/customer-months")):   # detail 1 customer: harus dalam cakupan
                from starlette.concurrency import run_in_threadpool
                from routers.analytics import _holder_codes
                codes = await run_in_threadpool(_holder_codes, q["holders"])
                if q.get("code") not in (codes or set()):
                    return _deny(403, "Akses ditolak: customer di luar cakupan Anda.")
        request.scope["query_string"] = urlencode(q).encode("utf-8")

        resp = await call_next(request)
        if allowed is not None and path in SALES_FILTER_PATHS and resp.status_code == 200:
            body = b"".join([c async for c in resp.body_iterator])
            try:
                data = _filter_sales_json(path, json.loads(body), allowed, u.get("spv") if role["scope"] == "spv" else None)
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            except Exception:
                return _deny(500, "Gagal menyaring data sesuai cakupan.")
            headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-length",)}
            return Response(body, status_code=200, headers=headers, media_type="application/json")
        return resp

    return await call_next(request)
