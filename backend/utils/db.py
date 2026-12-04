import os
try:
    from supabase import create_client, Client
except Exception:          # server tanpa library supabase (mode PostgreSQL saja)
    create_client, Client = None, object

try:
    from supabase.client import ClientOptions
except Exception:  # nama modul berbeda antar versi
    try:
        from supabase.lib.client_options import ClientOptions
    except Exception:
        ClientOptions = None

_client: Client = None

def get_client() -> Client:
    """Klien database aplikasi.
    - DATABASE_URL terisi  -> PostgreSQL langsung (laptop / server TPF) via utils.pg_client
    - selain itu           -> Supabase (SUPABASE_URL + SUPABASE_SERVICE_KEY), perilaku lama.
    - DB_TARGET=supabase   -> paksa Supabase walau DATABASE_URL ada (masa transisi: kirim data ke sandbox lama)"""
    global _client
    force_sb = (os.getenv("DB_TARGET") or "").strip().lower() == "supabase"
    if _client is None and not force_sb and (os.getenv("DATABASE_URL") or "").strip():
        from utils.pg_client import make_client
        _client = make_client()
        return _client
    if _client is None:
        url = (os.getenv("SUPABASE_URL") or "").strip().strip('"').strip("'").rstrip("/")
        key = (os.getenv("SUPABASE_SERVICE_KEY") or "").strip().strip('"').strip("'")
        # URL harus 'https://<ref>.supabase.co' (Project URL di Settings -> API),
        # BUKAN URL dashboard 'https://supabase.com/dashboard/project/<ref>'.
        if "/dashboard/" in url or url.endswith("supabase.com"):
            raise SystemExit(
                f"SUPABASE_URL salah: '{url}'.\n"
                "Pakai Project URL dari Supabase Settings -> API, format: https://<ref>.supabase.co"
            )
        # timeout eksplisit: socket yang nge-hang -> error yang bisa di-retry, bukan freeze.
        if ClientOptions is not None:
            try:
                _client = create_client(url, key, options=ClientOptions(postgrest_client_timeout=120))
                return _client
            except Exception:
                pass
        _client = create_client(url, key)
    return _client
