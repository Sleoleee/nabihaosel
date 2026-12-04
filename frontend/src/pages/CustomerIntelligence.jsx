import { useState, useEffect, useMemo, useRef } from 'react'
import {
  BarChart, Bar, ComposedChart, Line, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, Cell, ScatterChart, Scatter, ZAxis, Legend,
} from 'recharts'
import Card from '../components/Card'
import Skeleton, { SkeletonCard } from '../components/Skeleton'
import { formatRupiah, formatRupiahShort, formatNumber } from '../utils/format'
import { useGlobalFilters } from '../context/GlobalFilters'
import { useAuth } from '../context/Auth'
import { scopeNames } from '../auth/access'
import {
  getCustomerAnalytics, getCustomerLifecycle, getCustomerCohort, getCustomerListNew,
  getCustomerBridge, getCustomerDetail, getCustomerGroups, getGroupMembers, getCustomerMonths, getCategoryMonthMatrix, getCustomerAction, getCustomerFilterOptions, getCustomerExport,
} from '../utils/api'

// Palet warna SP dalam tone merah brand (+ abu utk Tanpa Pemegang).
const SP_TONES = ['#d31137','#8c1a2f','#ef7a92','#a8324a','#e0566f','#6e1222','#c74d63','#f2a8b6']
const SP_GREY = '#b4aca8'
function spColorMap(names) {
  const m = {}; let i = 0
  for (const n of names) { m[n] = (n === 'Tanpa Pemegang') ? SP_GREY : SP_TONES[i++ % SP_TONES.length] }
  return m
}

const RFM_COLORS = {
  Champions:{bar:'#22c55e',bg:'#dcfce7',text:'#166534'}, Loyal:{bar:'#4ade80',bg:'#d1fae5',text:'#065f46'},
  Promising:{bar:'#fbbf24',bg:'#fef9c3',text:'#854d0e'}, 'Need Attention':{bar:'#f59e0b',bg:'#ffedd5',text:'#9a3412'},
  'At Risk':{bar:'#fc617e',bg:'#fee2e2',text:'#991b1b'}, Lost:{bar:'#d31137',bg:'#f1f5f9',text:'#475569'},
}
const RFM_ORDER = ['At Risk','Lost','Need Attention','Promising','Loyal','Champions']
const TIER_COLORS = ['#d31137','#e0243f','#ec3650','#f44f64','#f96b7e','#fc8799','#fca4b5','#fbbfc9','#f8d4dc','#f2e4e8','#eedce0','#e8d6d9','#e2d0d3']
const tt = { contentStyle:{background:'#1a1a1a',border:'none',borderRadius:8,color:'#fff',fontSize:12}, itemStyle:{color:'#fff'}, cursor:{fill:'rgba(255,255,255,0.06)'} }
const SEGMENT_ACTION = {
  'At Risk':'Hubungi + insentif comeback dalam 7 hari.', Lost:'Campaign win-back; bila gagal, stop biaya akuisisi.',
  'Need Attention':'Pengingat + promo terbatas sebelum menjauh.', Promising:'Tawarkan produk pelengkap agar frekuensi naik.',
  Loyal:'Program poin agar naik ke Champions.', Champions:'Reward eksklusif; jadikan advokat.',
}
const heat = (p) => { const t=Math.max(0,Math.min(100,p))/100; const r=Math.round(211+(240-211)*(1-t)); const g=Math.round(17+(253-17)*(1-t)*0.4+ (0)); return `rgba(211,17,55,${0.12+t*0.8})` }

const STATUS_COL = { 'Aktif':'#22c55e', 'Tidak Aktif':'#f59e0b', 'Hilang':'#d31137' }
const statusOf = (days) => days==null ? 'Hilang' : days<=90 ? 'Aktif' : days<=180 ? 'Tidak Aktif' : 'Hilang'
const StatusPill = ({ s }) => s ? <span style={{ background: (STATUS_COL[s]||'#999')+'22', color:STATUS_COL[s]||'#666', fontSize:11, padding:'2px 8px', borderRadius:10, fontWeight:600, whiteSpace:'nowrap' }}>{s}</span> : null
function tierRange(t){ const p=String(t).split('— '); return p[1]?p[1].trim():'' }
function MiniStat({ label, value }){ return (
  <div><div style={{ fontSize:10.5, color:'#888' }}>{label}</div><div style={{ fontSize:15, fontWeight:700 }}>{value}</div></div>
) }

