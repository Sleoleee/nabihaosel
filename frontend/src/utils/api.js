import axios from 'axios'

const BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000'

// timeout 30s: bila endpoint berat (agg_customer_month) melewati batas serverless,
// request ditolak agar panel jatuh ke state kosong, bukan skeleton selamanya.
const api = axios.create({ baseURL: BASE, timeout: 30000 })

// ---- Autentikasi: token JWT dari /api/auth/login dikirim di setiap request ----
let _token = null
export const setAuthToken = (t) => { _token = t || null }
api.interceptors.request.use(cfg => {
  if (_token) cfg.headers = { ...(cfg.headers || {}), Authorization: `Bearer ${_token}` }
  return cfg
})
api.interceptors.response.use(r => r, err => {
  const url = err?.config?.url || ''
  if (err?.response?.status === 401 && !url.includes('/api/auth/login')) {
    window.dispatchEvent(new Event('auth:expired'))   // sesi habis -> kembali ke halaman login
  }
  return Promise.reject(err)
})
export const apiLogin = (username, password) => api.post('/api/auth/login', { username, password }).then(r => r.data)
export const apiMe = () => api.get('/api/auth/me').then(r => r.data)

export const buildParams = (filters = {}) => {
  const params = {}
  Object.entries(filters).forEach(([k, v]) => {
    if (v && v !== 'all') params[k] = v
  })
  return params
}

// Overview
// Report Center — download file Excel (blob)
export const exportReport = (jenis, params) =>
  api.get(`/api/export/${jenis}`, { params, responseType: 'blob', timeout: 120000 })

// SP mapping & target per-branch (opsi 2b)
export const getSpMaster = (tahun) => api.get('/api/settings/sp-master', { params: { tahun } }).then(r => r.data)
export const getSpTargets = (tahun) => api.get('/api/settings/sp-targets', { params: { tahun } }).then(r => r.data)
export const saveSpTargets = (rows) => api.post('/api/settings/sp-targets', { rows }).then(r => r.data)
export const spScan = (name) => api.get('/api/settings/sp-scan', { params: { name } }).then(r => r.data)

export const getSalesMonths = (year) => api.get('/api/analytics/sales-months', { params: { year } }).then(r => r.data)
export const getSalespersonMonths = (slp, year, channels) => api.get('/api/analytics/salesperson-months', { params: { slp, year, channels } }).then(r => r.data)
export const getCustomerFilterOptions = () => api.get('/api/analytics/customer-filter-options').then(r => r.data)
export const getCustomerExport = (p) => api.get('/api/analytics/customer-export', { params: p, timeout: 120000 }).then(r => r.data)
export const getCustomerAction = (p) => api.get('/api/analytics/customer-action', { params: p }).then(r => r.data)
export const getCategoryMonthMatrix = (p) => api.get('/api/analytics/category-month-matrix', { params: p }).then(r => r.data)
export const getCustomerMonths = (code, year) => api.get('/api/analytics/customer-months', { params: { code, year } }).then(r => r.data)

