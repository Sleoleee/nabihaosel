// Konfigurasi tampilan login & label peran.
// Akun, password (ter-hash) dan hak akses kini dikelola & dicek di SERVER (backend/auth.py,
// tabel app_users). Tidak ada username/password di kode front end.

export const AUTH_KEY = 'nabihaosel_auth'
export const BRAND_NAME = 'Selamat Datang'
export const BRAND_TAGLINE = 'Sales Analytics Dashboard'

// Definisi peran: halaman yang boleh dibuka, kunci channel, cakupan data, hak edit.
// pages: 'all' atau 'no-overview' (semua kecuali Overview).
// channelLock: null (semua channel) atau 'K25' (dikunci K25).
// scope: 'all' | 'spv' (hanya tim SPV-nya) | 'self' (hanya dirinya).
export const ROLES = {
  editor:  { label: 'Editor',        pages: 'all',         channelLock: null,  scope: 'all',  canEdit: true  },
  boe:     { label: 'BoE',           pages: 'all',         channelLock: null,  scope: 'all',  canEdit: false },
  manager: { label: 'Sales Manager', pages: 'all',         channelLock: 'K25', scope: 'all',  canEdit: false },
  spv:     { label: 'SPV',           pages: 'no-overview', channelLock: 'K25', scope: 'spv',  canEdit: false },
  sp:      { label: 'Team Sales',    pages: 'no-overview', channelLock: 'K25', scope: 'self', canEdit: false },
}