export default function CustomerIntelligence() {
  const g = useGlobalFilters()
  const { user } = useAuth()
  const [an, setAn] = useState(null)
  const [life, setLife] = useState(null)
  const [cohort, setCohort] = useState(null)
  const [list, setList] = useState(null)
  const [ritmeSel, setRitmeSel] = useState(null)   // {ritme, kondisi} dari klik panel Customer Retention
  const [lifeSel, setLifeSel] = useState(null)     // {tahun, bulan, status, label} dari klik Lifecycle Flow
  const tableRef = useRef(null)
  // Filter SPV / SP (diiriskan dgn hak akses login). Arti: customer yg PERNAH dipegang SP tsb.
  const [fopts, setFopts] = useState(null)
  const [spvSel, setSpvSel] = useState(user?.scope==='spv' ? (user?.spv||'') : '')
  const [spSel, setSpSel] = useState(user?.scope==='self' ? (user?.self||'') : '')
  useEffect(() => { getCustomerFilterOptions().then(setFopts).catch(()=>setFopts(null)) }, [])
  const teamOf = (spv) => (fopts?.spvs||[]).find(x=>x.spv===spv)?.members || []
  const holders = useMemo(() => {
    const base = scopeNames(user)                       // null = semua
    let pick = null
    if (spSel) pick = [spSel]
    else if (spvSel) pick = user?.scope==='spv' ? (base||[]) : teamOf(spvSel)
    let out = pick ?? base
    if (pick && base) { const b = new Set(base.map(x=>x.toLowerCase())); out = pick.filter(x=>b.has(x.toLowerCase())) }
    if (out == null) return undefined
    return out.length ? out.join(',') : '__tidak_ada__'
  }, [user, spSel, spvSel, fopts])  // eslint-disable-line
  const scopedList = list?.data || []   // server sudah menerapkan cakupan (param holders)
  const [bridge, setBridge] = useState(null)
  const [detail, setDetail] = useState(null)
  const [loading, setLoading] = useState(true)
  const [heavyLoading, setHeavyLoading] = useState(true)
  const [tier, setTier] = useState('all')
  const [status, setStatus] = useState('all'); const [search, setSearch] = useState(''); const [page, setPage] = useState(1)
  const [lifeMode, setLifeMode] = useState('count')
  const [groupMode, setGroupMode] = useState('individu')   // individu | group
  const [ranking, setRanking] = useState(null)
  const [grpDetail, setGrpDetail] = useState(null)      // {group, members, loading}
  const [rankLoading, setRankLoading] = useState(true)

  const years = g?.years?.join(',') || undefined
  const channels = g?.channels?.join(',') || undefined

  useEffect(() => {
    if (!g?.ready) return
    // Bagian ringan (dim_customer) — tampil duluan.
    setLoading(true)
    getCustomerAnalytics({ channels, holders }).then(setAn)
      .catch(()=>{}).finally(()=>setLoading(false))
  }, [g?.ready, years, channels, holders])

  // Bagian berat (agg_customer_month: lifecycle + bridge) — dimuat terpisah agar tak memblokir page.
  useEffect(() => {
    if (!g?.ready) return
    setHeavyLoading(true); setLife(null); setBridge(null)
    Promise.all([
      getCustomerLifecycle({ years, channels, holders }),
      getCustomerBridge({ years, channels, holders }),
    ]).then(([l,b])=>{ setLife(l); setBridge(b) })
      .catch(()=>{}).finally(()=>setHeavyLoading(false))
  }, [g?.ready, years, channels, holders])

  // Peringkat Group vs Individu (rollup client -> group induk)
  useEffect(() => {
    if (!g?.ready) return
    setRankLoading(true)
    if (groupMode !== 'group') { setRankLoading(false); return }
    getCustomerGroups({ mode: 'group', years, channels, holders })
      .then(setRanking).catch(()=>setRanking(null)).finally(()=>setRankLoading(false))
  }, [g?.ready, groupMode, years, channels, holders])
  useEffect(()=>setPage(1),[groupMode])

  // Mode Group: HANYA group induk; cakupan SP/SPV & akses sudah diterapkan server (holders)
  const groupRows = useMemo(() => {
    const q = (search||'').trim().toLowerCase()
    return (ranking?.entities||[])
      .filter(e => e.is_group)
      .filter(e => !q || (e.label||'').toLowerCase().includes(q))
  }, [ranking, search])
  const groupStats = useMemo(() => {
    const total = groupRows.reduce((a,e)=>a+(e.revenue||0),0)
    const top5 = groupRows.slice(0,5).reduce((a,e)=>a+(e.revenue||0),0)
    const all = ranking?.total_revenue || 0
    return { total, top5: total?Math.round(top5/total*1000)/10:0, shareAll: all?Math.round(total/all*1000)/10:0 }
  }, [groupRows, ranking])

  useEffect(() => {
    if (!g?.ready) return
    getCustomerListNew({ tier, status, search, page, limit:25, holders,
      ritme: ritmeSel?.ritme, kondisi: ritmeSel?.kondisi, ...lcParams, lc_channels: channels,
      channel: g.channels?.length===1?g.channels[0]:undefined }).then(setList).catch(()=>{})
  }, [g?.ready, tier, status, search, page, channels, holders, ritmeSel, lifeSel])
  useEffect(()=>setPage(1),[tier,status,search,ritmeSel,lifeSel,holders])

  // Panel aksi: Customer Pareto & Customer Retention (ikut filter halaman + akses)
  const [act, setAct] = useState(null)
  const [actLoading, setActLoading] = useState(true)
  useEffect(() => {
    if (!g?.ready) return
    setActLoading(true)
    getCustomerAction({ years, channels, status, tier, search: search || undefined, holders })
      .then(setAct).catch(()=>setAct(null)).finally(()=>setActLoading(false))
  }, [g?.ready, years, channels, status, tier, search, holders])
  // ---------- Download Daftar Customer: Excel lengkap (multi-sheet) & CSV ringkas ----------
  const [exp, setExp] = useState('')   // pesan progres
  const exportCustomers = async (kind) => {
    if (exp) return
    const base = { mode: groupMode, years, channels, status, tier, search: search || undefined, holders,
                   ritme: ritmeSel?.ritme, kondisi: ritmeSel?.kondisi, ...lcParams }
    const tag = [groupMode, years || 'terbaru', spvSel && spvSel.replace(/\s+/g,'-'), spSel && spSel.replace(/\s+/g,'-'),
                 status!=='all' && status, tier!=='all' && String(tier).split(' — ')[0].replace(/\s+/g,''),
                 ritmeSel?.kondisi, lifeSel && `${lifeSel.status.replace(/\s+/g,'')}-${lifeSel.tahun}${String(lifeSel.bulan).padStart(2,'0')}`].filter(Boolean).join('_')
    const fetchAll = async (part, label) => {
      let page = 1, rows = [], total = 0
      do {
        setExp(`Mengambil ${label}${total?` (${rows.length}/${total})`:''}…`)
        const r = await getCustomerExport({ ...base, part, page, size: 8000 })
        rows = rows.concat(r.rows || []); total = r.total || 0; page += 1
      } while (rows.length < total)
      return rows
    }
    try {
      const summary = await fetchAll('summary', 'ringkasan customer')
      if (!summary.length) { setExp('Tidak ada customer sesuai filter.'); setTimeout(()=>setExp(''), 3000); return }
      if (kind === 'csv') {
        const cols = Object.keys(summary[0])
        const esc = (v) => `"${String(v ?? '').replace(/"/g,'""')}"`
        const csv = '﻿' + [cols.map(esc).join(','), ...summary.map(r=>cols.map(k=>esc(r[k])).join(','))].join('\n')
        const url = URL.createObjectURL(new Blob([csv], { type:'text/csv;charset=utf-8' }))
        const el = document.createElement('a'); el.href = url; el.download = `customer_ringkas_${tag}.csv`; el.click(); URL.revokeObjectURL(url)
        setExp(''); return
      }
      const monthly = await fetchAll('monthly', 'revenue bulanan per SP')
      const category = await fetchAll('category', 'kategori × bulan')
      const members = groupMode === 'group' ? await fetchAll('group', 'anggota group') : []
      setExp('Menyusun file Excel…')
      const XLSX = await import('xlsx')
      const wb = XLSX.utils.book_new()
      const sheet = (rows, name, widths) => {
        const ws = XLSX.utils.json_to_sheet(rows.length ? rows : [{ Keterangan: 'Tidak ada data' }])
        const cols = Object.keys(rows[0] || { Keterangan: '' })
        ws['!cols'] = cols.map(c => ({ wch: widths?.[c] || Math.min(40, Math.max(10, c.length + 2)) }))
        if (ws['!ref']) ws['!autofilter'] = { ref: ws['!ref'] }
        XLSX.utils.book_append_sheet(wb, ws, name)
      }
      const W = { 'Nama Customer':34, 'Group':26, 'Riwayat Pemegang':48, 'Kategori':24, 'Item Favorit':28, 'Kategori Favorit':20, 'Salesperson Saat Ini':18, 'SP Pemegang Bulan Itu':20 }
      if (groupMode === 'group') {
        sheet(groupRows.map(e => ({ Group: e.label, Salesperson: e.salesperson, Outlet: e.n_customers, 'Revenue Periode': e.revenue,
                                    'Share %': e.share, 'YoY %': e.growth_yoy, 'Outlet Tidak Aktif': e.nonaktif || 0 })), 'Group', W)
        sheet(members, 'Anggota Group', W)
      }
      sheet(summary, 'Ringkasan', W)
      sheet(monthly, 'Revenue Bulanan', W)
      sheet(category, 'Kategori x Bulan', W)
      const info = [
        ['Dibuat', new Date().toLocaleString('id-ID')],
        ['Mode', groupMode === 'group' ? 'Group (hanya anggota group)' : 'Individu'],
        ['Tahun (sheet Revenue Bulanan & Kategori x Bulan)', years || 'tahun terbaru'],
        ['Channel', g?.channels?.join(', ') || 'Semua'],
        ['SPV', spvSel || 'Semua'], ['Salesperson', spSel || 'Semua'],
        ['Status', status], ['Tier', tier], ['Cari', search || '-'],
        ['Kondisi siklus beli', ritmeSel?.kondisi || '-'],
        ['Lifecycle', lifeSel ? `${lifeSel.status} per akhir ${lifeSel.label}` : '-'],
        ['Login', `${user?.name || ''} (${user?.roleLabel || ''})`],
        [],
        ['Definisi', ''],
        ['Revenue', 'SUM(New_Row_Total)'],
        ['Siklus Beli (Ritme Beli Normal)', 'median jeda hari antar hari beli'],
        ['Kondisi Ritme', 'sesuai / telat = perlu follow up (lewat siklus beli) / baru1x / hilang (>180 hari)'],
        ['SP Pemegang Bulan Itu', 'pemegang Kode C customer pada tanggal 15 bulan itu (Tanpa Pemegang bila belum dipetakan)'],
        ['Filter SP/SPV', 'customer yang PERNAH dipegang SP tsb'],
      ]
      XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(info), 'Keterangan')
      XLSX.writeFile(wb, `customer_lengkap_${tag}.xlsx`)
      setExp('')
    } catch (e) {
      console.error(e); setExp('Gagal membuat file. Coba lagi.'); setTimeout(()=>setExp(''), 4000)
    }
  }
  const openCustomer = (code) => { setDetail({loading:true}); getCustomerDetail(code).then(setDetail).catch(()=>setDetail(null)) }
  const pickLife = (row, st) => {
    if (!row || !st) return
    setLifeSel(cur => (cur && cur.tahun===row.tahun && cur.bulan===row.bulan && cur.status===st) ? null
      : { tahun: row.tahun, bulan: row.bulan, status: st, label: `${C_MONTHS[row.bulan-1]} ${row.tahun}` })
    setRitmeSel(null)
    setGroupMode('individu')
    setTimeout(()=>tableRef.current?.scrollIntoView({ behavior:'smooth', block:'start' }), 50)
  }
  const lcParams = lifeSel ? { lc_month: `${lifeSel.tahun}-${String(lifeSel.bulan).padStart(2,'0')}`, lc_status: lifeSel.status } : {}
  const pickRitme = (ritme, kondisi) => {
    setRitmeSel(cur => (cur && cur.ritme===ritme && cur.kondisi===kondisi) ? null : { ritme, kondisi })
    setLifeSel(null)
    setGroupMode('individu')
    setTimeout(()=>tableRef.current?.scrollIntoView({ behavior:'smooth', block:'start' }), 50)
  }

  // Matriks kategori x bulan untuk SEMUA customer yang lolos filter (status/tier/cari/akses/channel)
  const [catYear, setCatYear] = useState(null)
  const [coreOnly, setCoreOnly] = useState(false)
  const [cmx, setCmx] = useState(null)
  const [cmxLoading, setCmxLoading] = useState(true)
  const matYear = g?.years?.length === 1 ? Number(g.years[0]) : catYear
  useEffect(() => {
    if (!g?.ready) return
    setCmxLoading(true)
    getCategoryMonthMatrix({ year: matYear || undefined, channels, status, tier, search: search || undefined, holders, core_only: coreOnly })
      .then(r => { setCmx(r); if (!matYear) setCatYear(r.year) }).catch(()=>setCmx(null)).finally(()=>setCmxLoading(false))
  }, [g?.ready, matYear, channels, status, tier, search, holders, coreOnly])

  if (!g) return null
  const kpi = an?.kpi
  const newCust = (life||[]).reduce((s,m)=>s+m.New,0)
  // tier_dist sudah urut Tier 1 -> 13 dari backend
  const tierData = (an?.tier_dist||[]).filter(t=>t.count>0)
    .map(t=>({ full:t.tier, tier:String(t.tier).split(' — ')[0], range:tierRange(t.tier), count:t.count, revenue:t.revenue, pctRev:t.pct_rev }))
  const statusData = an?.status_dist || []
  const selStyle = { border:'1px solid #ddd', borderRadius:6, padding:'5px 8px', fontSize:12, background:'#fff', cursor:'pointer' }

  // Cohort pivot (12 cohort terbaru, n 0..11)
  const cohortMonths = [...new Set((cohort||[]).map(c=>c.cohort_bulan))].sort().slice(-12)
  const cohortMap = {}; (cohort||[]).forEach(c=>{ cohortMap[`${c.cohort_bulan}|${c.bulan_ke_n}`]=c })

  const kpiCards = kpi ? [
    { t:'TOTAL CUSTOMER', v:formatNumber(kpi.total_customers) },
    { t:'AVG REVENUE / CUSTOMER', v:formatRupiahShort(kpi.avg_rev_per_customer) },
    { t:'NET CUSTOMER GROWTH', v: bridge?`${bridge.net_growth.net>=0?'+':''}${formatNumber(bridge.net_growth.net)}`:'—',
      accent: bridge && bridge.net_growth.net<0?'#d31137':'#15803d',
      sub: bridge?`New ${bridge.net_growth.new} · Lost ${bridge.net_growth.lost}`:'' },
  ] : []

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:12 }}>
      {/* filter lokal */}
      <div style={{ position:'sticky', top:108, zIndex:80, background:'#fff', borderBottom:'1px solid #e5e7eb',
        padding:'8px 32px', marginLeft:-32, marginRight:-32, display:'flex', gap:10, alignItems:'center', flexWrap:'wrap' }}>
        <span style={{ fontSize:11, fontWeight:700, color:'#888' }}>FILTER CUSTOMER</span>
        <select style={selStyle} value={status} onChange={e=>setStatus(e.target.value)}><option value="all">Semua Status</option><option value="Aktif">Aktif</option><option value="Tidak Aktif">Tidak Aktif</option><option value="Hilang">Hilang</option><option value="Perhatian">Perlu Perhatian (Tidak Aktif + Hilang)</option></select>
        <select style={selStyle} value={tier} onChange={e=>setTier(e.target.value)}><option value="all">Semua Tier</option>{(an?.tier_dist||[]).map(t=><option key={t.tier} value={t.tier}>{t.tier}</option>)}</select>
        <select style={{...selStyle, ...(user?.scope!=='all'?{background:'#f4f4f5',cursor:'not-allowed'}:{})}} value={spvSel}
          disabled={user?.scope!=='all'} onChange={e=>{ setSpvSel(e.target.value); setSpSel('') }} title={user?.scope!=='all'?'Dikunci sesuai hak akses':''}>
          <option value="">Semua SPV</option>
          {(user?.scope==='all' ? (fopts?.spvs||[]).map(x=>x.spv) : [user?.spv].filter(Boolean)).map(v=><option key={v} value={v}>{v}</option>)}
        </select>
        <select style={{...selStyle, ...(user?.scope==='self'?{background:'#f4f4f5',cursor:'not-allowed'}:{})}} value={spSel}
          disabled={user?.scope==='self'} onChange={e=>setSpSel(e.target.value)} title={user?.scope==='self'?'Dikunci sesuai hak akses':''}>
          <option value="">{spvSel?'Semua SP di tim':'Semua Salesperson'}</option>
          {(() => {
            const base = scopeNames(user)
            let opts = spvSel ? (user?.scope==='spv' ? (base||[]) : teamOf(spvSel)) : (base || fopts?.sps || [])
            if (user?.scope==='self') opts = [user?.self].filter(Boolean)
            return [...new Set(opts)].sort((a,b)=>a.localeCompare(b)).map(v=><option key={v} value={v}>{v}</option>)
          })()}
        </select>
        <input placeholder="🔍 cari customer" value={search} onChange={e=>setSearch(e.target.value)} style={{...selStyle,width:160}}/>
      </div>

      {/* Baris 1 — KPI */}
      <div style={{ display:'grid', gridTemplateColumns:'repeat(3,1fr)', gap:10 }}>
        {loading||!kpi ? [1,2,3].map(i=><SkeletonCard key={i} style={{height:88}}/>) : kpiCards.map((c,i)=>(
          <div key={i} style={{ background:'#fff', borderRadius:10, padding:14, minHeight:88, boxShadow:'0 1px 4px rgba(0,0,0,0.07)', border:'1px solid #f0f0f0', borderTop:c.accent?`3px solid ${c.accent}`:'1px solid #f0f0f0', display:'flex', flexDirection:'column', justifyContent:'space-between', gap:4 }}>
            <div style={{ fontSize:10, color:'#888', fontWeight:600 }}>{c.t}</div>
            <div style={{ fontSize:18, fontWeight:700, color:c.accent||'#1a1a1a' }}>{c.v}</div>
            <div style={{ fontSize:10, color:'#999' }}>{c.sub||' '}</div>
          </div>
        ))}
      </div>

      {/* Klasifikasi Status + Customer Tier (tinggi sama) — klik untuk memfilter tabel */}
      <div style={{ display:'grid', gridTemplateColumns:'minmax(0,5fr) minmax(0,8fr)', gap:12, alignItems:'stretch' }}>
        <Card style={{ padding:16, display:'flex', flexDirection:'column' }}>
          <div style={{ fontSize:13, fontWeight:600 }}>Klasifikasi Status</div>
          <div style={{ fontSize:10.5, color:'#aaa', margin:'2px 0 12px' }}>Klik untuk memfilter tabel customer · klik lagi untuk reset. Aktif ≤3 bln · Tidak Aktif 3–6 bln · Hilang &gt;6 bln.</div>
          {loading ? <Skeleton height={300}/> : !statusData.length ? <div style={{color:'#888',fontSize:13}}>Tidak ada data untuk filter ini</div> : (
            <div style={{ display:'flex', flexDirection:'column', gap:10, flex:1 }}>
              {statusData.map(s => { const col=STATUS_COL[s.status]||'#999'; const on = status===s.status
                return (
                  <button key={s.status} onClick={()=>{ setStatus(on?'all':s.status); setGroupMode('individu') }}
                    style={{ flex:1, textAlign:'left', cursor:'pointer', borderRadius:10, padding:'12px 14px',
                      border: on?`2px solid ${col}`:'1px solid #eee', background: on?`${col}12`:'#fff',
                      display:'flex', flexDirection:'column', justifyContent:'center', gap:2, font:'inherit' }}>
                    <span style={{ fontSize:12, fontWeight:700, color:col }}>{s.status}{on?' ✓':''}</span>
                    <span style={{ fontSize:22, fontWeight:700, color:'#1a1a1a' }}>{formatNumber(s.count)}</span>
                    <span style={{ fontSize:11, color:'#777' }}>{s.pct}% customer · {formatRupiahShort(s.revenue)}</span>
                    <span style={{ height:6, background:'#f1f1f2', borderRadius:3, marginTop:6, display:'block' }}>
                      <span style={{ display:'block', height:6, width:`${s.pct}%`, background:col, borderRadius:3 }}/>
                    </span>
                  </button>
                )})}
            </div>
          )}
        </Card>
        <Card style={{ padding:16 }}>
          <div style={{ fontSize:13, fontWeight:600 }}>Customer Tier Distribution</div>
          <div style={{ fontSize:10.5, color:'#aaa', margin:'2px 0 10px' }}>Tier dari rata-rata belanja per bulan aktif · klik baris untuk memfilter tabel.</div>
          {loading ? <Skeleton height={300}/> : !tierData.length ? <div style={{color:'#888',fontSize:13}}>Tidak ada data untuk filter ini</div> : (()=>{
            const mx = Math.max(...tierData.map(t=>t.count),1)
            return (
              <table style={{ width:'100%', borderCollapse:'collapse', fontSize:11.5 }}>
                <thead><tr style={{ color:'#888', fontSize:10.5 }}>
                  <th style={{ textAlign:'left', padding:'4px 6px', fontWeight:600 }}>Tier</th>
                  <th style={{ textAlign:'left', padding:'4px 6px', fontWeight:600 }}>Avg belanja / bln aktif</th>
                  <th style={{ textAlign:'left', padding:'4px 6px', fontWeight:600, width:'36%' }}>Customer</th>
                  <th style={{ textAlign:'right', padding:'4px 6px', fontWeight:600 }}>Cust</th>
                  <th style={{ textAlign:'right', padding:'4px 6px', fontWeight:600 }}>% Rev</th>
                </tr></thead>
                <tbody>
                  {tierData.map((t,i)=>{ const on = tier===t.full
                    return (
                      <tr key={t.full} onClick={()=>{ setTier(on?'all':t.full); setGroupMode('individu') }}
                        style={{ cursor:'pointer', background:on?'#fdecef':'transparent', borderBottom:'1px solid #f5f5f5' }}>
                        <td style={{ padding:'5px 6px', fontWeight:700, whiteSpace:'nowrap', color:on?'#d31137':'#1a1a1a' }}>{t.tier}{on?' ✓':''}</td>
                        <td style={{ padding:'5px 6px', color:'#555', whiteSpace:'nowrap' }}>{t.range||'—'}</td>
                        <td style={{ padding:'5px 6px' }}><div style={{ height:10, borderRadius:2, width:`${Math.max(2,t.count/mx*100)}%`, background:TIER_COLORS[i]||'#ccc' }}/></td>
                        <td style={{ padding:'5px 6px', textAlign:'right', fontVariantNumeric:'tabular-nums' }}>{formatNumber(t.count)}</td>
                        <td style={{ padding:'5px 6px', textAlign:'right', color:'#888', fontVariantNumeric:'tabular-nums' }}>{t.pctRev}%</td>
                      </tr>
                    )})}
                </tbody>
              </table>
            )
          })()}
        </Card>
      </div>

      {/* Daftar Customer — Individu / Group */}
      <div ref={tableRef} style={{ scrollMarginTop:170 }} />
      <Card style={{ padding:16 }}>
        <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:8, flexWrap:'wrap', gap:8 }}>
          <div>
            <div style={{ fontSize:13, fontWeight:600 }}>Daftar Customer {groupMode==='group'?'— Group':'— Individu'}</div>
            <div style={{ fontSize:10.5, color:'#aaa' }}>{groupMode==='group'?'Hanya group induk: revenue semua outlet di bawah satu group dijumlahkan. Klik nama group untuk melihat anggotanya.':'Per customer (kode customer). Klik nama untuk detail.'}</div>
          </div>
          <div style={{ display:'flex', gap:8, alignItems:'center', flexWrap:'wrap' }}>
          {exp && <span style={{ fontSize:11.5, color:'#888' }}>{exp}</span>}
          <button onClick={()=>exportCustomers('xlsx')} disabled={!!exp} title="Excel beberapa sheet: ringkasan (isi pop-up), revenue bulanan per SP, kategori × bulan"
            style={{ ...selStyle, fontWeight:600, opacity:exp?0.5:1 }}>↓ Excel lengkap</button>
          <button onClick={()=>exportCustomers('csv')} disabled={!!exp} title="Satu tabel ringkasan per customer"
            style={{ ...selStyle, opacity:exp?0.5:1 }}>↓ CSV ringkas</button>
          <div style={{ display:'flex', border:'1px solid #e8e8e8', borderRadius:8, overflow:'hidden' }}>
            {[['individu','Individu'],['group','Group']].map(([m,l])=>(
              <button key={m} onClick={()=>setGroupMode(m)} style={{
                padding:'6px 16px', fontSize:12.5, border:'none', cursor:'pointer', fontWeight:600,
                background: groupMode===m?'#d31137':'#fff', color: groupMode===m?'#fff':'#666' }}>{l}</button>
            ))}
          </div>
          </div>
        </div>
        {groupMode==='individu' && lifeSel && (
          <div style={{ display:'flex', alignItems:'center', gap:8, background:'#eef3fb', border:'1px solid #c7d6ee', borderRadius:8, padding:'6px 10px', marginBottom:10, fontSize:12 }}>
            <span>Lifecycle: customer <b style={{color:'#2c4f86'}}>{lifeSel.status}</b> per akhir <b>{lifeSel.label}</b></span>
            <button onClick={()=>setLifeSel(null)} style={{ marginLeft:'auto', border:'1px solid #b9c9e4', background:'#fff', borderRadius:6, padding:'2px 8px', cursor:'pointer', fontSize:11.5 }}>✕ Hapus filter</button>
          </div>
        )}
        {groupMode==='individu' && ritmeSel && (
          <div style={{ display:'flex', alignItems:'center', gap:8, background:'#fdecef', border:'1px solid #f5c2cd', borderRadius:8, padding:'6px 10px', marginBottom:10, fontSize:12 }}>
            <span>Menampilkan customer{ritmeSel.ritme?<> siklus <b>{ritmeSel.ritme}</b></>:''} yang <b style={{color:'#d31137'}}>{({telat:'perlu follow up (lewat siklus belinya)', hilang:'sudah >6 bulan tak beli', sesuai:'masih sesuai kebiasaan belinya', baru1x:'baru sekali beli'})[ritmeSel.kondisi]}</b></span>
            <button onClick={()=>setRitmeSel(null)} style={{ marginLeft:'auto', border:'1px solid #e5a3b0', background:'#fff', borderRadius:6, padding:'2px 8px', cursor:'pointer', fontSize:11.5 }}>✕ Hapus filter</button>
          </div>
        )}
        {groupMode==='individu' ? (
          <>
          {!list ? <Skeleton height={200}/> : !scopedList.length ? <div style={{ textAlign:'center', padding:'30px 0', color:'#888', fontSize:13 }}>Tidak ada customer sesuai filter.</div> : (
            <>
              <div style={{ overflowX:'auto' }}>
                <table style={{ width:'100%', borderCollapse:'collapse', fontSize:12 }}>
                  <thead><tr style={{ borderBottom:'2px solid #f0f0f0' }}>{['Nama','Status','Tier','Total Revenue','Avg/Bulan','Bills','Kategori Fav','Item Fav','Terakhir Beli'].map(h=><th key={h} style={{ padding:'6px 8px', textAlign:'left', color:'#888', fontSize:11, fontWeight:600, whiteSpace:'nowrap' }}>{h}</th>)}</tr></thead>
                  <tbody>
                    {scopedList.map((c,i)=>{ const rowBg=c.status==='Hilang'?'#f1f5f9':c.status==='Tidak Aktif'?'#fff8e1':'transparent'
                      return (
                      <tr key={i} style={{ background:rowBg, borderBottom:'1px solid #f5f5f5' }}>
                        <td onClick={()=>{ setDetail({loading:true}); getCustomerDetail(c.customer_code).then(d=>setDetail(d&&d.customer?{...d,customer:{...d.customer,kategori_favorit:c.kategori_favorit,item_favorit:c.item_favorit,item_favorit_desc:c.item_favorit_desc,sub_item_favorit:c.sub_item_favorit}}:d)).catch(()=>setDetail(null)) }}
                          style={{ padding:'6px 8px', fontWeight:600, maxWidth:150, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap', color:'#d31137', cursor:'pointer' }}>{c.customer_name}</td>
                        <td style={{ padding:'6px 8px' }}><StatusPill s={c.status}/></td>
                        <td style={{ padding:'6px 8px', fontSize:11 }}><span style={{ background:'#f1f5f9', color:'#475569', padding:'2px 6px', borderRadius:4 }}>{String(c.tier||'').split(' — ')[0]}</span></td>
                        <td style={{ padding:'6px 8px', whiteSpace:'nowrap' }}>{formatRupiahShort(c.total_revenue)}</td>
                        <td style={{ padding:'6px 8px', whiteSpace:'nowrap' }}>{formatRupiahShort(c.avg_spending_per_month_active)}</td>
                        <td style={{ padding:'6px 8px' }}>{c.jumlah_bills}</td>
                        <td style={{ padding:'6px 8px', fontSize:11, color:'#555', maxWidth:120, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>{c.kategori_favorit||'—'}</td>
                        <td style={{ padding:'6px 8px', fontSize:11, color:'#555', maxWidth:140, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }} title={c.item_favorit_desc||''}>{c.sub_item_favorit||c.item_favorit_desc||c.item_favorit||'—'}</td>
                        <td style={{ padding:'6px 8px', fontSize:11, color:'#666' }}>{c.last_order_date}</td>
                      </tr>
                    )})}
                  </tbody>
                </table>
              </div>
              <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginTop:12 }}>
                <span style={{ fontSize:12, color:'#888' }}>{list.total} customer</span>
                <div style={{ display:'flex', gap:8 }}>
                  <button onClick={()=>setPage(p=>Math.max(1,p-1))} disabled={page===1} style={{ ...selStyle, color:page===1?'#ccc':'#333' }}>← Prev</button>
                  <span style={{ padding:'5px 10px', fontSize:12, color:'#888' }}>Hal {page}</span>
                  <button onClick={()=>setPage(p=>p+1)} disabled={page*25>=(list.total||0)} style={selStyle}>Next →</button>
                </div>
              </div>
            </>
          )}
          </>
        ) : rankLoading ? <Skeleton height={280}/> : !groupRows.length ? (
          <div style={{color:'#888',fontSize:13,padding:'20px 0',textAlign:'center'}}>Tidak ada group sesuai filter.</div>
        ) : (<>
          <div style={{ display:'flex', gap:18, flexWrap:'wrap', margin:'6px 0 12px' }}>
            <MiniStat label='Jumlah group' value={`${groupRows.length} group`} />
            <MiniStat label='Top 5 group kuasai' value={`${groupStats.top5}%`} />
            <MiniStat label='Total revenue group' value={formatRupiahShort(groupStats.total)} />
            <MiniStat label='Porsi dari total' value={`${groupStats.shareAll}%`} />
          </div>
          <div style={{ overflowX:'auto' }}>
            <table style={{ width:'100%', borderCollapse:'collapse', fontSize:12 }}>
              <thead><tr style={{ borderBottom:'2px solid #f0f0f0' }}>
                {['#','Group','Salesperson','Outlet','Total Revenue','Share','YoY','Outlet tidak aktif'].map((h,i)=>
                  <th key={h} style={{ padding:'6px 8px', textAlign:i<=2?'left':'right', color:'#888', fontSize:11, fontWeight:600, whiteSpace:'nowrap' }}>{h}</th>)}
              </tr></thead>
              <tbody>
                {groupRows.slice((page-1)*25, page*25).map((e,i)=>(
                  <tr key={e.key} style={{ borderBottom:'1px solid #f5f5f5' }}>
                    <td style={{ padding:'6px 8px', color:'#bbb' }}>{(page-1)*25+i+1}</td>
                    <td style={{ padding:'6px 8px', fontWeight:600 }}>
                      <span onClick={()=>{ setGrpDetail({group:e.label,loading:true}); getGroupMembers(e.label).then(setGrpDetail).catch(()=>setGrpDetail(null)) }}
                        style={{ color:'#d31137', cursor:'pointer' }}>{e.label}</span>
                    </td>
                    <td style={{ padding:'6px 8px', color:'#666' }}>{e.salesperson||'—'}</td>
                    <td style={{ padding:'6px 8px', textAlign:'right' }}>{e.n_customers}</td>
                    <td style={{ padding:'6px 8px', textAlign:'right', fontWeight:600, whiteSpace:'nowrap' }}>{formatRupiahShort(e.revenue)}</td>
                    <td style={{ padding:'6px 8px', textAlign:'right', color:'#888' }}>{e.share}%</td>
                    <td style={{ padding:'6px 8px', textAlign:'right', color:(e.growth_yoy||0)>=0?'#15803d':'#d31137' }}>{e.growth_yoy==null?'—':`${e.growth_yoy>0?'+':''}${e.growth_yoy}%`}</td>
                    <td style={{ padding:'6px 8px', textAlign:'right', color:e.nonaktif?'#b45309':'#bbb' }}>{e.nonaktif||'—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginTop:12 }}>
            <span style={{ fontSize:12, color:'#888' }}>{groupRows.length} group</span>
            <div style={{ display:'flex', gap:8 }}>
              <button onClick={()=>setPage(p=>Math.max(1,p-1))} disabled={page===1} style={{ ...selStyle, color:page===1?'#ccc':'#333' }}>← Prev</button>
              <span style={{ padding:'5px 10px', fontSize:12, color:'#888' }}>Hal {page}</span>
              <button onClick={()=>setPage(p=>p+1)} disabled={page*25>=groupRows.length} style={selStyle}>Next →</button>
            </div>
          </div>
        </>)}
      </Card>

      {/* Drawer: anggota & salesperson per Group (head) */}
      {grpDetail && (
        <div onClick={()=>setGrpDetail(null)} style={{ position:'fixed', inset:0, background:'rgba(0,0,0,0.25)', zIndex:300 }}>
          <div onClick={e=>e.stopPropagation()} style={{ position:'absolute', top:0, right:0, bottom:0, width:460, maxWidth:'92vw', background:'#fff', boxShadow:'-4px 0 20px rgba(0,0,0,0.15)', padding:20, overflowY:'auto' }}>
            <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:4 }}>
              <div style={{ fontSize:15, fontWeight:700 }}>Group: {grpDetail.group}</div>
              <button onClick={()=>setGrpDetail(null)} style={{ border:'none', background:'none', fontSize:18, cursor:'pointer', color:'#999' }}>✕</button>
            </div>
            {grpDetail.loading ? <Skeleton height={200}/> : !grpDetail.members?.length ? <div style={{color:'#888'}}>Tidak ada anggota.</div> : (()=>{
              const sps=[...new Set(grpDetail.members.map(m=>m.salesperson).filter(Boolean))]
              return (<>
                <div style={{ fontSize:11.5, color:'#888', marginBottom:12 }}>{grpDetail.members.length} customer · {sps.length} salesperson berbeda: {sps.join(', ')||'—'}</div>
                <table style={{ width:'100%', borderCollapse:'collapse', fontSize:12 }}>
                  <thead><tr style={{ borderBottom:'2px solid #f0f0f0' }}>{['Customer','Kode C','Salesperson','Revenue'].map((h,i)=><th key={h} style={{ padding:'6px 7px', textAlign:i>=3?'right':'left', color:'#888', fontSize:10.5 }}>{h}</th>)}</tr></thead>
                  <tbody>
                    {grpDetail.members.map((m,i)=>(
                      <tr key={i} style={{ borderBottom:'1px solid #f6f6f6' }}>
                        <td style={{ padding:'5px 7px', fontWeight:500 }}>{m.customer_name}</td>
                        <td style={{ padding:'5px 7px', color:'#666' }}>{m.kode_c||'—'}</td>
                        <td style={{ padding:'5px 7px', color:'#666' }}>{m.salesperson||'—'}</td>
                        <td style={{ padding:'5px 7px', textAlign:'right', fontWeight:600 }}>{formatRupiahShort(m.revenue)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>)
            })()}
          </div>
        </div>
      )}

      {/* Baris 2 — Lifecycle Flow: potret status customer per bulan */}
      <Card style={{ padding:16 }}>
        <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:8, gap:8, flexWrap:'wrap' }}>
          <div><div style={{ fontSize:13, fontWeight:600 }}>Customer Lifecycle Flow</div>
            <div style={{ fontSize:10.5, color:'#aaa' }}>Potret status seluruh customer di tiap akhir bulan (jendela tetap, beda dgn Follow Up yang per siklus customer) · New = beli pertama kali bulan itu · Aktif = beli dalam 3 bln terakhir · Tidak Aktif = terakhir beli 3–5 bln lalu · Hilang = ≥6 bln. <b style={{color:'#888'}}>Klik segmen</b> untuk melihat nilai & menyaring Daftar Customer.</div></div>
          <div style={{ display:'flex', border:'1px solid #e8e8e8', borderRadius:8, overflow:'hidden' }}>
            {[['count','Jumlah'],['pct','Proporsi %']].map(([m,l])=>(
              <button key={m} onClick={()=>setLifeMode(m)} style={{ padding:'5px 12px', fontSize:12, border:'none', cursor:'pointer', fontWeight:600,
                background: lifeMode===m?'#d31137':'#fff', color: lifeMode===m?'#fff':'#666' }}>{l}</button>))}
          </div>
        </div>
        {heavyLoading ? <Skeleton height={240}/> : !life?.length ? <div style={{height:240,display:'flex',alignItems:'center',justifyContent:'center',color:'#888',fontSize:13}}>Tidak ada data untuk filter ini</div> : (()=>{
          const KEYS = [['New','#4a6fa5'],['Aktif','#22c55e'],['Tidak Aktif','#f59e0b'],['Hilang','#d31137']]
          const data = life.map(m => {
            const t = m.total || 1, o = { label:m.label, tahun:m.tahun, bulan:m.bulan, total:m.total, revenue:m.revenue, awal:(m.riwayat_bulan??99) < 6,
              _v: { 'New': m.rev_new, 'Aktif': m.rev_aktif, 'Tidak Aktif': m.val_tidak_aktif, 'Hilang': m.val_hilang } }
            KEYS.forEach(([k]) => { o[k] = lifeMode==='pct' ? Math.round((m[k]||0)/t*1000)/10 : (m[k]||0); o['_'+k] = m[k]||0 })
            return o
          })
          const Tip = ({ active, payload }) => {
            if (!active || !payload?.length) return null
            const d = payload[0].payload
            return (
              <div style={{ background:'#1a1a1a', color:'#fff', borderRadius:8, padding:'8px 11px', fontSize:11.5, minWidth:190 }}>
                <div style={{ fontWeight:700, marginBottom:4 }}>{d.label}</div>
                {[...KEYS].reverse().map(([k,c])=>(
                  <div key={k} style={{ display:'flex', justifyContent:'space-between', gap:12 }}>
                    <span><span style={{ display:'inline-block', width:8, height:8, borderRadius:2, background:c, marginRight:6 }}/>{k}</span>
                    <span>{formatNumber(d['_'+k])} · {Math.round(d['_'+k]/(d.total||1)*1000)/10}%{d._v?.[k]!=null && <span style={{color:'#bbb'}}> · {formatRupiahShort(d._v[k])}{k==='Tidak Aktif'||k==='Hilang'?'/bln':''}</span>}</span>
                  </div>))}
                <div style={{ borderTop:'1px solid #444', marginTop:5, paddingTop:4, color:'#bbb' }}>Total {formatNumber(d.total)} customer · revenue {formatRupiahShort(d.revenue)}</div>
                <div style={{ color:'#999', fontSize:10, marginTop:2 }}>Rp New/Aktif = revenue bulan itu · Rp Tidak Aktif/Hilang = Σ rata-rata belanja per bulan aktif. Klik segmen untuk detail.</div>
                {d.awal && <div style={{ color:'#f5c26b', marginTop:3, fontSize:10.5 }}>Data baru mulai 2025: New masih tinggi & Hilang belum bisa muncul.</div>}
              </div>
            )
          }
          const selRow = lifeSel ? life.find(m => m.tahun===lifeSel.tahun && m.bulan===lifeSel.bulan) : null
          const isSel = (d, k) => lifeSel && d.tahun===lifeSel.tahun && d.bulan===lifeSel.bulan && lifeSel.status===k
          return (<>
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={data}>
                <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" vertical={false}/>
                <XAxis dataKey="label" tick={{fontSize:10,fill:'#888'}}/>
                <YAxis tick={{fontSize:10,fill:'#888'}} width={40} domain={lifeMode==='pct'?[0,100]:undefined} tickFormatter={lifeMode==='pct'?(v)=>`${v}%`:(v)=>formatNumber(v)}/>
                <Tooltip content={<Tip/>} cursor={{fill:'rgba(0,0,0,0.04)'}}/>
                <Legend wrapperStyle={{fontSize:11}}/>
                {KEYS.map(([k,c])=>(
                  <Bar key={k} dataKey={k} stackId="a" fill={c} cursor="pointer" onClick={(d)=>pickLife(d?.payload||d, k)}>
                    {data.map((d,i)=><Cell key={i} fill={c} fillOpacity={!lifeSel ? 1 : isSel(d,k) ? 1 : 0.28}
                      stroke={isSel(d,k)?'#1a1a1a':'none'} strokeWidth={isSel(d,k)?2:0}/>)}
                  </Bar>))}
              </BarChart>
            </ResponsiveContainer>
            {lifeSel && selRow && (()=>{
              const st = lifeSel.status, n = selRow[st]||0
              const isRev = st==='New' || st==='Aktif'
              const v = { 'New': selRow.rev_new, 'Aktif': selRow.rev_aktif, 'Tidak Aktif': selRow.val_tidak_aktif, 'Hilang': selRow.val_hilang }[st] || 0
              const col = Object.fromEntries(KEYS)[st]
              const vLabel = { 'New':'Revenue bulan itu dari customer baru', 'Aktif':'Revenue bulan itu', 'Tidak Aktif':'Value at Risk / bulan', 'Hilang':'Value Lost / bulan' }[st]
              const vNote = isRev ? `${selRow.revenue?Math.round(v/selRow.revenue*1000)/10:0}% dari revenue ${lifeSel.label}` : 'Σ rata-rata belanja per bulan aktif (s.d. bulan ini)'
              const box = { background:'#fafafa', border:'1px solid #eee', borderRadius:8, padding:'8px 12px', minWidth:150 }
              return (
                <div style={{ display:'flex', gap:10, alignItems:'stretch', flexWrap:'wrap', marginTop:8, paddingTop:10, borderTop:'1px dashed #eee' }}>
                  <div style={{ ...box, borderLeft:`4px solid ${col}` }}>
                    <div style={{ fontSize:10.5, color:'#888' }}>Dipilih</div>
                    <div style={{ fontSize:13.5, fontWeight:700 }}>{st} · {lifeSel.label}</div>
                  </div>
                  <div style={box}><div style={{ fontSize:10.5, color:'#888' }}>Jumlah customer</div>
                    <div style={{ fontSize:15, fontWeight:700 }}>{formatNumber(n)}</div>
                    <div style={{ fontSize:10.5, color:'#aaa' }}>{Math.round(n/(selRow.total||1)*1000)/10}% dari {formatNumber(selRow.total)}</div></div>
                  <div style={box}><div style={{ fontSize:10.5, color:'#888' }}>{vLabel}</div>
                    <div style={{ fontSize:15, fontWeight:700, color: isRev ? '#15803d' : '#d31137' }}>{formatRupiahShort(v)}</div>
                    <div style={{ fontSize:10.5, color:'#aaa' }}>{vNote}</div></div>
                  <div style={box}><div style={{ fontSize:10.5, color:'#888' }}>{isRev ? 'Rata-rata per customer' : 'Rata-rata per customer / bulan'}</div>
                    <div style={{ fontSize:15, fontWeight:700 }}>{formatRupiahShort(n ? v/n : 0)}</div></div>
                  <div style={{ display:'flex', flexDirection:'column', justifyContent:'center', gap:6, marginLeft:'auto' }}>
                    <button onClick={()=>tableRef.current?.scrollIntoView({ behavior:'smooth', block:'start' })} style={{ border:'1px solid #d31137', color:'#d31137', background:'#fff', borderRadius:6, padding:'5px 10px', fontSize:12, fontWeight:600, cursor:'pointer' }}>Lihat daftar customer ↓</button>
                    <button onClick={()=>setLifeSel(null)} style={{ border:'1px solid #ddd', color:'#666', background:'#fff', borderRadius:6, padding:'4px 10px', fontSize:11.5, cursor:'pointer' }}>✕ Batalkan pilihan</button>
                  </div>
                </div>
              )
            })()}
          </>)
        })()}
      </Card>

      {/* Customer Pareto + Customer Retention & List Follow Up — panel aksi */}
      <div style={{ display:'grid', gridTemplateColumns:'minmax(0,1fr) minmax(0,1fr)', gap:12, alignItems:'stretch' }}>
        <Card style={{ padding:16 }}>
          <div style={{ fontSize:13, fontWeight:600 }}>Customer Pareto</div>
          {actLoading ? <Skeleton height={300}/> : !act?.key_customers?.length ? <div style={{color:'#888',fontSize:13,padding:'20px 0'}}>Tidak ada data untuk filter ini</div> : (<>
            <div style={{ fontSize:12.5, color:'#333', margin:'6px 0 2px', lineHeight:1.45 }}>
              Top {act.key_customers.length} customer = <b style={{color:'#d31137'}}>{act.top_share}%</b> revenue {act.years.join(', ')}.{' '}
              {act.n_risk_key>0
                ? <>Sebanyak <b style={{color:'#d31137'}}>{act.n_risk_key}</b> di antaranya berisiko (±{formatRupiahShort(act.risk_key_avg_bulan)}/bulan).</>
                : <span style={{color:'#15803d'}}>Semuanya dalam kondisi aman.</span>}
            </div>
            <div style={{ fontSize:11, color:'#888', marginBottom:10 }}>{formatNumber(act.pareto80.n)} customer ({act.pareto80.pct_customer}% dari yang bertransaksi) menyumbang 80% revenue. <b style={{color:'#555'}}>Aksi:</b> kunjungi & jaga yang bertanda merah.{act.data_cutoff && <> · Siklus Beli = biasanya beli tiap berapa hari (median jeda antar hari beli) · Terakhir Beli dihitung dari data per <b style={{color:'#555'}}>{fmtTgl(act.data_cutoff)}</b>; lebih lama dari siklusnya = <b style={{color:'#b45309'}}>Follow Up</b>.</>}</div>
            <div style={{ overflowX:'auto' }}>
              <table style={{ width:'100%', borderCollapse:'collapse', fontSize:11.5 }}>
                <thead><tr style={{ color:'#888', fontSize:10.5, borderBottom:'2px solid #f0f0f0' }}>
                  {['#','Customer','Salesperson','Revenue','Share','YoY','Siklus Beli','Terakhir Beli'].map((h,i)=><th key={h} style={{ padding:'5px 6px', textAlign:i<=2?'left':'right', fontWeight:600, whiteSpace:'nowrap' }}>{h}</th>)}
                </tr></thead>
                <tbody>
                  {act.key_customers.map((k,i)=>(
                    <tr key={k.customer_code} style={{ borderBottom:'1px solid #f5f5f5', background:k.risiko?'#fff5f7':'transparent' }}>
                      <td style={{ padding:'5px 6px', color:'#bbb' }}>{i+1}</td>
                      <td style={{ padding:'5px 6px', maxWidth:170, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }} title={k.alasan.length?`Berisiko: ${k.alasan.join(', ')}`:'Aman'}>
                        <span style={{ display:'inline-block', width:7, height:7, borderRadius:'50%', background:k.risiko?'#d31137':'#22c55e', marginRight:6 }}/>
                        <span onClick={()=>openCustomer(k.customer_code)} style={{ color:'#d31137', cursor:'pointer', fontWeight:600 }}>{k.customer_name}</span>
                        {k.risiko && <div style={{ fontSize:10, color:'#d31137', marginLeft:13 }}>{k.alasan.join(' · ')}</div>}
                      </td>
                      <td style={{ padding:'5px 6px', color:'#666', whiteSpace:'nowrap' }}>{k.salesperson||'—'}</td>
                      <td style={{ padding:'5px 6px', textAlign:'right', fontWeight:600, whiteSpace:'nowrap' }}>{formatRupiahShort(k.revenue)}</td>
                      <td style={{ padding:'5px 6px', textAlign:'right', color:'#888' }}>{k.share}%</td>
                      <td style={{ padding:'5px 6px', textAlign:'right', color:k.yoy==null?'#bbb':k.yoy>=0?'#15803d':'#d31137', whiteSpace:'nowrap' }}>{k.yoy==null?'—':`${k.yoy>0?'▲':'▼'}${Math.abs(k.yoy)}%`}</td>
                      <td style={{ padding:'5px 6px', textAlign:'right', color:'#666', whiteSpace:'nowrap' }} title="Biasanya beli tiap berapa hari (median jeda antar hari beli)">{k.interval?`tiap ${Math.round(k.interval)} hr`:<span style={{color:'#bbb'}}>baru 1×</span>}</td>
                      <td style={{ padding:'5px 6px', textAlign:'right', whiteSpace:'nowrap', fontWeight:k.kondisi==='followup'?600:400, color:k.kondisi==='followup'?'#b45309':k.kondisi==='hilang'?'#999':'#666' }}>
                        {k.days_since==null?'—':`${k.days_since} hr lalu`}
                        {k.kondisi==='followup' && <div style={{ fontSize:9.5, fontWeight:700, color:'#b45309' }}>Follow Up</div>}
                        {k.kondisi==='hilang' && <div style={{ fontSize:9.5, color:'#999' }}>Hilang</div>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>)}
        </Card>

        <Card style={{ padding:16, display:'flex', flexDirection:'column', contain:'size', minHeight:420 }}>
          <div style={{ fontSize:13, fontWeight:600 }}>Customer Retention & List Follow Up</div>
          {actLoading ? <Skeleton height={300}/> : !act?.kondisi ? <div style={{color:'#888',fontSize:13,padding:'20px 0'}}>Tidak ada data untuk filter ini</div> : (()=>{
            const K = [
              ['sesuai','Sesuai siklus','#d9d4d1','#555'],
              ['telat','Follow Up','#d31137','#fff'],
              ['baru1x','Baru 1× beli','#4a6fa5','#fff'],
              ['hilang','Hilang >6 bln','#6b6461','#fff'],
            ]
            const tot = K.reduce((a,[k])=>a+(act.kondisi[k]||0),0) || 1
            const ritmeTxt = (iv) => !iv ? '—' : iv<=7 ? `tiap ${Math.round(iv)} hari` : iv<=60 ? `tiap ${Math.round(iv)} hari` : `tiap ±${Math.round(iv/30)} bulan`
            return (<>
              <div style={{ fontSize:12.5, color:'#333', margin:'6px 0 2px', lineHeight:1.45 }}>
                {act.n_telat>0
                  ? <><b style={{color:'#d31137'}}>{formatNumber(act.n_telat)}</b> customer perlu follow up (sudah lewat siklus belinya) · ±<b>{formatRupiahShort(act.risk_telat)}</b>/bulan berisiko.</>
                  : <span style={{color:'#15803d'}}>Tidak ada customer yang perlu follow up.</span>}
              </div>
              <div style={{ fontSize:11, color:'#888', marginBottom:10 }}>Follow Up = terakhir beli sudah melewati siklus belinya (median jeda antar hari beli), belum &gt;180 hari.{act.data_cutoff && <> Data per <b style={{color:'#555'}}>{fmtTgl(act.data_cutoff)}</b>.</>} Klik segmen untuk menampilkan customer-nya di tabel.</div>
              {/* bar ringkas, segmen bisa diklik */}
              <div style={{ display:'flex', height:30, borderRadius:7, overflow:'hidden', border:'1px solid #eee' }}>
                {K.map(([k,l,bg,fg])=>{ const n=act.kondisi[k]||0; if(!n) return null; const on=ritmeSel?.kondisi===k && !ritmeSel?.ritme
                  return <button key={k} onClick={()=>pickRitme(null,k)} title={`${l}: ${formatNumber(n)} customer — klik untuk lihat daftarnya`}
                    style={{ width:`${n/tot*100}%`, minWidth:n?28:0, background:bg, color:fg, border:'none', cursor:'pointer', font:'inherit', fontSize:11, fontWeight:700,
                      outline:on?'3px solid #1a1a1a':'none', outlineOffset:-3, whiteSpace:'nowrap', overflow:'hidden' }}>{n/tot>0.07?formatNumber(n):''}</button> })}
              </div>
              <div style={{ display:'flex', flexWrap:'wrap', gap:'4px 14px', margin:'8px 0 12px', fontSize:11, color:'#555' }}>
                {K.map(([k,l,bg])=>(
                  <button key={k} onClick={()=>pickRitme(null,k)} style={{ display:'flex', alignItems:'center', gap:5, border:'none', background:'none', padding:0, cursor:'pointer', font:'inherit', fontSize:11, color:'#555' }}>
                    <span style={{ width:10, height:10, borderRadius:2, background:bg }}/>{l} <b>{formatNumber(act.kondisi[k]||0)}</b>
                    {k==='baru1x' && act.baru_3bln>0 && <span style={{color:'#4a6fa5'}}>({formatNumber(act.baru_3bln)} dlm 3 bln: dorong order ke-2)</span>}
                  </button>))}
              </div>
              {/* daftar kerja */}
              <div style={{ display:'flex', justifyContent:'space-between', alignItems:'baseline', marginBottom:6 }}>
                <div style={{ fontSize:12, fontWeight:600 }}>List Follow Up</div>
                {act.n_telat_list>0 && <button onClick={()=>pickRitme(null,'telat')} style={{ border:'none', background:'none', color:'#d31137', cursor:'pointer', fontSize:11.5, fontWeight:600 }}>Lihat semua {formatNumber(act.n_telat_list)} →</button>}
              </div>
              {!act.telat_top.length ? <div style={{ color:'#888', fontSize:12, padding:'10px 0' }}>Tidak ada customer yang perlu follow up.</div> : (
                <div style={{ overflow:'auto', flex:1, minHeight:0 }}>
                  <table style={{ width:'100%', borderCollapse:'collapse', fontSize:11.5 }}>
                    <thead><tr style={{ color:'#888', fontSize:10.5, borderBottom:'2px solid #f0f0f0', position:'sticky', top:0, background:'#fff' }}>
                      {['Customer','Salesperson','Siklus Beli','Terakhir Beli','Risiko/bln'].map((h,i)=><th key={h} style={{ padding:'5px 6px', textAlign:i<=1?'left':'right', fontWeight:600, whiteSpace:'nowrap' }}>{h}</th>)}
                    </tr></thead>
                    <tbody>
                      {act.telat_top.map(t=>(
                        <tr key={t.customer_code} style={{ borderBottom:'1px solid #f5f5f5' }}>
                          <td style={{ padding:'5px 6px', maxWidth:160, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>
                            <span onClick={()=>openCustomer(t.customer_code)} style={{ color:'#d31137', cursor:'pointer', fontWeight:600 }}>{t.customer_name}</span></td>
                          <td style={{ padding:'5px 6px', color:'#666', whiteSpace:'nowrap' }}>{t.salesperson||'—'}</td>
                          <td style={{ padding:'5px 6px', textAlign:'right', color:'#666', whiteSpace:'nowrap' }}>{ritmeTxt(t.interval)}</td>
                          <td style={{ padding:'5px 6px', textAlign:'right', fontWeight:600, color:'#d31137', whiteSpace:'nowrap' }}>{t.days_since} hr lalu</td>
                          <td style={{ padding:'5px 6px', textAlign:'right', whiteSpace:'nowrap' }}>{formatRupiahShort(t.avg_bulan)}</td>
                        </tr>))}
                    </tbody>
                  </table>
                </div>
              )}
            </>)
          })()}
        </Card>
      </div>

      {/* Matriks revenue kategori x bulan — semua customer sesuai filter */}
      <Card style={{ padding:16 }}>
        <div style={{ display:'flex', justifyContent:'space-between', alignItems:'flex-start', gap:10, flexWrap:'wrap', marginBottom:6 }}>
          <div style={{ minWidth:0 }}>
            <div style={{ fontSize:13, fontWeight:600 }}>Revenue per kategori × bulan — semua customer</div>
            <div style={{ fontSize:10.5, color:'#aaa' }}>Baris = kategori (urut total) · kolom = bulan · warna makin pekat = nominal makin besar. Ikut filter global, kartu status, tier & pencarian.</div>
          </div>
          <div style={{ display:'flex', gap:8, alignItems:'center', flexWrap:'wrap' }}>
            <label style={{ display:'flex', alignItems:'center', gap:5, fontSize:12, color:'#555', cursor:'pointer' }}>
              <input type="checkbox" checked={coreOnly} onChange={e=>setCoreOnly(e.target.checked)} /> Hanya produk inti
            </label>
            {!(g?.years?.length === 1) && (
              <select value={matYear||''} onChange={e=>setCatYear(Number(e.target.value))} style={selStyle}>
                {(cmx?.years_available||[]).map(y=><option key={y} value={y}>{y}</option>)}
              </select>
            )}
            {cmx?.matrix?.length>0 && <button onClick={()=>{
              const rows = cmx.matrix.map(r => ({ Kategori:r.kategori, ...Object.fromEntries(C_MONTHS.map((mo,i)=>[mo, r.months[i]])), Total:r.total }))
              const cols = Object.keys(rows[0])
              const csv = [cols.join(','), ...rows.map(r=>cols.map(k=>`"${r[k]??''}"`).join(','))].join('\n')
              const url = URL.createObjectURL(new Blob([csv], {type:'text/csv'}))
              const a = document.createElement('a'); a.href=url; a.download=`kategori_x_bulan_${cmx.year}.csv`; a.click(); URL.revokeObjectURL(url)
            }} style={{ ...selStyle, fontWeight:600 }}>↓ CSV</button>}
          </div>
        </div>
        {/* keterangan filter aktif */}
        <div style={{ display:'flex', flexWrap:'wrap', gap:6, alignItems:'center', margin:'4px 0 10px', fontSize:11 }}>
          <span style={{ color:'#888' }}>Filter aktif:</span>
          {[
            `Tahun ${cmx?.year ?? matYear ?? '—'}`,
            ...(g?.channels?.length ? [`Channel ${g.channels.join(', ')}`] : []),
            ...(status && status!=='all' ? [`Status ${status}`] : []),
            ...(tier && tier!=='all' ? [String(tier).split(' — ')[0]] : []),
            ...(search ? [`Cari "${search}"`] : []),
            ...(spSel ? [`SP ${spSel}`] : spvSel ? [spvSel] : holders ? [user?.scope==='self' ? 'Customer saya' : 'Customer tim saya'] : []),
            ...(coreOnly ? ['Produk inti'] : []),
          ].map((t,i)=><span key={i} style={{ background:'#f4f4f5', color:'#444', borderRadius:10, padding:'2px 8px' }}>{t}</span>)}
          {cmx && <span style={{ color:'#888', marginLeft:4 }}>· {formatNumber(cmx.n_customers_beli)} customer bertransaksi dari {formatNumber(cmx.n_customers_filter)} yang lolos filter</span>}
        </div>
        {cmxLoading ? <Skeleton height={300}/> : <CategoryMatrix matrix={cmx?.matrix} monthTotals={cmx?.month_totals} dimMonths={g?.months} />}
      </Card>

      {/* Customer Detail Drawer */}
      {detail && <CustomerDrawer detail={detail} onClose={()=>setDetail(null)} />}
    </div>
  )
}

const C_MONTHS = ['Jan','Feb','Mar','Apr','Mei','Jun','Jul','Agu','Sep','Okt','Nov','Des']
function fmtTgl(iso){ if(!iso) return ''; const [y,m,d]=String(iso).slice(0,10).split('-'); return `${Number(d)} ${C_MONTHS[Number(m)-1]} ${y}` }

// Matriks kategori x bulan (dipakai panel utama). dimMonths = bulan terpilih di filter global (string '1'..'12').
function CategoryMatrix({ matrix, monthTotals, dimMonths }) {
  if (!matrix?.length) return <div style={{ color:'#999', fontSize:12, padding:'24px 0', textAlign:'center' }}>Tidak ada data untuk filter ini.</div>
  const sel = new Set((dimMonths||[]).map(Number))
  const faded = (mi) => sel.size > 0 && !sel.has(mi+1)
  const maxCell = Math.max(1, ...matrix.flatMap(r => r.months))
  const th = { position:'sticky', top:0, zIndex:2, background:'#f4f4f5', padding:'7px 8px', fontSize:10.5, fontWeight:700, color:'#666', textAlign:'right', whiteSpace:'nowrap' }
  const nameCol = { position:'sticky', left:0, zIndex:1, background:'#fff', padding:'6px 10px', fontSize:11.5, whiteSpace:'nowrap', maxWidth:220, overflow:'hidden', textOverflow:'ellipsis', borderRight:'1px solid #eee' }
  const cell = { padding:'6px 8px', fontSize:11.5, textAlign:'right', fontVariantNumeric:'tabular-nums', whiteSpace:'nowrap' }
  const grand = (monthTotals||[]).reduce((a,b)=>a+b,0)
  return (
    <div style={{ overflow:'auto', maxHeight:520, border:'1px solid #eee', borderRadius:10 }}>
      <table style={{ borderCollapse:'separate', borderSpacing:0, width:'100%' }}>
        <thead><tr>
          <th style={{ ...th, left:0, zIndex:3, textAlign:'left' }}>Kategori</th>
          {C_MONTHS.map((mo,i)=><th key={i} style={{ ...th, opacity:faded(i)?0.35:1 }}>{mo}</th>)}
          <th style={{ ...th, color:'#d31137' }}>Total</th>
        </tr></thead>
        <tbody>
          {matrix.map((r,ri)=>(
            <tr key={ri}>
              <td style={{ ...nameCol, borderTop:'1px solid #f5f5f5' }} title={r.kategori}>{r.kategori}</td>
              {r.months.map((v,mi)=>{
                const a = v>0 ? 0.06 + 0.5*(v/maxCell) : 0
                return <td key={mi} title={v>0?formatRupiah(v):'0'} style={{ ...cell, borderTop:'1px solid #f5f5f5', opacity:faded(mi)?0.3:1,
                  background: v>0?`rgba(211,17,55,${a})`:'transparent', color: v>0?'#222':'#ddd' }}>{v>0?formatRupiahShort(v):'–'}</td>
              })}
              <td style={{ ...cell, borderTop:'1px solid #f5f5f5', fontWeight:700, background:'#fafafa' }} title={formatRupiah(r.total)}>{formatRupiahShort(r.total)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot><tr>
          <td style={{ position:'sticky', left:0, bottom:0, zIndex:3, background:'#1a1a1a', color:'#fff', padding:'7px 10px', fontSize:11, fontWeight:700 }}>Total / bulan</td>
          {(monthTotals||[]).map((v,i)=>(
            <td key={i} title={formatRupiah(v)} style={{ position:'sticky', bottom:0, background:'#1a1a1a', color:'#fff', padding:'7px 8px', fontSize:11, fontWeight:600, textAlign:'right', fontVariantNumeric:'tabular-nums', whiteSpace:'nowrap', opacity:faded(i)?0.45:1 }}>{v>0?formatRupiahShort(v):'–'}</td>
          ))}
          <td title={formatRupiah(grand)} style={{ position:'sticky', bottom:0, background:'#d31137', color:'#fff', padding:'7px 8px', fontSize:11, fontWeight:700, textAlign:'right', whiteSpace:'nowrap' }}>{formatRupiahShort(grand)}</td>
        </tr></tfoot>
      </table>
    </div>
  )
}

function CustomerDrawer({ detail, onClose }) {
  const c = detail?.customer
  const [year, setYear] = useState(null)
  const [m, setM] = useState(null)
  const [mloading, setMloading] = useState(true)
  useEffect(() => {
    if (!c?.customer_code) return
    setMloading(true)
    const y = year || new Date().getFullYear()
    getCustomerMonths(c.customer_code, y).then(r => { setM(r); if (!year) setYear(r.year) })
      .catch(() => setM(null)).finally(() => setMloading(false))
  }, [c?.customer_code, year])

  const colorMap = m?.timeline ? spColorMap([...new Set(m.timeline.map(t => t.salesperson))]) : {}
  const spLegend = m?.timeline ? [...new Set(m.timeline.map(t => t.salesperson))] : []

  const BarTip = ({ active, payload }) => {
    if (!active || !payload?.length) return null
    const p = payload[0].payload
    return (
      <div style={{ background:'#1a1a1a', color:'#fff', borderRadius:8, padding:'8px 11px', fontSize:11.5 }}>
        <div style={{ fontWeight:700, marginBottom:2 }}>{p.label}</div>
        <div>Revenue: <b>{formatRupiah(p.revenue)}</b></div>
        <div style={{ display:'flex', alignItems:'center', gap:6, marginTop:2 }}>
          <span style={{ width:9, height:9, borderRadius:2, background:colorMap[p.salesperson]||SP_GREY }} />
          <span>{p.salesperson}</span>
        </div>
      </div>
    )
  }

  const Matrix = () => {
    if (!m?.matrix?.length) return <div style={{ color:'#999', fontSize:12, padding:'24px 0', textAlign:'center' }}>Tidak ada data kategori untuk tahun ini.</div>
    const maxCell = Math.max(1, ...m.matrix.flatMap(r => r.months))
    const th = { position:'sticky', top:0, zIndex:2, background:'#f4f4f5', padding:'7px 8px', fontSize:10.5, fontWeight:700, color:'#666', textAlign:'right', whiteSpace:'nowrap' }
    const nameCol = { position:'sticky', left:0, zIndex:1, background:'#fff', padding:'6px 10px', fontSize:11.5, whiteSpace:'nowrap', maxWidth:190, overflow:'hidden', textOverflow:'ellipsis', borderRight:'1px solid #eee' }
    const cell = { padding:'6px 8px', fontSize:11.5, textAlign:'right', fontVariantNumeric:'tabular-nums', whiteSpace:'nowrap' }
    return (
      <div style={{ overflow:'auto', maxHeight:'68vh', border:'1px solid #eee', borderRadius:10 }}>
        <table style={{ borderCollapse:'separate', borderSpacing:0, width:'100%' }}>
          <thead><tr>
            <th style={{ ...th, left:0, zIndex:3, textAlign:'left' }}>Kategori</th>
            {C_MONTHS.map((mo,i)=><th key={i} style={th}>{mo}</th>)}
            <th style={{ ...th, color:'#d31137' }}>Total</th>
          </tr></thead>
          <tbody>
            {m.matrix.map((r,ri)=>(
              <tr key={ri} style={{ borderTop:'1px solid #f5f5f5' }}>
                <td style={nameCol} title={r.kategori}>{r.kategori}</td>
                {r.months.map((v,mi)=>{
                  const a = v>0 ? 0.06 + 0.5*(v/maxCell) : 0
                  return <td key={mi} style={{ ...cell, background: v>0?`rgba(211,17,55,${a})`:'transparent', color: v>0?'#222':'#ddd' }} title={v>0?formatRupiah(v):'0'}>{v>0?formatRupiahShort(v):'–'}</td>
                })}
                <td style={{ ...cell, fontWeight:700, background:'#fafafa' }} title={formatRupiah(r.total)}>{formatRupiahShort(r.total)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot><tr>
            <td style={{ position:'sticky', left:0, bottom:0, zIndex:3, background:'#1a1a1a', color:'#fff', padding:'7px 10px', fontSize:11, fontWeight:700 }}>Total / bulan</td>
            {(m.month_totals||[]).map((v,i)=>(
              <td key={i} style={{ position:'sticky', bottom:0, background:'#1a1a1a', color:'#fff', padding:'7px 8px', fontSize:11, fontWeight:600, textAlign:'right', fontVariantNumeric:'tabular-nums', whiteSpace:'nowrap' }} title={formatRupiah(v)}>{v>0?formatRupiahShort(v):'–'}</td>
            ))}
            <td style={{ position:'sticky', bottom:0, background:'#d31137', color:'#fff', padding:'7px 8px', fontSize:11, fontWeight:700, textAlign:'right', whiteSpace:'nowrap' }} title={formatRupiah((m.month_totals||[]).reduce((a,b)=>a+b,0))}>{formatRupiahShort((m.month_totals||[]).reduce((a,b)=>a+b,0))}</td>
          </tr></tfoot>
        </table>
      </div>
    )
  }

  const exportMatrix = () => {
    if (!m?.matrix?.length) return
    const rows = m.matrix.map(r => ({ Kategori:r.kategori, ...Object.fromEntries(C_MONTHS.map((mo,i)=>[mo, r.months[i]])), Total:r.total }))
    const cols = Object.keys(rows[0])
    const csv = [cols.join(','), ...rows.map(r=>cols.map(k=>`"${r[k]??''}"`).join(','))].join('\n')
    const url = URL.createObjectURL(new Blob([csv], {type:'text/csv'}))
    const a = document.createElement('a'); a.href=url; a.download=`kategori_${c.customer_code}_${year}.csv`; a.click(); URL.revokeObjectURL(url)
  }

  return (
    <div onClick={onClose} style={{ position:'fixed', inset:0, background:'rgba(0,0,0,0.3)', zIndex:300 }}>
      <div onClick={e=>e.stopPropagation()} style={{ position:'absolute', top:0, right:0, bottom:0, width:'min(1120px, 96vw)', background:'#fff', boxShadow:'-4px 0 24px rgba(0,0,0,0.18)', padding:20, overflowY:'auto' }}>
        <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:14 }}>
          <div style={{ fontSize:15, fontWeight:700 }}>Detail Customer</div>
          <button onClick={onClose} style={{ border:'none', background:'none', fontSize:18, cursor:'pointer', color:'#999' }}>✕</button>
        </div>
        {detail.loading ? <Skeleton height={200}/> : !c ? <div style={{color:'#888'}}>Data tidak ditemukan.</div> : (
          <div style={{ display:'flex', gap:20, flexWrap:'wrap', alignItems:'flex-start' }}>
            {/* KIRI — matriks kategori × bulan */}
            <div style={{ flex:'1 1 540px', minWidth:0 }}>
              <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:4, gap:10 }}>
                <div style={{ fontSize:14, fontWeight:700 }}>Revenue per kategori × bulan</div>
                <div style={{ display:'flex', gap:8, alignItems:'center' }}>
                  <select value={year||''} onChange={e=>setYear(Number(e.target.value))} style={{ fontSize:12, padding:'3px 6px', borderRadius:6, border:'1px solid #ddd' }}>
                    {(m?.years_available||[year]).filter(Boolean).map(y=><option key={y} value={y}>{y}</option>)}
                  </select>
                  {m?.matrix?.length>0 && <button onClick={exportMatrix} style={{ fontSize:11.5, padding:'4px 10px', borderRadius:6, border:'1px solid #ddd', background:'#fff', cursor:'pointer' }}>↓ CSV</button>}
                </div>
              </div>
              <div style={{ fontSize:10.5, color:'#aaa', marginBottom:8 }}>Baris = kategori (urut total). Kolom = bulan. Warna makin pekat = nominal makin besar. Geser untuk lihat semua.</div>
              {mloading ? <Skeleton height={300}/> : <Matrix/>}
            </div>

            {/* KANAN — ringkasan customer */}
            <div style={{ flex:'1 1 320px', minWidth:0, maxWidth:400, display:'flex', flexDirection:'column', gap:14 }}>
              <div>
                <div style={{ fontSize:16, fontWeight:700 }}>{c.customer_name}</div>
                <div style={{ fontSize:11.5, color:'#888' }}>{c.customer_code} · {c.channel_utama}{c.kode_c?` · ${c.kode_c}`:''} · SP: <b style={{color:'#2d2d2d'}}>{c.salesperson_utama||'-'}</b></div>
              </div>
              {Array.isArray(c.salesperson_history) && c.salesperson_history.length>0 && (
                <div style={{ background:'#f8f8f8', borderRadius:8, padding:'8px 10px' }}>
                  <div style={{ fontSize:10, color:'#888', marginBottom:4 }}>Riwayat pemegang {c.kode_c||''}</div>
                  {c.salesperson_history.map((h,i)=>(
                    <div key={i} style={{ fontSize:12, display:'flex', justifyContent:'space-between', padding:'2px 0' }}>
                      <span style={{ fontWeight:(h.slp_name===c.salesperson_utama && !h.sampai)?700:500 }}>{h.slp_name}</span>
                      <span style={{ color:'#999', fontSize:11 }}>{(h.dari||'').slice(0,10)} → {h.sampai?String(h.sampai).slice(0,10):'kini'}</span>
                    </div>
                  ))}
                </div>
              )}
              <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:8, fontSize:12 }}>
                {[['Total Revenue',formatRupiahShort(c.total_revenue)],['Status',statusOf(c.days_since_last_order)],['Tier',String(c.tier||'').split(' — ')[0]],['Bills',c.jumlah_bills],['Interval normal',`${c.interval_normal_hari??'-'} hari`],['Sejak beli terakhir',c.days_since_last_order==null?'—':`${c.days_since_last_order} hari`],['Terakhir beli',c.last_order_date],['Avg/bulan',formatRupiahShort(c.avg_spending_per_month_active)]].map((x,i)=>(
                  <div key={i} style={{ background:'#f8f8f8', borderRadius:6, padding:'6px 8px' }}><div style={{ fontSize:10, color:'#888' }}>{x[0]}</div><div style={{ fontWeight:600 }}>{x[1]}</div></div>
                ))}
              </div>
              <div>
                <div style={{ fontSize:12, fontWeight:600, marginBottom:6 }}>Revenue bulanan per salesperson</div>
                <div style={{ fontSize:10, color:'#aaa', marginBottom:4 }}>Warna batang = SP pemegang bulan itu. Arahkan kursor untuk nilai & nama SP.</div>
                {mloading ? <Skeleton height={100}/> : !m?.timeline?.length ? <div style={{color:'#999',fontSize:12}}>Tidak ada data.</div> : (
                  <ResponsiveContainer width="100%" height={110}>
                    <BarChart data={m.timeline}>
                      <XAxis dataKey="label" tick={{fontSize:8,fill:'#aaa'}} interval={Math.max(0,Math.floor((m.timeline.length||1)/6))}/>
                      <YAxis hide/>
                      <Tooltip content={<BarTip/>} cursor={{fill:'rgba(0,0,0,0.04)'}}/>
                      <Bar dataKey="revenue">
                        {m.timeline.map((e,i)=><Cell key={i} fill={colorMap[e.salesperson]||SP_GREY}/>)}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                )}
                {spLegend.length>0 && <div style={{ display:'flex', flexWrap:'wrap', gap:'4px 12px', marginTop:8 }}>
                  {spLegend.map((sp,i)=>(<span key={i} style={{ display:'flex', alignItems:'center', gap:5, fontSize:11 }}>
                    <span style={{ width:10, height:10, borderRadius:2, background:colorMap[sp] }} />{sp}</span>))}
                </div>}
              </div>
              {detail.categories?.length>0 && (
                <div>
                  <div style={{ fontSize:12, fontWeight:600, marginBottom:6 }}>Kategori yang pernah dibeli</div>
                  <div style={{ display:'flex', flexWrap:'wrap', gap:6 }}>
                    {detail.categories.map((k,i)=><span key={i} style={{ background:'#fdecef', color:'#d31137', fontSize:11, padding:'2px 8px', borderRadius:10 }}>{k.kategori} · {formatRupiahShort(k.revenue)}</span>)}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