export const getFilters = () => api.get('/api/overview/filters').then(r => r.data)
export const getKPI = (f) => api.get('/api/overview/kpi', { params: buildParams(f) }).then(r => r.data)
export const getRevenueTrend = (f) => api.get('/api/overview/revenue-trend', { params: buildParams(f) }).then(r => r.data)
export const getBillsAOV = (f) => api.get('/api/overview/bills-aov', { params: buildParams(f) }).then(r => r.data)
export const getByKategori = (f) => api.get('/api/overview/by-kategori', { params: buildParams(f) }).then(r => r.data)
export const getByBranch = (f) => api.get('/api/overview/by-branch', { params: buildParams(f) }).then(r => r.data)
export const getAlerts = (f) => api.get('/api/overview/alerts', { params: buildParams(f) }).then(r => r.data)
export const getCategoryPairings = (f) => api.get('/api/overview/category-pairings', { params: buildParams(f) }).then(r => r.data)
export const getSalesTargets = (f) => api.get('/api/overview/sales-targets', { params: buildParams(f) }).then(r => r.data)
export const getAnalyticsFilters = () => api.get('/api/analytics/filters').then(r => r.data)
export const getAnalyticsOverview = (p) => api.get('/api/analytics/overview', { params: p }).then(r => r.data)
export const getSalesPerformance = (p) => api.get('/api/analytics/sales-performance', { params: p }).then(r => r.data)
export const getSalesMix = (p) => api.get('/api/analytics/sales-mix', { params: p }).then(r => r.data)
export const getSalesTrend = (p) => api.get('/api/analytics/sales-trend', { params: p }).then(r => r.data)
export const getCustomerAnalytics = (p) => api.get('/api/analytics/customer-analytics', { params: p }).then(r => r.data)
export const getCustomerLifecycle = (p) => api.get('/api/analytics/customer-lifecycle', { params: p }).then(r => r.data)
export const getCustomerCohort = () => api.get('/api/analytics/customer-cohort').then(r => r.data)
export const getCustomerListNew = (p) => api.get('/api/analytics/customer-list', { params: p }).then(r => r.data)
export const getProduct = (p) => api.get('/api/analytics/product', { params: p }).then(r => r.data)
export const getProductPairing = (p) => api.get('/api/analytics/product-pairing', { params: p }).then(r => r.data)
export const getProductPenetration = (p) => api.get('/api/analytics/product-penetration', { params: p }).then(r => r.data)
export const getProductSku = (p) => api.get('/api/analytics/product-sku', { params: p }).then(r => r.data)
export const getDiscount = (p) => api.get('/api/analytics/discount', { params: p }).then(r => r.data)
export const getQaReconcile = () => api.get('/api/analytics/qa-reconcile').then(r => r.data)
export const getCustomerDetail = (code) => api.get('/api/analytics/customer-detail', { params: { code } }).then(r => r.data)
export const getCustomerBridge = (p) => api.get('/api/analytics/customer-bridge', { params: p }).then(r => r.data)
export const getCustomerGroups = (p) => api.get('/api/analytics/customer-groups', { params: p }).then(r => r.data)
export const getTerritory = (p) => api.get('/api/analytics/territory', { params: p }).then(r => r.data)
export const getTerritoryDetail = (province_code, p) => api.get('/api/analytics/territory-detail', { params: { province_code, ...p } }).then(r => r.data)
export const getTerritoryMeta = () => api.get('/api/analytics/territory-meta').then(r => r.data)

// Settings
export const getSettingsYears = () => api.get('/api/settings/years').then(r => r.data)
export const getGroups = (year) => api.get('/api/settings/groups', { params: { year } }).then(r => r.data)
export const saveGroups = (payload) => api.post('/api/settings/groups', payload).then(r => r.data)
export const getTargets = (year) => api.get('/api/settings/targets', { params: { year } }).then(r => r.data)
export const saveTargets = (payload) => api.post('/api/settings/targets', payload).then(r => r.data)
export const getRegistry = (year) => api.get('/api/settings/registry', { params: { year } }).then(r => r.data)
export const saveRegistry = (payload) => api.post('/api/settings/registry', payload).then(r => r.data)

// Customers
export const getRFM = (f) => api.get('/api/customers/rfm', { params: buildParams(f) }).then(r => r.data)
export const getTiers = (f) => api.get('/api/customers/tiers', { params: buildParams(f) }).then(r => r.data)
export const getCustomerList = (f) => api.get('/api/customers/list', { params: f }).then(r => r.data)
export const getRecency = (f) => api.get('/api/customers/recency', { params: buildParams(f) }).then(r => r.data)
export const getCustomerSummary = (f) => api.get('/api/customers/summary', { params: f }).then(r => r.data)
export const getRfmBubble = (f) => api.get('/api/customers/rfm-bubble', { params: buildParams(f) }).then(r => r.data)

// Products
export const getKategoriTrend = (f) => api.get('/api/products/kategori-trend', { params: buildParams(f) }).then(r => r.data)
export const getKategoriGrowth = (f) => api.get('/api/products/kategori-growth', { params: buildParams(f) }).then(r => r.data)
export const getTopProducts = (f) => api.get('/api/products/top-products', { params: buildParams(f) }).then(r => r.data)
export const getHeatmap = (f) => api.get('/api/products/heatmap', { params: buildParams(f) }).then(r => r.data)

// Sales
export const getLeaderboard = (f) => api.get('/api/sales/leaderboard', { params: buildParams(f) }).then(r => r.data)
export const getSalesChart = (f) => api.get('/api/sales/chart', { params: buildParams(f) }).then(r => r.data)
export const getSalesDrilldown = (name, f) => api.get(`/api/sales/drilldown/${encodeURIComponent(name)}`, { params: buildParams(f) }).then(r => r.data)
export const getSalesScatter = (f) => api.get('/api/sales/scatter', { params: buildParams(f) }).then(r => r.data)

