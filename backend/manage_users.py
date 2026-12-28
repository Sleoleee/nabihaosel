"""
Kelola akun login dashboard (tersimpan di tabel app_users, password ter-hash).

  cd backend
  python manage_users.py seed                 # buat semua akun dari users_seed.json dgn PASSWORD BARU acak
                                              #   -> daftar password disimpan di backend/akun_login.csv (JANGAN di-commit)
                                              #   -> sekalian mengisi AUTH_SECRET di backend/.env bila belum ada
  python manage_users.py list                 # lihat daftar akun (tanpa password)
  python manage_users.py reset <username>     # ganti password 1 akun (acak) -> ditampilkan sekali
  python manage_users.py add <username> <role> "<Nama>" [--spv "SPV X"] [--self "Nama SP"]
  python manage_users.py disable <username>   # nonaktifkan (tidak bisa login, token lama ditolak <=60 dtk)
  python manage_users.py enable <username>

Peran: editor | boe | manager | spv | sp
"""
import csv
import json
import os
import secrets
import string
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
ENV = os.path.join(HERE, ".env")
try:
    from dotenv import load_dotenv
    load_dotenv(ENV)
except Exception:
    pass

from auth import ROLES, hash_password
from utils.db import get_client


def gen_password(n=12):
    alpha = string.ascii_letters + string.digits
    while True:
        p = "".join(secrets.choice(alpha) for _ in range(n))
        if any(c.isdigit() for c in p) and any(c.isupper() for c in p) and any(c.islower() for c in p):
            return p


def ensure_secret():
    if len((os.getenv("AUTH_SECRET") or "").strip()) >= 32:
        return False
    sec = secrets.token_urlsafe(48)
    with open(ENV, "a", encoding="utf-8") as f:
        f.write(f"\nAUTH_SECRET={sec}\n")
    os.environ["AUTH_SECRET"] = sec
    return True


def table():
    return get_client().table("app_users")


def upsert(row):
    row = dict(row); row["updated_at"] = datetime.now(timezone.utc).isoformat()
    table().upsert(row, on_conflict="username").execute()


def cmd_seed():
    seed = json.load(open(os.path.join(HERE, "users_seed.json"), encoding="utf-8"))
    out = []
    for u in seed:
        pw = gen_password()
        upsert({"username": u["username"], "password_hash": hash_password(pw), "role": u["role"],
                "name": u.get("name"), "spv": u.get("spv"), "self_name": u.get("self"), "aktif": True})
        out.append({"username": u["username"], "password": pw, "peran": ROLES[u["role"]]["label"],
                    "nama": u.get("name") or "", "spv": u.get("spv") or ""})
    path = os.path.join(HERE, "akun_login.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
    made = ensure_secret()
    print(f"✓ {len(out)} akun dibuat/diperbarui dengan PASSWORD BARU.")
    print(f"  Daftar username + password: {path}")
    print("  (bagikan ke masing-masing orang secara pribadi; file ini TIDAK ikut ke GitHub)")
    if made:
        print("✓ AUTH_SECRET baru ditambahkan ke backend/.env (restart back end agar terbaca).")


def cmd_list():
    rows = table().select("username,role,name,spv,self_name,aktif").execute().data or []
    for r in sorted(rows, key=lambda r: (list(ROLES).index(r["role"]) if r["role"] in ROLES else 9, r["username"])):
        print(f"  {r['username']:22} {ROLES.get(r['role'], {}).get('label', r['role']):14} {str(r.get('name') or ''):24} "
              f"{str(r.get('spv') or ''):18} {'aktif' if r.get('aktif') is not False else 'NONAKTIF'}")


def cmd_reset(username):
    rows = table().select("username").eq("username", username).execute().data
    if not rows:
        raise SystemExit(f"Akun '{username}' tidak ditemukan.")
    pw = gen_password()
    table().update({"password_hash": hash_password(pw)}).eq("username", username).execute()
    print(f"✓ Password baru untuk {username}: {pw}   (catat sekarang, tidak ditampilkan lagi)")


def cmd_add(args):
    if len(args) < 3:
        raise SystemExit(__doc__)
    username, role, name = args[0], args[1], args[2]
    if role not in ROLES:
        raise SystemExit(f"Peran harus salah satu: {', '.join(ROLES)}")
    opt = lambda k: args[args.index(k) + 1] if k in args else None
    pw = gen_password()
    upsert({"username": username, "password_hash": hash_password(pw), "role": role, "name": name,
            "spv": opt("--spv"), "self_name": opt("--self"), "aktif": True})
    print(f"✓ Akun {username} ({ROLES[role]['label']}) dibuat. Password: {pw}   (catat sekarang)")


def cmd_active(username, aktif):
    table().update({"aktif": aktif}).eq("username", username).execute()
    print(f"✓ {username} {'diaktifkan' if aktif else 'dinonaktifkan'}.")


def main():
    a = sys.argv[1:]
    if not a:
        raise SystemExit(__doc__)
    c = a[0]
    if c == "seed": cmd_seed()
    elif c == "list": cmd_list()
    elif c == "reset" and len(a) > 1: cmd_reset(a[1])
    elif c == "add": cmd_add(a[1:])
    elif c == "disable" and len(a) > 1: cmd_active(a[1], False)
    elif c == "enable" and len(a) > 1: cmd_active(a[1], True)
    else: raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
