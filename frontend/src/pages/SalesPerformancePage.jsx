import { useState, useEffect, useMemo, useRef } from 'react'
import {
  BarChart, Bar, ComposedChart, Line, LineChart, ScatterChart, Scatter, XAxis, YAxis, ZAxis, CartesianGrid,
  Tooltip, ReferenceLine, ResponsiveContainer, Cell, Legend,
} from 'recharts'
import Card from '../components/Card'
import Skeleton, { SkeletonCard } from '../components/Skeleton'
import { formatRupiah, formatRupiahShort, formatNumber } from '../utils/format'
import { useGlobalFilters } from '../context/GlobalFilters'
import { useAuth } from '../context/Auth'
import { filterSalespeople, spvAllowed } from '../auth/access'
import { getSalesPerformance, getSalesMix, getSalesTrend, getSalespersonMonths, getPosAchievement, getSalesMonths } from '../utils/api'

const MONTHS = ['Jan','Feb','Mar','Apr','Mei','Jun','Jul','Agu','Sep','Okt','Nov','Des']
function momOf(series, upto = 12) {
  if (!series) return null
  let last = -1
  for (let i = Math.min(11, upto - 1); i >= 0; i--) { if (series[i] > 0) { last = i; break } }
  if (last <= 0 || !(series[last-1] > 0)) return null
  return Math.round((series[last] - series[last-1]) / series[last-1] * 1000) / 10
}

const SPV_LIST = ['SPV REGEN', 'SPV ARI', 'SPV ABDUL WAHID']
const MIX_COLORS = ['#d31137','#5b6b82','#f096a6','#a8b3c4','#3d4a5c','#fbbfc9']
const tt = { contentStyle:{background:'#1a1a1a',border:'none',borderRadius:8,color:'#fff',fontSize:12}, itemStyle:{color:'#fff'}, cursor:{fill:'rgba(255,255,255,0.06)'} }

const pctColor = (p) => p == null ? '#999' : p >= 100 ? '#15803d' : p >= 70 ? '#f59e0b' : '#d31137'
const growthColor = (g) => g == null ? '#999' : g >= 0 ? '#15803d' : '#d31137'
const gradeColor = (gr) => gr === 'A' ? '#15803d' : gr === 'B' ? '#65a30d' : gr === 'C' ? '#d08700' : '#d31137'