// Discounts
export const getDiscountOverview = (f) => api.get('/api/discounts/overview', { params: buildParams(f) }).then(r => r.data)
export const getDiscountDist = (f) => api.get('/api/discounts/distribution', { params: buildParams(f) }).then(r => r.data)
export const getDiscountMonthly = (f) => api.get('/api/discounts/monthly', { params: buildParams(f) }).then(r => r.data)
export const getDiscountByCustomer = (f) => api.get('/api/discounts/by-customer', { params: buildParams(f) }).then(r => r.data)
export const getPriceIntegrity = (f) => api.get('/api/discounts/price-integrity', { params: buildParams(f) }).then(r => r.data)

// Upload
export const checkYears = (years) => api.get('/api/upload/check-years', { params: { years: years.join(',') } }).then(r => r.data)
export const uploadFile = (file, mode) => {
  const form = new FormData()
  form.append('file', file)
  return api.post(`/api/upload?mode=${mode}`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  }).then(r => r.data)
}
export const getUploadHistory = () => api.get('/api/upload/history').then(r => r.data)
export const getChannelStatus = () => api.get('/api/upload/channel-status').then(r => r.data)
export const deleteData = (payload) => api.post('/api/upload/delete', payload).then(r => r.data)

// Upload data penjualan (tarikan SAP) — diproses di belakang layar
export const uploadSales = (file, onProgress) => {
  const form = new FormData(); form.append('file', file)
  return api.post('/api/data/sales/upload', form, {
    headers: { 'Content-Type': 'multipart/form-data' }, timeout: 15 * 60 * 1000,
    onUploadProgress: (e) => onProgress && e.total && onProgress(Math.round(e.loaded / e.total * 100)),
  }).then(r => r.data)
}
export const getDataJobs = () => api.get('/api/data/jobs').then(r => r.data)
export const getDataJob = (id) => api.get(`/api/data/jobs/${id}`).then(r => r.data)
export const confirmDataJob = (id) => api.post(`/api/data/jobs/${id}/confirm`).then(r => r.data)
export const cancelDataJob = (id) => api.post(`/api/data/jobs/${id}/cancel`).then(r => r.data)
export const getDataStatus = () => api.get('/api/data/status').then(r => r.data)

// Mapping atribusi SP (Kode C)
export const getMapCustomerC = (p) => api.get('/api/mapping/customer-c', { params: p }).then(r => r.data)
export const saveMapCustomerC = (payload) => api.post('/api/mapping/customer-c', payload).then(r => r.data)
export const getCustomerCHistory = (code) => api.get('/api/mapping/customer-c/history', { params: { customer_code: code } }).then(r => r.data)
export const getCSalesperson = () => api.get('/api/mapping/c-salesperson').then(r => r.data)
export const saveCSalesperson = (payload) => api.post('/api/mapping/c-salesperson', payload).then(r => r.data)
export const deleteCSalesperson = (kode_c, valid_from) => api.delete('/api/mapping/c-salesperson', { params: { kode_c, valid_from } }).then(r => r.data)
export const getCCodes = () => api.get('/api/mapping/c-codes').then(r => r.data)
export const getMappingHealth = () => api.get('/api/mapping/health').then(r => r.data)
export const setKodeMeta = (payload) => api.post('/api/mapping/kode-meta', payload).then(r => r.data)
export const getTargetC = (tahun) => api.get('/api/mapping/target-c', { params: { tahun } }).then(r => r.data)
export const saveTargetC = (rows) => api.post('/api/mapping/target-c', { rows }).then(r => r.data)
export const getSlpSuggest = () => api.get('/api/mapping/slp-suggest').then(r => r.data)
export const saveCustomerGroup = (changes) => api.post('/api/mapping/customer-group', { changes }).then(r => r.data)
export const getGroupMembers = (group) => api.get('/api/mapping/group-members', { params: { group } }).then(r => r.data)
export const getPosAchievement = (p) => api.get('/api/analytics/pos-achievement', { params: p }).then(r => r.data)
export const getCSpv = () => api.get('/api/mapping/c-spv').then(r => r.data)
export const saveCSpv = (payload) => api.post('/api/mapping/c-spv', payload).then(r => r.data)
export const deleteCSpv = (kode_c, valid_from) => api.delete('/api/mapping/c-spv', { params: { kode_c, valid_from } }).then(r => r.data)
export const getSpvSuggest = () => api.get('/api/mapping/spv-suggest').then(r => r.data)