function downloadCSV(rows, filename) {
  if (!rows.length) return
  const cols = Object.keys(rows[0])
  const csv = [cols.join(','), ...rows.map(r => cols.map(c => {
    const v = r[c] ?? ''
    return typeof v === 'string' && (v.includes(',') || v.includes('"')) ? `"${v.replace(/"/g,'""')}"` : v
  }).join(','))].join('\n')
  const blob = new Blob([csv], { type: 'text/csv' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob); a.download = filename; a.click()
}

function KpiCard({ title, value, sub, accent }) {
  return (
    <div style={{ background:'#fff', borderRadius:10, padding:16, minHeight:92, boxShadow:'0 1px 4px rgba(0,0,0,0.07)', border:'1px solid #f0f0f0', borderTop:accent?`3px solid ${accent}`:'1px solid #f0f0f0', display:'flex', flexDirection:'column', justifyContent:'space-between', gap:4 }}>
      <div style={{ fontSize:10.5, color:'#888', fontWeight:600, letterSpacing:'0.04em' }}>{title}</div>
      <div style={{ fontSize:20, fontWeight:700, lineHeight:1.1, color:accent||'#1a1a1a' }}>{value}</div>
      <div style={{ fontSize:11, color:'#888' }}>{sub}</div>
    </div>
  )
}

const RANK_BG = ['#d31137', '#3d4a5c', '#9aa7ba']
function Top3Row({ rank, name, spv, growth, mainRight, subRight }) {
  return (
    <div style={{ display:'flex', alignItems:'center', gap:12, padding:'10px 0', borderTop: rank>1?'1px solid #f4f4f5':'none' }}>
      <div style={{ width:22, height:22, borderRadius:'50%', flexShrink:0, background:RANK_BG[rank-1]||'#9aa7ba', color:'#fff', fontSize:11, fontWeight:700, display:'flex', alignItems:'center', justifyContent:'center' }}>{rank}</div>
      <div style={{ flex:1, minWidth:0 }}>
        <div style={{ fontSize:13.5, fontWeight:600, whiteSpace:'nowrap', overflow:'hidden', textOverflow:'ellipsis' }}>{name}</div>
        <div style={{ fontSize:10.5, color:'#999' }}>
          {spv || 'Lainnya'}
          {growth!=null && <span style={{ marginLeft:6, color: growth>=0?'#15803d':'#d31137', fontWeight:600 }}>{growth>=0?'▲':'▼'} {Math.abs(growth)}% YoY</span>}
        </div>
      </div>
      <div style={{ textAlign:'right', whiteSpace:'nowrap' }}>
        <div>{mainRight}</div>
        <div style={{ fontSize:10.5, marginTop:1 }}>{subRight}</div>
      </div>
    </div>
  )
}
function Empty() { return <div style={{ color:'#888', fontSize:12.5, padding:'20px 0' }}>Tidak ada data untuk filter ini.</div> }

export default function SalesPerformancePage() {
  const g = useGlobalFilters()
  const [data, setData] = useState(null)
  const [mix, setMix] = useState(null)
  const [trend, setTrend] = useState(null)   // dipakai kolom MoM leaderboard
  const [loading, setLoading] = useState(true)
  const [chan, setChan] = useState('all')           // org channel filter
  const [spvSel, setSpvSel] = useState([])          // multi (dinamis)
  const [activeOnly, setActiveOnly] = useState(false)
  const [search, setSearch] = useState('')
  const [sortKey, setSortKey] = useState('revenue')
  const [sortDir, setSortDir] = useState('desc')
  const [drawer, setDrawer] = useState(null)        // salesperson row dipilih
  const [pa, setPa] = useState(null)                // pos-achievement (Opsi A + stacked SPV)

  // ---- Filter khusus page ini (filter global disembunyikan di /sales) ----
  // Tahun: SATU saja (target per tahun). Periode: bulan yang dihitung; target ikut dipotong ke bulan yg sama.
  // Channel: hanya kunci hak akses (K25 utk Manager/SPV/SP); pilihan channel lain lewat filter lokal.
  const [spYear, setSpYear] = useState(null)
  const [period, setPeriod] = useState('ytd')        // 'full' | 'ytd' | 'last' | 'custom'
  const [customM, setCustomM] = useState([])         // bulan pilihan manual (angka)
  const [mInfo, setMInfo] = useState(null)           // {years, year, months}
  useEffect(() => { getSalesMonths(spYear || undefined).then(r => { setMInfo(r); if (!spYear && r?.year) setSpYear(r.year) }).catch(()=>setMInfo(null)) }, [spYear])
  const availM = mInfo?.year === spYear ? (mInfo?.months || []) : []
  const lastM = availM.length ? Math.max(...availM) : null
  const selMonths = useMemo(() => {
    if (period === 'full' || !lastM) return null
    if (period === 'ytd') return Array.from({ length: lastM }, (_, i) => i + 1)
    if (period === 'last') return [lastM]
    return customM.length ? [...customM].sort((a,b)=>a-b) : null
  }, [period, lastM, customM])
  const years = spYear ? String(spYear) : undefined
  const months = selMonths ? selMonths.join(',') : undefined
  const channels = g?.channelLock || undefined
  const paYear = spYear || undefined
  const periodLabel = !selMonths ? `Jan–Des ${spYear||''}`
    : selMonths.length === 1 ? `${MONTHS[selMonths[0]-1]} ${spYear}`
    : (selMonths.every((m,i)=>i===0||m===selMonths[i-1]+1) ? `${MONTHS[selMonths[0]-1]}–${MONTHS[selMonths[selMonths.length-1]-1]} ${spYear}`
       : `${selMonths.map(m=>MONTHS[m-1]).join(', ')} ${spYear}`)
  const ready = !!(g?.ready && spYear && mInfo?.year === spYear)

  useEffect(() => {
    if (!ready) return
    setLoading(true)
    Promise.all([getSalesPerformance({ years, channels, months }), getSalesMix({ years, channels, months }), getSalesTrend({ years, channels })])
      .then(([d, m, t]) => { setData(d); setMix(m); setTrend(t) }).catch(()=>{}).finally(()=>setLoading(false))
    getPosAchievement({ year: paYear, channels, months }).then(setPa).catch(()=>setPa(null))
  }, [ready, years, channels, paYear, months])

  const { user } = useAuth()
  const _norm = (v) => (v || '').trim().toLowerCase()
  const all = useMemo(() => {
    const base = filterSalespeople(user, data?.salespeople || [])
    // Opsi A: override target/pencapaian/skor dengan 'sisa gap saat serah-terima'
    const pm = {}; (pa?.persons || []).forEach(p => { pm[_norm(p.slp_name)] = p })
    return base.map(s => {
      const p = pm[_norm(s.slp_name)] || pm[_norm(s.name)]
      if (!p || p.target_sisa == null) return s
      const target = p.target_sisa, pct = p.pct_sisa
      const score_ach = pct == null ? null : Math.max(0, Math.min(pct, 100))
      const score = (score_ach != null && s.score_active != null && s.score_aov != null)
        ? Math.round((0.5 * score_ach + 0.3 * s.score_active + 0.2 * s.score_aov) * 10) / 10 : s.score
      const grade = score == null ? s.grade : (score >= 80 ? 'A' : score >= 65 ? 'B' : score >= 50 ? 'C' : 'D')
      return { ...s, target, pct, gap: Math.max(0, Math.round(target - (p.revenue ?? s.revenue))), score_ach, score, grade }
    })
  }, [user, data, pa])
  // Stacked bar, di-scope per peran:
  // - SP: per POS miliknya (pemegang sebelumnya + kontribusi dia) vs target pos
  // - SPV: timnya (level SPV); Manager/BoE: semua SPV
  const isSelfScope = user?.scope === 'self'
  const spvStack = useMemo(() => {
    if (isSelfScope) {
      const me = _norm(user?.self)
      return (pa?.pos || [])
        .filter(p => (p.months || []).some(m => _norm(m.holder) === me))
        .map(p => {
          let cur = 0, prev = 0, none = 0
          ;(p.months || []).forEach(m => { if (!m.holder) none += m.revenue; else if (_norm(m.holder) === me) cur += m.revenue; else prev += m.revenue })
          const revenue = cur + prev, target = p.total_target
          return { team: p.kode_c + (p.salesperson_now && _norm(p.salesperson_now) !== me ? ` · now: ${p.salesperson_now}` : ''),
                   revenue, target, pct: target ? Math.round(revenue / target * 1000) / 10 : null, rev_cur: cur, rev_prev: prev, rev_none: none }
        })
        .sort((a, b) => b.revenue - a.revenue)
    }
    return (pa?.spvs || [])
      .filter(x => spvAllowed(user, x.spv))
      .map(x => ({ team: x.spv, revenue: x.revenue, target: x.target, pct: x.pct, rev_cur: x.rev_cur, rev_prev: x.rev_prev, rev_none: x.rev_none || 0 }))
      .sort((a, b) => b.revenue - a.revenue)
  }, [pa, user, isSelfScope])
  const chanList = useMemo(() => [...new Set(all.map(s => s.org_channel).filter(Boolean))].sort(), [all])
  const spvList = useMemo(() => {
    const pool = chan === 'all' ? all : all.filter(s => s.org_channel === chan)
    return [...new Set(pool.map(s => s.spv).filter(Boolean))].sort((a,b)=>(a==='Lainnya'||a==='Tanpa SPV')-(b==='Lainnya'||b==='Tanpa SPV') || (a>b?1:-1))
  }, [all, chan])
  const scoped = useMemo(() => {
    let r = all
    if (chan !== 'all') r = r.filter(s => s.org_channel === chan)
    if (spvSel.length) r = r.filter(s => spvSel.includes(s.spv))
    if (activeOnly) r = r.filter(s => s.aktif !== false)
    if (search) r = r.filter(s => s.name.toLowerCase().includes(search.toLowerCase()))
    return r
  }, [all, chan, spvSel, activeOnly, search])

  const sorted = useMemo(() => {
    const r = [...scoped].sort((a,b) => {
      const av = a[sortKey] ?? -Infinity, bv = b[sortKey] ?? -Infinity
      return sortDir === 'desc' ? (bv>av?1:-1) : (av>bv?1:-1)
    })
    return r
  }, [scoped, sortKey, sortDir])

  // KPI (scoped)
  const totRev = scoped.reduce((s,x)=>s+x.revenue,0)
  const totTgt = scoped.reduce((s,x)=>s+(x.target||0),0)
  const withT = scoped.filter(s=>s.target)
  const achieved = withT.filter(s=>(s.pct||0)>=100).length
  const revs = scoped.map(s=>s.revenue).sort((a,b)=>a-b)
  const nMonths = data?.n_months || 1
  const meanMonth = revs.length ? (totRev/revs.length)/nMonths : 0
  const medianMonth = (revs.length ? revs[Math.floor(revs.length/2)] : 0) / nMonths


  const byRev = [...scoped].sort((a,b)=>b.revenue-a.revenue)

  // Matriks salesperson × bulan (data tren 12 bulan tahun terpilih; total = bulan periode terpilih)
  const slpMatrix = useMemo(() => {
    const inP = (mi) => !selMonths || selMonths.includes(mi + 1)
    const rows = scoped.map(s => {
      const months = (trend?.[s.name] || Array(12).fill(0)).map(v => v || 0)
      return { s, months, total: months.reduce((a, v, i) => a + (inP(i) ? v : 0), 0) }
    }).filter(r => r.months.some(v => v > 0)).sort((a, b) => b.total - a.total)
    const monthTotals = Array.from({ length: 12 }, (_, i) => rows.reduce((a, r) => a + r.months[i], 0))
    return { rows, monthTotals, grand: rows.reduce((a, r) => a + r.total, 0) }
  }, [scoped, trend, selMonths])

  // Teams dihitung dari scoped agar ikut filter channel/SPV
  const teamsScoped = useMemo(() => {
    const m = {}
    scoped.forEach(s => { const t = s.spv || 'Tanpa SPV'; (m[t] = m[t] || { team:t, revenue:0, target:0, members:0 }); m[t].revenue += s.revenue; m[t].target += (s.target||0); m[t].members += 1 })
    return Object.values(m).map(t => ({ ...t, pct: t.target?Math.round(t.revenue/t.target*1000)/10:null, gap: Math.max(0, Math.round(t.target-t.revenue)) }))
      .sort((a,b)=>(a.team==='Tanpa SPV')-(b.team==='Tanpa SPV') || b.revenue-a.revenue)
  }, [scoped])

  // Top 3 penyumbang revenue & top 3 pencapaian target periode
  const top3Rev = byRev.slice(0,3)
  const top3Pct = scoped.filter(s=>s.target).sort((a,b)=>(b.pct||0)-(a.pct||0)).slice(0,3)

  const sel = (v) => <span onClick={()=>{ setSortKey(v); setSortDir(d=>sortKey===v&&d==='desc'?'asc':'desc') }} style={{cursor:'pointer'}}>⇅</span>
  const th = { padding:'6px 8px', textAlign:'right', fontSize:10.5, color:'#888', fontWeight:600, whiteSpace:'nowrap' }
  const td = { padding:'5px 8px', textAlign:'right', fontSize:12, whiteSpace:'nowrap' }

  function Hdr({ label, info, extra, left }) {
    const [pos, setPos] = useState(null)
    const ref = useRef(null)
    const show = () => { const r = ref.current?.getBoundingClientRect(); if (r) setPos({ x: r.left + r.width/2, y: r.bottom }) }
    return (
      <th style={{ ...th, textAlign: left ? 'left' : 'right' }}>
        <span ref={ref} onMouseEnter={show} onMouseLeave={()=>setPos(null)}
          style={{ cursor:'help', borderBottom:'1px dotted #c4c4c4', paddingBottom:1 }}>
          {label}{extra}
        </span>
        {pos && <div style={{ position:'fixed', left:Math.min(Math.max(pos.x,120),window.innerWidth-120), top:pos.y+8,
          transform:'translateX(-50%)', background:'#1a1a1a', color:'#fff', padding:'8px 10px', borderRadius:7,
          fontSize:11, fontWeight:400, width:215, zIndex:1000, textAlign:'left', lineHeight:1.45,
          boxShadow:'0 6px 20px rgba(0,0,0,0.25)', whiteSpace:'normal', pointerEvents:'none' }}>{info}</div>}
      </th>
    )
  }

  if (!g) return null
  const selStyle = { border:'1px solid #ddd', borderRadius:6, padding:'5px 8px', fontSize:12.5, background:'#fff', cursor:'pointer' }

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:12 }}>
      {/* filter lokal */}
      <div style={{ display:'flex', gap:8, alignItems:'center', flexWrap:'wrap' }}>
        <span style={{ fontSize:11, fontWeight:700, color:'#888' }}>PERIODE</span>
        <select style={{ ...selStyle, fontWeight:600 }} value={spYear||''} onChange={e=>{ setSpYear(Number(e.target.value)); setCustomM([]) }}>
          {(mInfo?.years||[]).map(y=><option key={y} value={y}>{y}</option>)}
        </select>
        <select style={{ ...selStyle, fontWeight:600 }} value={period} onChange={e=>setPeriod(e.target.value)}>
          <option value="ytd">{lastM ? `YTD (Jan–${MONTHS[lastM-1]})` : 'YTD'}</option>
          <option value="last">{lastM ? `Bulan terakhir (${MONTHS[lastM-1]})` : 'Bulan terakhir'}</option>
          <option value="full">Setahun penuh (Jan–Des)</option>
          <option value="custom">Pilih bulan…</option>
        </select>
        {period === 'custom' && <MonthPicker avail={availM} selected={customM} onChange={setCustomM} />}
        {g?.channelLock && <span title="Channel dikunci sesuai hak akses Anda" style={{ fontSize:12, padding:'4px 9px', borderRadius:6, background:'#f1f1f2', color:'#555' }}>🔒 {g.channelLock}</span>}
        <span style={{ width:1, height:20, background:'#e5e5e5', margin:'0 4px' }} />
        <span style={{ fontSize:11, fontWeight:700, color:'#888' }}>FILTER SALES</span>
        <select style={selStyle} value={chan} onChange={e=>{ setChan(e.target.value); setSpvSel([]) }}>
          <option value="all">Semua channel</option>
          {chanList.map(c=><option key={c} value={c}>{c}</option>)}
        </select>
        {spvList.map(t=>(
          <label key={t} style={{ fontSize:12, display:'flex', alignItems:'center', gap:4, cursor:'pointer' }}>
            <input type="checkbox" checked={spvSel.includes(t)} onChange={()=>setSpvSel(s=>s.includes(t)?s.filter(x=>x!==t):[...s,t])}/>{t.replace('SPV ','')}
          </label>
        ))}
        <label style={{ fontSize:12, display:'flex', alignItems:'center', gap:4, cursor:'pointer', color:'#666' }}>
          <input type="checkbox" checked={activeOnly} onChange={e=>setActiveOnly(e.target.checked)}/>hanya aktif
        </label>
        <input placeholder="🔍 cari nama" value={search} onChange={e=>setSearch(e.target.value)} style={{ ...selStyle, width:150 }}/>
      </div>
      <div style={{ fontSize:11.5, color:'#888', marginTop:-4 }}>
        Menampilkan <b style={{ color:'#444' }}>{periodLabel}</b> · revenue, target, % achievement, gap & skor dihitung untuk bulan-bulan ini saja (target ikut dipotong ke bulan yang sama) · Growth YoY = vs bulan yang sama tahun lalu.
      </div>

      {/* Baris 1 — KPI */}
      <div style={{ display:'grid', gridTemplateColumns:'repeat(5,1fr)', gap:12 }}>
        {loading ? [1,2,3,4,5].map(i=><SkeletonCard key={i} style={{height:92}}/>) : <>
          <KpiCard title="TOTAL REVENUE TIM" value={formatRupiahShort(totRev)} sub={`${scoped.length} salesperson`} />
          <KpiCard title="% ACHIEVEMENT PERIODE" value={totTgt?`${(totRev/totTgt*100).toFixed(1)}%`:'—'} sub={totTgt?`target ${formatRupiahShort(totTgt)}`:'tanpa target'} accent={totTgt?pctColor(totRev/totTgt*100):null} />
          <KpiCard title="GAP KE TARGET PERIODE" value={totTgt?formatRupiahShort(Math.max(0,totTgt-totRev)):'—'} sub={totTgt&&totRev<totTgt?`kurang untuk capai target`:'target tercapai'} accent="#d31137" />
          <KpiCard title="MENCAPAI TARGET" value={withT.length?`${achieved} dari ${withT.length}`:'—'} sub="salesperson ≥100%" />
          <KpiCard title="AVG / SP / MONTH" value={formatRupiahShort(meanMonth)} sub={`median ${formatRupiahShort(medianMonth)} · ${nMonths} bln`} />
        </>}
      </div>

      {/* Baris 2 — Target vs Actual per SPV (stacked: pemegang sebelumnya vs sekarang) */}
      <Card style={{ padding:16 }}>
        <div style={{ fontSize:13, fontWeight:600, marginBottom:4 }}>{isSelfScope ? 'Target vs Actual — Pos Saya' : 'Target vs Actual per SPV'}</div>
        <div style={{ fontSize:10.5, color:'#aaa', marginBottom:10 }}>{isSelfScope ? 'Per Kode C yang Anda pegang: kontribusi pemegang sebelumnya + Anda · garis = target pos.' : 'Revenue K25 (pemegang sebelumnya + sekarang) vs target pos K25 periode terpilih · garis = target.'}</div>
        {loading ? <Skeleton height={180}/> : (()=>{
          const bars = spvStack.length ? spvStack : teamsScoped.map(t=>({ ...t, rev_cur:t.revenue, rev_prev:0 }))
          if (!bars.length) return <div style={{ color:'#999', fontSize:12, padding:'20px 0', textAlign:'center' }}>Tidak ada data untuk filter ini.</div>
          return (
          <>
          <div style={{ display:'flex', flexWrap:'wrap', gap:'4px 16px', marginBottom:10, fontSize:11, color:'#666' }}>
            <span style={{ display:'flex', alignItems:'center', gap:5 }}><span style={{ width:11, height:11, borderRadius:2, background:'#e3a6b1' }}/>Pemegang sebelumnya</span>
            <span style={{ display:'flex', alignItems:'center', gap:5 }}><span style={{ width:11, height:11, borderRadius:2, background:'#d31137' }}/>{isSelfScope ? 'Kontribusi Anda' : 'Pemegang sekarang'}</span>
            <span style={{ display:'flex', alignItems:'center', gap:5 }}><span style={{ width:11, height:11, borderRadius:2, background:'#bdb7b4' }}/>Belum ada pemegang (tidak dihitung)</span>
            <span style={{ display:'flex', alignItems:'center', gap:5 }}><span style={{ width:2, height:12, background:'#1a1a1a' }}/>Target</span>
          </div>
          <div style={{ display:'flex', flexDirection:'column', gap:12 }}>
            {bars.map((t,i)=>{
              const denom = Math.max(t.target||0, (t.revenue||0) + (t.rev_none||0), 1)
              const prevW = (t.rev_prev||0)/denom*100, curW = (t.rev_cur||0)/denom*100, noneW = (t.rev_none||0)/denom*100
              const tgtPos = Math.min(100, (t.target||0)/denom*100)
              return (
                <div key={i}>
                  <div style={{ display:'flex', justifyContent:'space-between', fontSize:12, marginBottom:3, gap:8 }}>
                    <b>{t.team}</b>
                    <span style={{ color:pctColor(t.pct), fontWeight:600, whiteSpace:'nowrap' }}>{t.pct!=null?`${t.pct}%`:'—'} · {formatRupiahShort(t.revenue)} / {formatRupiahShort(t.target)}</span>
                  </div>
                  <div style={{ position:'relative', height:16, background:'#f0f0f0', borderRadius:4, overflow:'hidden' }}>
                    <div title={`Pemegang sebelumnya: ${formatRupiah(t.rev_prev||0)}`} style={{ position:'absolute', left:0, height:16, width:`${prevW}%`, background:'#e3a6b1' }}/>
                    <div title={`Pemegang sekarang: ${formatRupiah(t.rev_cur||0)}`} style={{ position:'absolute', left:`${prevW}%`, height:16, width:`${curW}%`, background:'#d31137' }}/>
                    {noneW>0 && <div title={`Belum ada pemegang (tidak dihitung ke pencapaian): ${formatRupiah(t.rev_none||0)}`} style={{ position:'absolute', left:`${prevW+curW}%`, height:16, width:`${noneW}%`, background:'#bdb7b4' }}/>}
                  </div>
                  <div style={{ position:'relative', height:0 }}>
                    <div style={{ position:'absolute', left:`${tgtPos}%`, top:-18, width:2, height:20, background:'#1a1a1a' }}/>
                  </div>
                </div>
              )
            })}
          </div>
          </>
          )
        })()}
      </Card>

      {/* Baris 2.5 — Matriks revenue salesperson × bulan */}
      <Card style={{ padding:16 }}>
        <div style={{ display:'flex', justifyContent:'space-between', alignItems:'flex-start', gap:12, marginBottom:8 }}>
          <div>
            <div style={{ fontSize:13, fontWeight:600, marginBottom:2 }}>Revenue per Salesperson × Bulan · {spYear}</div>
            <div style={{ fontSize:10.5, color:'#aaa' }}>Baca per baris untuk melihat naik-turun tiap salesperson; makin pekat makin besar. Bulan di luar periode terpilih dibuat pudar. Klik nama untuk detail.</div>
          </div>
          {slpMatrix.rows.length > 0 && <button onClick={()=>downloadCSV(slpMatrix.rows.map(r=>({ Salesperson:r.s.name, SPV:r.s.spv||'-', ...Object.fromEntries(MONTHS.map((m,i)=>[m, r.months[i]])), Total_Periode:r.total })), `revenue_salesperson_bulan_${spYear}.csv`)}
            style={{ ...selStyle, fontSize:12, whiteSpace:'nowrap' }}>⬇ Export CSV</button>}
        </div>
        {loading ? <Skeleton height={260}/> : <SalespersonMatrix data={slpMatrix} dimMonths={selMonths} onPick={setDrawer} />}
      </Card>

      {/* Baris 3.5 — Top 3 penyumbang revenue & top 3 pencapaian target */}
      <div>
        <div style={{ fontSize:15, fontWeight:700, marginBottom:2 }}>Top 3 penyumbang revenue & top 3 pencapaian target</div>
        <div style={{ fontSize:11.5, color:'#888', marginBottom:10 }}>Dua sudut pandang: siapa yang membawa uang paling besar, dan siapa yang paling dekat ke targetnya sendiri di periode ini.</div>
        <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:12 }}>
          <Card style={{ padding:16 }}>
            <div style={{ fontSize:13, fontWeight:600 }}>Revenue tertinggi</div>
            <div style={{ fontSize:10.5, color:'#aaa', marginBottom:6 }}>Kontribusi rupiah terbesar ke total tim.</div>
            {loading ? <Skeleton height={190}/> : !top3Rev.length ? <Empty/> : top3Rev.map((s,i)=>(
              <Top3Row key={s.slp_name} rank={i+1} name={s.name} spv={s.spv}
                growth={s.growth_yoy}
                mainRight={<span style={{ fontSize:16, fontWeight:700 }}>{formatRupiahShort(s.revenue)}</span>}
                subRight={s.target ? <span style={{ color:pctColor(s.pct), fontWeight:600 }}>{s.pct!=null?`${s.pct}% ke target`:'—'}</span> : <span style={{ color:'#bbb' }}>tanpa target</span>}
              />
            ))}
          </Card>
          <Card style={{ padding:16 }}>
            <div style={{ fontSize:13, fontWeight:600 }}>Pencapaian target tertinggi</div>
            <div style={{ fontSize:10.5, color:'#aaa', marginBottom:6 }}>% revenue terhadap target periode masing-masing.</div>
            {loading ? <Skeleton height={190}/> : !top3Pct.length ? <div style={{color:'#888',fontSize:12.5,padding:'20px 0'}}>Belum ada salesperson bertarget pada filter ini.</div> : top3Pct.map((s,i)=>(
              <Top3Row key={s.slp_name} rank={i+1} name={s.name} spv={s.spv}
                growth={s.growth_yoy}
                mainRight={<span style={{ fontSize:16, fontWeight:700, color:pctColor(s.pct) }}>{s.pct!=null?`${s.pct}%`:'—'}</span>}
                subRight={<span style={{ color:'#888' }}>{formatRupiahShort(s.revenue)} · target {formatRupiahShort(s.target)}</span>}
              />
            ))}
          </Card>
        </div>
      </div>

      {/* Baris 4 — Leaderboard */}
      <Card style={{ padding:16 }}>
        <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:10 }}>
          <div style={{ fontSize:13, fontWeight:600 }}>Leaderboard Salesperson</div>
          <button onClick={()=>downloadCSV(sorted.map(s=>({Nama:s.name,SPV:s.spv||'-',Revenue:s.revenue,Target:s.target??'',Pct_Ach:s.pct??'',Gap:s.gap??'',Bills:s.bills,AOV:s.aov,Pernah_Dipegang:s.n_pernah??'',Dipegang:s.n_dipegang??'',Aktif:s.n_aktif_r??'',Follow_Up:s.n_followup??'',Hilang:s.n_hilang_r??'',Value_at_Risk:s.value_at_risk??'',Value_Lost:s.value_lost??'',New:s.customer_new,Lama_Aktif_bln:s.tenure_bulan??'',Pct_Aktif:s.pct_active??'',Skor:s.score??'',Grade:s.grade??''})),'leaderboard_sales.csv')}
            style={{ ...selStyle, fontSize:12 }}>⬇ Export CSV</button>
        </div>
        {loading ? <Skeleton height={240}/> : (
          <div style={{ overflowX:'auto' }}>
            <table style={{ width:'100%', borderCollapse:'collapse' }}>
              <thead><tr style={{ borderBottom:'2px solid #f0f0f0' }}>
                <Hdr label="Nama" left info="Salesperson pemegang customer (dari mapping Kode C). Badge = grade & skor komposit (0–100)." />
                <Hdr label="SPV" left info="Supervisor yang membawahi Kode C yang dipegang, pada periode aktif (dari mapping SPV→Kode C)." />
                <Hdr label="Revenue" extra={sel('revenue')} info="Σ New_Row_Total dari customer yang dia pegang (sesuai filter). Total penjualan." />
                <Hdr label="% Ach" extra={sel('pct')} info="Revenue ÷ Target × 100. Target = SISA GAP saat serah-terima (target pos penuh − realisasi pemegang sebelumnya). SP yang masuk tengah periode dinilai dari sisa yang harus dikejar." />
                <Hdr label="Gap" extra={sel('gap')} info="Target − Revenue: sisa menuju target periode. 0 = target sudah tercapai." />
                <Hdr label="MoM" info="(Revenue bulan terakhir − bulan sebelumnya) ÷ bulan sebelumnya. Perubahan bulan ke bulan." />
                <Hdr label="Bills" extra={sel('bills')} info="COUNT(DISTINCT nota). Jumlah transaksi/nota, bukan jumlah barang." />
                <Hdr label="AOV" info="Revenue ÷ Bills. Rata-rata nilai per nota (Average Order Value)." />
                <Hdr label="Pernah Dipegang" extra={sel('n_pernah')} info="Semua customer yang PERNAH dia pegang (riwayat mapping Kode C), termasuk yang sudah pindah ke SP lain. Selisih dgn 'Dipegang' = sudah diserahkan." />
                <Hdr label="Dipegang" extra={sel('n_dipegang')} info="Customer yang Kode C-nya SEDANG dia pegang. = Aktif + Follow Up + Hilang. Kondisi per tanggal data terakhir (tidak ikut periode)." />
                <Hdr label="Aktif" extra={sel('n_aktif_r')} info="Customer dipegang yang masih belanja sesuai ritmenya: hari sejak beli terakhir ≤ ritme beli normal (median jeda). Baru 1x beli: ≤90 hari. Kondisi per tanggal data terakhir (tidak ikut periode)." />
                <Hdr label="Follow Up" extra={sel('n_followup')} info="Customer dipegang yang sudah melewati ritme beli normalnya, tapi belum >180 hari. Perlu dihubungi. Kondisi per tanggal data terakhir (tidak ikut periode)." />
                <Hdr label="Hilang" extra={sel('n_hilang_r')} info="Customer dipegang yang >180 hari tidak belanja. Kondisi per tanggal data terakhir (tidak ikut periode)." />
                <Hdr label="Value at Risk" extra={sel('value_at_risk')} info="Σ rata-rata belanja per bulan aktif dari customer Follow Up. Potensi omzet per bulan yang terancam bila tak dihubungi." />
                <Hdr label="Value Lost" extra={sel('value_lost')} info="Σ rata-rata belanja per bulan aktif dari customer Hilang. Omzet per bulan yang sudah hilang." />
                <Hdr label="New" info="Customer yang transaksi PERTAMA sepanjang sejarahnya jatuh di periode ini." />
                <Hdr label="Lama Aktif (bln)" info="Tenure: jumlah bulan sejak transaksi pertama salesperson sampai bulan data terakhir." />
                <Hdr label="% Aktif" extra={sel('pct_active')} info="Aktif ÷ Dipegang. % customer yang masih belanja sesuai ritmenya. Komponen skor (bobot 30%)." />
              </tr></thead>
              <tbody>
                {sorted.map((s,i)=>(
                  <tr key={i} style={{ borderBottom:'1px solid #f5f5f5' }}>
                    <td style={{ ...td, textAlign:'left', fontWeight:600 }}>
                      <span onClick={()=>setDrawer(s)} style={{ cursor:'pointer', color:'#d31137', textDecoration:'underline', textDecorationColor:'rgba(211,17,55,0.3)' }} title="Lihat detail & skor">{s.name}</span>
                      {s.score!=null&&<span style={{fontSize:10,marginLeft:6,padding:'1px 5px',borderRadius:4,fontWeight:700,color:'#fff',background:gradeColor(s.grade)}}>{s.grade} {s.score}</span>}
                      {!s.is_core&&<span style={{fontSize:10,color:'#bbb'}}> ·nc</span>}</td>
                    <td style={{ ...td, textAlign:'left', color:'#888', fontSize:11 }}>{s.spv?.replace('SPV ','')||'-'}</td>
                    <td style={td}>{formatRupiahShort(s.revenue)}</td>
                    <td style={{ ...td, color:pctColor(s.pct), fontWeight:600 }}>{s.pct!=null?`${s.pct}%`:'-'}</td>
                    <td style={{ ...td, color: s.gap===0?'#15803d':'#888', fontWeight: s.gap===0?600:400 }}>{s.gap==null?'-':s.gap===0?'0 ✓':formatRupiahShort(s.gap)}</td>
                    {(()=>{ const mom=momOf(trend?.[s.name], selMonths ? Math.max(...selMonths) : 12); return <td style={{ ...td, color:growthColor(mom), fontWeight:600 }}>{mom!=null?`${mom>0?'▲':'▼'}${Math.abs(mom)}%`:'-'}</td> })()}
                    <td style={td}>{formatNumber(s.bills)}</td><td style={td}>{formatRupiahShort(s.aov)}</td>
                    <td style={td}>{s.n_pernah ?? '-'}</td>
                    <td style={{ ...td, fontWeight:600 }}>{s.n_dipegang ?? '-'}</td>
                    <td style={{ ...td, color:'#15803d' }}>{s.n_aktif_r ?? '-'}</td>
                    <td style={{ ...td, color:s.n_followup?'#b45309':'#bbb', fontWeight:s.n_followup?600:400 }}>{s.n_followup ?? '-'}</td>
                    <td style={{ ...td, color:s.n_hilang_r?'#888':'#bbb' }}>{s.n_hilang_r ?? '-'}</td>
                    <td style={{ ...td, color:s.value_at_risk>0?'#d31137':'#bbb', fontWeight:600 }}>{formatRupiahShort(s.value_at_risk||0)}</td>
                    <td style={{ ...td, color:s.value_lost>0?'#666':'#bbb' }}>{formatRupiahShort(s.value_lost||0)}</td>
                    <td style={td}>{s.customer_new}</td>
                    <td style={{ ...td, color:'#888' }}>{s.tenure_bulan!=null?`${s.tenure_bulan} bln`:'-'}</td>
                    {(()=>{ const pa=s.pct_active; return <td style={{ ...td, color:(pa==null?'#888':pa>=70?'#15803d':pa>=50?'#d08700':'#d31137'), fontWeight:600 }}>{pa!=null?`${Math.round(pa)}%`:'-'}</td> })()}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Baris 6 & 7 — Portfolio quality + Mix kategori */}
      <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:12 }}>
        <Card style={{ padding:16 }}>
          <div style={{ fontSize:13, fontWeight:600, marginBottom:4 }}>Kualitas Portfolio</div>
          <div style={{ fontSize:10.5, color:'#aaa', marginBottom:8 }}>Membedakan yang menambah customer baru dari yang hanya menjaga customer lama.</div>
          {loading ? <Skeleton height={240}/> : (
            <ResponsiveContainer width="100%" height={Math.max(200, sorted.slice(0,12).length*26)}>
              <BarChart data={sorted.slice(0,12).map(s=>({name:s.name,New:s.customer_new,Repeat:s.customer_repeat,Reactivated:s.customer_reactivated}))} layout="vertical" margin={{left:10}}>
                <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0"/>
                <XAxis type="number" tick={{fontSize:10,fill:'#888'}}/>
                <YAxis type="category" dataKey="name" width={80} tick={{fontSize:10,fill:'#666'}}/>
                <Tooltip {...tt}/><Legend wrapperStyle={{fontSize:10}}/>
                <Bar dataKey="New" stackId="a" fill="#15803d"/><Bar dataKey="Repeat" stackId="a" fill="#9aa7ba"/><Bar dataKey="Reactivated" stackId="a" fill="#f59e0b"/>
              </BarChart>
            </ResponsiveContainer>
          )}
        </Card>
        <Card style={{ padding:16 }}>
          <div style={{ fontSize:13, fontWeight:600, marginBottom:4 }}>Mix Kategori per Salesperson</div>
          <div style={{ fontSize:10.5, color:'#aaa', marginBottom:8 }}>Komposisi revenue (top 5 kategori). Sorot yang terlalu bergantung 1 kategori.</div>
          {loading ? <Skeleton height={240}/> : (
            <div style={{ maxHeight:260, overflowY:'auto', display:'flex', flexDirection:'column', gap:8 }}>
              {sorted.slice(0,12).map((s,i)=>{
                const km = (mix?.[s.name])||[]; const tot=km.reduce((a,x)=>a+x.revenue,0)||1
                const dom = km[0] ? km[0].revenue/tot*100 : 0
                return (
                  <div key={i}>
                    <div style={{ display:'flex', justifyContent:'space-between', fontSize:11, marginBottom:2 }}>
                      <span>{s.name} {dom>70&&<span style={{color:'#d31137'}} title="terlalu bergantung 1 kategori">⚠</span>}</span>
                    </div>
                    <div style={{ display:'flex', height:12, borderRadius:3, overflow:'hidden', background:'#f0f0f0' }}>
                      {km.map((k,j)=><div key={j} title={`${k.kategori}: ${formatRupiahShort(k.revenue)}`} style={{ width:`${k.revenue/tot*100}%`, background:MIX_COLORS[j%MIX_COLORS.length] }}/>)}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </Card>
      </div>

      {drawer && <SalesDrawer s={drawer} channels={channels} initYear={spYear} onClose={()=>setDrawer(null)} />}
    </div>
  )
}

function SalespersonMatrix({ data, dimMonths, onPick }) {
  const { rows, monthTotals, grand } = data
  if (!rows.length) return <div style={{ color:'#999', fontSize:12, padding:'24px 0', textAlign:'center' }}>Tidak ada data untuk filter ini.</div>
  const sel = new Set((dimMonths||[]).map(Number))
  const faded = (mi) => sel.size > 0 && !sel.has(mi+1)
  const maxCell = Math.max(1, ...rows.flatMap(r => r.months))
  const th = { position:'sticky', top:0, zIndex:2, background:'#f4f4f5', padding:'7px 8px', fontSize:10.5, fontWeight:700, color:'#666', textAlign:'right', whiteSpace:'nowrap' }
  const nameCol = { position:'sticky', left:0, zIndex:1, background:'#fff', padding:'6px 10px', fontSize:11.5, whiteSpace:'nowrap', maxWidth:220, overflow:'hidden', textOverflow:'ellipsis', borderRight:'1px solid #eee' }
  const cell = { padding:'6px 8px', fontSize:11.5, textAlign:'right', fontVariantNumeric:'tabular-nums', whiteSpace:'nowrap' }
  const foot = { position:'sticky', bottom:0, background:'#1a1a1a', color:'#fff', padding:'7px 8px', fontSize:11, fontWeight:600, textAlign:'right', fontVariantNumeric:'tabular-nums', whiteSpace:'nowrap' }
  return (
    <div style={{ overflow:'auto', maxHeight:520, border:'1px solid #eee', borderRadius:10 }}>
      <table style={{ borderCollapse:'separate', borderSpacing:0, width:'100%' }}>
        <thead><tr>
          <th style={{ ...th, left:0, zIndex:3, textAlign:'left' }}>Salesperson</th>
          {MONTHS.map((mo,i)=><th key={i} style={{ ...th, opacity:faded(i)?0.35:1 }}>{mo}</th>)}
          <th style={{ ...th, color:'#d31137' }}>Total periode</th>
        </tr></thead>
        <tbody>
          {rows.map((r,ri)=>(
            <tr key={ri}>
              <td style={{ ...nameCol, borderTop:'1px solid #f5f5f5' }} title={`${r.s.name}${r.s.spv?` · ${r.s.spv}`:''}`}>
                <span onClick={()=>onPick(r.s)} style={{ cursor:'pointer', color:'#d31137', fontWeight:600 }}>{r.s.name}</span>
                {r.s.spv && <span style={{ color:'#aaa', fontSize:10, marginLeft:6 }}>{r.s.spv.replace('SPV ','')}</span>}
              </td>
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
          <td style={{ ...foot, left:0, zIndex:3, textAlign:'left', padding:'7px 10px', fontWeight:700 }}>Total / bulan</td>
          {monthTotals.map((v,i)=><td key={i} title={formatRupiah(v)} style={{ ...foot, opacity:faded(i)?0.45:1 }}>{v>0?formatRupiahShort(v):'–'}</td>)}
          <td title={formatRupiah(grand)} style={{ ...foot, background:'#d31137', fontWeight:700 }}>{formatRupiahShort(grand)}</td>
        </tr></tfoot>
      </table>
    </div>
  )
}

function MonthPicker({ avail, selected, onChange }) {
  const [open, setOpen] = useState(false)
  const ref = useRef(null)
  useEffect(() => {
    const h = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', h); return () => document.removeEventListener('mousedown', h)
  }, [])
  const toggle = (m) => onChange(selected.includes(m) ? selected.filter(x=>x!==m) : [...selected, m])
  const summary = !selected.length ? 'Pilih bulan ▾' : `${[...selected].sort((a,b)=>a-b).map(m=>MONTHS[m-1]).join(', ')} ▾`
  return (
    <div ref={ref} style={{ position:'relative' }}>
      <button onClick={()=>setOpen(o=>!o)} style={{ border:'1px solid #ddd', borderRadius:6, padding:'5px 9px', fontSize:12.5,
        background: selected.length ? '#fdecef' : '#fff', cursor:'pointer', maxWidth:220, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>{summary}</button>
      {open && (
        <div style={{ position:'absolute', top:'110%', left:0, zIndex:200, background:'#fff', border:'1px solid #e5e7eb', borderRadius:8,
          boxShadow:'0 6px 20px rgba(0,0,0,0.12)', padding:8, display:'grid', gridTemplateColumns:'repeat(3, 64px)', gap:4 }}>
          {MONTHS.map((lbl, i) => { const m = i + 1, has = avail.includes(m), on = selected.includes(m)
            return <button key={m} onClick={()=>toggle(m)} title={has ? '' : 'belum ada data'}
              style={{ padding:'5px 0', fontSize:12, borderRadius:5, cursor:'pointer', border:'1px solid '+(on?'#d31137':'#e5e5e5'),
                background: on ? '#d31137' : '#fff', color: on ? '#fff' : has ? '#333' : '#bbb' }}>{lbl}</button> })}
          <button onClick={()=>onChange([])} style={{ gridColumn:'1 / -1', fontSize:11, color:'#888', background:'none', border:'none', cursor:'pointer', marginTop:2 }}>kosongkan</button>
        </div>
      )}
    </div>
  )
}

function SalesDrawer({ s, channels, initYear, onClose }) {
  const [year, setYear] = useState(initYear || null)
  const [d, setD] = useState(null)
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    setLoading(true)
    const y = year || new Date().getFullYear()
    getSalespersonMonths(s.slp_name, y, channels)
      .then(r => { setD(r); if (!year) setYear(r.year) }).catch(()=>setD(null)).finally(()=>setLoading(false))
  }, [s.slp_name, year, channels])

  const Bar3 = ({ label, val, raw }) => (
    <div style={{ marginBottom:7 }}>
      <div style={{ display:'flex', justifyContent:'space-between', fontSize:11, marginBottom:2 }}>
        <span style={{ color:'#666' }}>{label}</span>
        <span style={{ fontWeight:600 }}>{val==null?'-':`${val}`}{raw?<span style={{color:'#aaa',fontWeight:400}}> · {raw}</span>:''}</span>
      </div>
      <div style={{ height:6, background:'#eee', borderRadius:3, overflow:'hidden' }}>
        <div style={{ width:`${Math.max(0,Math.min(val||0,100))}%`, height:'100%', background:gradeColor(s.grade) }} />
      </div>
    </div>
  )

  const DrawerTooltip = ({ active, payload }) => {
    if (!active || !payload?.length) return null
    const p = payload[0].payload
    const contribs = d?.contributors?.[p.bulan] || []
    return (
      <div style={{ background:'#1a1a1a', color:'#fff', borderRadius:8, padding:'10px 12px', fontSize:11.5, maxWidth:260 }}>
        <div style={{ fontWeight:700, marginBottom:3 }}>{p.label} {d?.year}</div>
        <div>Revenue: <b>{formatRupiah(p.revenue)}</b></div>
        <div style={{ color:'#bbb' }}>Target: {formatRupiah(p.target)} {p.pct!=null&&`· ${p.pct}%`}</div>
        <div style={{ color: p.mom==null?'#bbb':p.mom>=0?'#4ade80':'#f87171' }}>MoM: {p.mom==null?'—':`${p.mom>0?'▲':'▼'}${Math.abs(p.mom)}%`}</div>
        {contribs.length>0 && <div style={{ marginTop:6, borderTop:'1px solid #444', paddingTop:5 }}>
          <div style={{ color:'#999', fontSize:10, marginBottom:2 }}>Penyumbang teratas</div>
          {contribs.map((c,i)=>(<div key={i} style={{ display:'flex', justifyContent:'space-between', gap:10 }}>
            <span style={{ overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>{c.customer_name}</span>
            <span style={{ color:'#ddd' }}>{formatRupiahShort(c.revenue)}</span></div>))}
        </div>}
      </div>
    )
  }

  const kpi = [
    ['Revenue', formatRupiahShort(s.revenue)], ['Target', s.target?formatRupiahShort(s.target):'-'],
    ['% Ach', s.pct!=null?`${s.pct}%`:'-'], ['Gap', s.gap!=null?formatRupiahShort(s.gap):'-'],
    ['Bills', formatNumber(s.bills)], ['Growth AOV', s.aov_growth!=null?`${s.aov_growth>0?'▲':'▼'}${Math.abs(s.aov_growth)}%`:'-'],
    ['Customer', `${s.n_aktif_r??'?'}/${s.n_dipegang??'?'} aktif`], ['% Customer Aktif', s.pct_active!=null?`${s.pct_active}%`:'-'],
    ['Retensi YoY', s.retention_rate!=null?`${Math.round(s.retention_rate*100)}%`:'-'], ['Churn', s.churn_rate!=null?`${Math.round(s.churn_rate*100)}%`:'-'],
  ]

  // --- Matriks revenue: customer (baris) × bulan (kolom) ---
  const Matrix = () => {
    if (!d?.matrix?.length) return <div style={{ color:'#999', fontSize:12, padding:'24px 0', textAlign:'center' }}>Tidak ada data untuk filter ini.</div>
    const maxCell = Math.max(1, ...d.matrix.flatMap(r => r.months))
    const th = { position:'sticky', top:0, zIndex:2, background:'#f4f4f5', padding:'7px 8px', fontSize:10.5, fontWeight:700, color:'#666', textAlign:'right', whiteSpace:'nowrap' }
    const nameCol = { position:'sticky', left:0, zIndex:1, background:'#fff', padding:'6px 10px', fontSize:11.5, whiteSpace:'nowrap', maxWidth:200, overflow:'hidden', textOverflow:'ellipsis', borderRight:'1px solid #eee' }
    const cell = { padding:'6px 8px', fontSize:11.5, textAlign:'right', fontVariantNumeric:'tabular-nums', whiteSpace:'nowrap' }
    return (
      <div style={{ overflow:'auto', maxHeight:'68vh', border:'1px solid #eee', borderRadius:10 }}>
        <table style={{ borderCollapse:'separate', borderSpacing:0, width:'100%' }}>
          <thead>
            <tr>
              <th style={{ ...th, left:0, zIndex:3, textAlign:'left', background:'#f4f4f5' }}>Customer</th>
              {MONTHS.map((m,i)=><th key={i} style={th}>{m}</th>)}
              <th style={{ ...th, color:'#d31137' }}>Total</th>
            </tr>
          </thead>
          <tbody>
            {d.matrix.map((r,ri)=>(
              <tr key={ri} style={{ borderTop:'1px solid #f5f5f5' }}>
                <td style={nameCol} title={r.customer_name}>{r.customer_name}
                  {r.status==='Follow Up'&&<span style={{ marginLeft:5, fontSize:9, fontWeight:700, color:'#b45309' }}>Follow Up</span>}{r.status==='Hilang'&&<span style={{ marginLeft:5, fontSize:9, color:'#999' }}>Hilang</span>}
                  {r.status==='Lost'&&<span style={{ marginLeft:5, fontSize:9, color:'#bbb' }}>lost</span>}
                </td>
                {r.months.map((v,mi)=>{
                  const a = v>0 ? 0.06 + 0.5*(v/maxCell) : 0
                  return <td key={mi} style={{ ...cell, background: v>0?`rgba(211,17,55,${a})`:'transparent', color: v>0?'#222':'#ddd' }}
                    title={v>0?formatRupiah(v):'0'}>{v>0?formatRupiahShort(v):'–'}</td>
                })}
                <td style={{ ...cell, fontWeight:700, background:'#fafafa' }} title={formatRupiah(r.total)}>{formatRupiahShort(r.total)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <td style={{ position:'sticky', left:0, bottom:0, zIndex:3, background:'#1a1a1a', color:'#fff', padding:'7px 10px', fontSize:11, fontWeight:700 }}>Total / bulan</td>
              {(d.month_totals||[]).map((v,i)=>(
                <td key={i} style={{ position:'sticky', bottom:0, background:'#1a1a1a', color:'#fff', padding:'7px 8px', fontSize:11, fontWeight:600, textAlign:'right', fontVariantNumeric:'tabular-nums', whiteSpace:'nowrap' }} title={formatRupiah(v)}>{v>0?formatRupiahShort(v):'–'}</td>
              ))}
              <td style={{ position:'sticky', bottom:0, background:'#d31137', color:'#fff', padding:'7px 8px', fontSize:11, fontWeight:700, textAlign:'right', whiteSpace:'nowrap' }} title={formatRupiah((d.month_totals||[]).reduce((a,b)=>a+b,0))}>{formatRupiahShort((d.month_totals||[]).reduce((a,b)=>a+b,0))}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    )
  }

  return (
    <div onClick={onClose} style={{ position:'fixed', inset:0, background:'rgba(0,0,0,0.3)', zIndex:300 }}>
      <div onClick={e=>e.stopPropagation()} style={{ position:'absolute', top:0, right:0, bottom:0, width:'min(1140px, 96vw)', background:'#fff', boxShadow:'-4px 0 24px rgba(0,0,0,0.18)', padding:20, overflowY:'auto' }}>
        <div style={{ display:'flex', justifyContent:'space-between', alignItems:'flex-start', marginBottom:14 }}>
          <div>
            <div style={{ fontSize:18, fontWeight:700 }}>{s.name}</div>
            <div style={{ fontSize:11.5, color:'#888' }}>{s.spv?.replace('SPV ','SPV ')||'Tanpa SPV'} · {s.customers} customer</div>
          </div>
          <button onClick={onClose} style={{ border:'none', background:'none', fontSize:18, cursor:'pointer', color:'#999' }}>✕</button>
        </div>

        <div style={{ display:'flex', gap:20, flexWrap:'wrap', alignItems:'flex-start' }}>
          {/* KIRI — Matriks customer × bulan (fokus CEO) */}
          <div style={{ flex:'1 1 560px', minWidth:0 }}>
            <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:4, gap:10 }}>
              <div style={{ fontSize:14, fontWeight:700 }}>Revenue per customer × bulan</div>
              <div style={{ display:'flex', gap:8, alignItems:'center' }}>
                <select value={year||''} onChange={e=>setYear(Number(e.target.value))} style={{ fontSize:12, padding:'3px 6px', borderRadius:6, border:'1px solid #ddd' }}>
                  {(d?.years_available||[year]).filter(Boolean).map(y=><option key={y} value={y}>{y}</option>)}
                </select>
                {d?.matrix?.length>0 && <button onClick={()=>downloadCSV(d.matrix.map(r=>({Customer:r.customer_name, ...Object.fromEntries(MONTHS.map((m,i)=>[m, r.months[i]])), Total:r.total})), `matriks_${s.name}_${year}.csv`)} style={{ fontSize:11.5, padding:'4px 10px', borderRadius:6, border:'1px solid #ddd', background:'#fff', cursor:'pointer' }}>↓ CSV</button>}
              </div>
            </div>
            <div style={{ fontSize:10.5, color:'#aaa', marginBottom:8 }}>Baris = customer (urut total). Kolom = bulan. Warna makin pekat = nominal makin besar. Baris terakhir = total per bulan. Geser untuk lihat semua.</div>
            {loading ? <Skeleton height={320}/> : <Matrix/>}
          </div>

          {/* KANAN — ringkasan & skor (yang sudah ada) */}
          <div style={{ flex:'1 1 320px', minWidth:0, maxWidth:400, display:'flex', flexDirection:'column', gap:0 }}>
        {/* Kartu Skor */}
        {s.score!=null ? (
          <div style={{ background:'#faf7f8', border:'1px solid #f0e6e9', borderRadius:12, padding:14, marginBottom:14 }}>
            <div style={{ display:'flex', alignItems:'center', gap:12, marginBottom:10 }}>
              <div style={{ width:54, height:54, borderRadius:12, background:gradeColor(s.grade), color:'#fff', display:'flex', flexDirection:'column', alignItems:'center', justifyContent:'center' }}>
                <div style={{ fontSize:20, fontWeight:800, lineHeight:1 }}>{s.grade}</div>
                <div style={{ fontSize:11 }}>{s.score}</div>
              </div>
              <div style={{ fontSize:11, color:'#777' }}>Skor komposit 0–100<br/>Ketercapaian 50% · % Customer Aktif 30% · AOV 20%</div>
            </div>
            <Bar3 label="Ketercapaian (vs target)" val={s.score_ach} raw={s.pct!=null?`${s.pct}%`:null} />
            <Bar3 label="% Customer Aktif (sesuai ritme)" val={s.score_active} raw={s.pct_active!=null?`${s.pct_active}%`:null} />
            <Bar3 label="AOV (persentil antar-SP)" val={s.score_aov} raw={formatRupiahShort(s.aov)} />
          </div>
        ) : (
          <div style={{ background:'#f8f8f8', borderRadius:10, padding:'10px 12px', marginBottom:14, fontSize:11.5, color:'#888' }}>
            Belum dinilai (tanpa target / bukan salesperson aktif).
          </div>
        )}

        {/* KPI */}
        <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:7, fontSize:12, marginBottom:16 }}>
          {kpi.map((x,i)=>(<div key={i} style={{ background:'#f8f8f8', borderRadius:6, padding:'6px 8px' }}>
            <div style={{ fontSize:10, color:'#888' }}>{x[0]}</div><div style={{ fontWeight:600 }}>{x[1]}</div></div>))}
        </div>

        {/* Grafik capaian MtM */}
        <div style={{ fontSize:13, fontWeight:600, marginBottom:6 }}>Capaian bulanan</div>
        <div style={{ fontSize:10.5, color:'#aaa', marginBottom:6 }}>Batang = revenue · garis = target. Arahkan kursor ke bulan untuk nilai, perubahan MoM & customer penyumbang.</div>
        {loading ? <Skeleton height={180}/> : !d || !d.monthly?.some(m=>m.revenue||m.target) ? (
          <div style={{ color:'#999', fontSize:12, padding:'20px 0', textAlign:'center' }}>Tidak ada data untuk filter ini.</div>
        ) : (
          <ResponsiveContainer width="100%" height={190}>
            <ComposedChart data={d.monthly}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" vertical={false} />
              <XAxis dataKey="label" tick={{fontSize:10,fill:'#aaa'}} />
              <YAxis hide />
              <Tooltip content={<DrawerTooltip/>} cursor={{fill:'rgba(0,0,0,0.04)'}} />
              <Bar dataKey="revenue" fill="#d31137" radius={[3,3,0,0]} />
              <Line dataKey="target" stroke="#5b6b82" strokeWidth={2} dot={false} />
            </ComposedChart>
          </ResponsiveContainer>
        )}

        {/* Customer yang dipegang */}
        {d?.customers_held?.length>0 && (
          <div style={{ marginTop:16 }}>
            <div style={{ fontSize:13, fontWeight:600, marginBottom:6 }}>Customer dipegang ({d.customers_held.length})</div>
            <div style={{ maxHeight:260, overflowY:'auto', border:'1px solid #f0f0f0', borderRadius:8 }}>
              <table style={{ width:'100%', borderCollapse:'collapse', fontSize:11.5 }}>
                <tbody>
                  {d.customers_held.slice(0,50).map((c,i)=>(
                    <tr key={i} style={{ borderBottom:'1px solid #f5f5f5' }}>
                      <td style={{ padding:'5px 8px' }}>{c.customer_name}
                        {c.status==='Follow Up'&&<span style={{ marginLeft:5, fontSize:9, fontWeight:700, color:'#b45309' }}>Follow Up</span>}{c.status==='Hilang'&&<span style={{ marginLeft:5, fontSize:9, color:'#999' }}>Hilang</span>}
                        {c.status==='Lost'&&<span style={{ marginLeft:5, fontSize:9, color:'#999' }}>lost</span>}</td>
                      <td style={{ padding:'5px 8px', textAlign:'right', color:'#666', whiteSpace:'nowrap' }}>{formatRupiahShort(c.revenue)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
          </div>{/* /kolom kanan */}
        </div>{/* /flex row */}
      </div>
    </div>
  )
}
