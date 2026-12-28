import { useState, useEffect, useRef, useCallback } from 'react'
import Card from '../components/Card'
import { uploadSales, getDataJobs, getDataJob, confirmDataJob, cancelDataJob, getDataStatus } from '../utils/api'
import { formatRupiahShort, formatNumber } from '../utils/format'

const BULAN = ['Jan','Feb','Mar','Apr','Mei','Jun','Jul','Agu','Sep','Okt','Nov','Des']
const tgl = (iso) => { if (!iso) return '-'; const [y, m, d] = String(iso).slice(0, 10).split('-'); return `${Number(d)} ${BULAN[Number(m) - 1]} ${y}` }
const waktu = (iso) => { if (!iso) return '-'; const d = new Date(iso); return `${d.getDate()} ${BULAN[d.getMonth()]} ${d.getFullYear()}, ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}` }
const ym = (k) => { const [y, m] = k.split('-'); return `${BULAN[Number(m) - 1]} ${y}` }

const STATUS = {
  queued:     { label: 'Menunggu',        bg: '#f1f1f2', fg: '#555' },
  parsing:    { label: 'Membaca file',    bg: '#eef3fb', fg: '#2c4f86' },
  applying:   { label: 'Mengganti data',  bg: '#eef3fb', fg: '#2c4f86' },
  rebuilding: { label: 'Menghitung ulang',bg: '#eef3fb', fg: '#2c4f86' },
  held:       { label: 'Ditahan',         bg: '#fff7ed', fg: '#b45309' },
  done:       { label: 'Selesai',         bg: '#ecfdf3', fg: '#15803d' },
  failed:     { label: 'Gagal',           bg: '#fdecef', fg: '#d31137' },
  cancelled:  { label: 'Dibatalkan',      bg: '#f1f1f2', fg: '#888' },
}
const ACTIVE = ['queued', 'parsing', 'applying', 'rebuilding']
const Badge = ({ s }) => { const c = STATUS[s] || STATUS.queued
  return <span style={{ fontSize: 11.5, fontWeight: 700, padding: '3px 9px', borderRadius: 20, background: c.bg, color: c.fg, whiteSpace: 'nowrap' }}>{c.label}</span> }

function JobDetail({ job, onConfirm, onCancel, busy }) {
  const r = job.report || {}
  const months = Object.keys(r.per_bulan || {})
  const chans = [...new Set(months.flatMap(m => Object.keys(r.per_bulan[m])))]
  const active = ACTIVE.includes(job.status)
  const th = { padding: '6px 8px', fontSize: 11, color: '#888', fontWeight: 600, textAlign: 'right', whiteSpace: 'nowrap', borderBottom: '1px solid #eee' }
  const td = { padding: '6px 8px', fontSize: 12, textAlign: 'right', whiteSpace: 'nowrap', borderBottom: '1px solid #f5f5f5', fontVariantNumeric: 'tabular-nums' }
  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 10 }}>
        <Badge s={job.status} />
        <span style={{ fontSize: 13, fontWeight: 600 }}>{job.filename}</span>
        <span style={{ fontSize: 12, color: '#888' }}>#{job.id} · oleh {job.uploaded_by} · {waktu(job.created_at)}</span>
      </div>
      <div style={{ fontSize: 12.5, color: job.status === 'failed' ? '#d31137' : '#555', marginBottom: 12, display: 'flex', alignItems: 'center', gap: 8, whiteSpace: 'pre-wrap' }}>
        {active && <span className="spin" style={{ width: 12, height: 12, border: '2px solid #c7d6ee', borderTopColor: '#2c4f86', borderRadius: '50%', display: 'inline-block', animation: 'spin .8s linear infinite', flexShrink: 0 }} />}
        {job.stage}
      </div>

      {job.range_from && (
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 14 }}>
          {[['Rentang yang diganti', `${tgl(job.range_from)} – ${tgl(job.range_to)}`],
            ['Baris dipakai', formatNumber(job.n_rows)],
            ['Baris dilewati', `${formatNumber(job.n_skipped)} (canceled / nilai 0)`],
            ...(r.inserted != null ? [['Data lama diganti', `${formatNumber(r.deleted)} → ${formatNumber(r.inserted)} baris`]] : [])].map(([k, v]) => (
            <div key={k} style={{ background: '#fafafa', border: '1px solid #eee', borderRadius: 8, padding: '7px 11px' }}>
              <div style={{ fontSize: 10.5, color: '#888' }}>{k}</div>
              <div style={{ fontSize: 13, fontWeight: 600 }}>{v}</div>
            </div>))}
        </div>
      )}

      {job.status === 'held' && (
        <div style={{ background: '#fff7ed', border: '1px solid #fed7aa', borderRadius: 10, padding: '12px 14px', marginBottom: 14 }}>
          <div style={{ fontSize: 13.5, fontWeight: 700, color: '#b45309', marginBottom: 4 }}>Upload ditahan, data lama masih dipakai</div>
          <div style={{ fontSize: 12.5, color: '#7c4a10', marginBottom: 10 }}>
            Revenue di bawah ini turun lebih dari 10% dibanding data sebelumnya pada tanggal yang sama. Biasanya ini tanda file tidak lengkap
            (misalnya ada sheet atau channel yang tidak ikut). Kalau penurunannya memang benar, misalnya karena pembatalan nota, silakan lanjutkan.
          </div>
          <table style={{ borderCollapse: 'collapse', width: '100%', marginBottom: 12, background: '#fff', borderRadius: 6 }}>
            <thead><tr><th style={{ ...th, textAlign: 'left' }}>Bulan</th><th style={{ ...th, textAlign: 'left' }}>Channel</th><th style={th}>Data lama</th><th style={th}>File baru</th><th style={th}>Perubahan</th></tr></thead>
            <tbody>{(r.drops || []).map((d, i) => (
              <tr key={i}><td style={{ ...td, textAlign: 'left' }}>{ym(d.bulan)}</td><td style={{ ...td, textAlign: 'left' }}>{d.channel}</td>
                <td style={td}>{formatRupiahShort(d.lama)}</td><td style={td}>{formatRupiahShort(d.baru)}</td>
                <td style={{ ...td, color: '#d31137', fontWeight: 700 }}>{d.persen}%</td></tr>))}</tbody>
          </table>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button disabled={busy} onClick={onCancel} style={{ padding: '8px 14px', borderRadius: 8, border: '1px solid #ddd', background: '#fff', cursor: 'pointer', fontSize: 13, fontWeight: 600 }}>Batalkan, saya cek filenya dulu</button>
            <button disabled={busy} onClick={onConfirm} style={{ padding: '8px 14px', borderRadius: 8, border: 'none', background: '#b45309', color: '#fff', cursor: 'pointer', fontSize: 13, fontWeight: 600 }}>Tetap lanjutkan</button>
          </div>
        </div>
      )}

      {(r.warnings || []).length > 0 && (
        <div style={{ marginBottom: 14 }}>
          <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 6 }}>Perlu diperhatikan</div>
          {r.warnings.map((w, i) => (
            <details key={i} style={{ background: '#fafafa', border: '1px solid #eee', borderRadius: 8, padding: '8px 11px', marginBottom: 6 }}>
              <summary style={{ fontSize: 12.5, cursor: w.isi?.length ? 'pointer' : 'default' }}>{w.judul}</summary>
              {w.isi?.length > 0 && <div style={{ fontSize: 12, color: '#555', marginTop: 6, lineHeight: 1.6 }}>{w.isi.join(' · ')}</div>}
            </details>))}
        </div>
      )}

      {months.length > 0 && (
        <div>
          <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 6 }}>Isi file per bulan & channel</div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ borderCollapse: 'collapse', width: '100%' }}>
              <thead><tr><th style={{ ...th, textAlign: 'left' }}>Bulan</th>{chans.map(c => <th key={c} style={th}>{c}</th>)}<th style={th}>Total</th></tr></thead>
              <tbody>{months.map(m => { const row = r.per_bulan[m]; const tot = Object.values(row).reduce((a, b) => a + b, 0)
                return <tr key={m}><td style={{ ...td, textAlign: 'left' }}>{ym(m)}</td>{chans.map(c => <td key={c} style={td}>{row[c] ? formatRupiahShort(row[c]) : '–'}</td>)}
                  <td style={{ ...td, fontWeight: 700 }}>{formatRupiahShort(tot)}</td></tr> })}</tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}

export default function Upload() {
  const [jobs, setJobs] = useState([])
  const [status, setStatus] = useState(null)
  const [sel, setSel] = useState(null)          // job yang ditampilkan detailnya
  const [prog, setProg] = useState(null)        // % pengiriman file
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)
  const inputRef = useRef()

  const refresh = useCallback(async (focusId) => {
    try {
      const [list, st] = await Promise.all([getDataJobs(), getDataStatus()])
      setJobs(list); setStatus(st)
      const id = focusId ?? sel?.id ?? list[0]?.id
      if (id) setSel(await getDataJob(id))
    } catch (e) { setErr(e?.response?.data?.detail || 'Gagal memuat riwayat upload.') }
  }, [sel?.id])

  useEffect(() => { refresh() }, [])          // eslint-disable-line react-hooks/exhaustive-deps

  // pantau terus selama ada upload yang sedang berjalan
  useEffect(() => {
    if (!sel || !ACTIVE.includes(sel.status)) return
    const t = setInterval(() => refresh(sel.id), 2500)
    return () => clearInterval(t)
  }, [sel, refresh])

  const send = async (f) => {
    if (!f) return
    if (!/\.(csv|xlsx)$/i.test(f.name)) { setErr('Format file harus .csv atau .xlsx'); return }
    setErr(''); setProg(0)
    try {
      const job = await uploadSales(f, setProg)
      setProg(null); await refresh(job.id)
    } catch (e) {
      setProg(null); setErr(e?.response?.data?.detail || 'Upload gagal. Periksa koneksi lalu coba lagi.')
    }
  }
  const act = async (fn) => {
    setBusy(true); setErr('')
    try { const j = await fn(sel.id); await refresh(j.id) } catch (e) { setErr(e?.response?.data?.detail || 'Gagal.') }
    setBusy(false)
  }
  const running = jobs.some(j => ACTIVE.includes(j.status))

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14, maxWidth: 1100 }}>
      <style>{'@keyframes spin{to{transform:rotate(360deg)}}'}</style>
      <div>
        <div style={{ fontSize: 18, fontWeight: 700 }}>Upload Data Penjualan</div>
        <div style={{ fontSize: 12.5, color: '#777', marginTop: 2 }}>
          {status?.data_sampai
            ? <>Data di dashboard saat ini sampai <b style={{ color: '#333' }}>{tgl(status.data_sampai)}</b>
                {status.upload_terakhir && <> · upload terakhir oleh {status.upload_terakhir.uploaded_by}, {waktu(status.upload_terakhir.finished_at)}</>}</>
            : 'Belum ada data penjualan di server.'}
        </div>
      </div>

      <Card style={{ padding: 18 }}>
        <div onDragOver={e => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
          onDrop={e => { e.preventDefault(); setDrag(false); send(e.dataTransfer.files?.[0]) }}
          onClick={() => !running && prog == null && inputRef.current?.click()}
          style={{ border: `2px dashed ${drag ? '#d31137' : '#ddd'}`, borderRadius: 12, padding: '28px 16px', textAlign: 'center',
            background: drag ? '#fdecef' : '#fcfcfc', cursor: running || prog != null ? 'not-allowed' : 'pointer', opacity: running ? 0.6 : 1 }}>
          <input ref={inputRef} type="file" accept=".csv,.xlsx" style={{ display: 'none' }} onChange={e => { send(e.target.files?.[0]); e.target.value = '' }} />
          <div style={{ fontSize: 14, fontWeight: 600 }}>{prog != null ? `Mengirim file... ${prog}%` : running ? 'Masih ada upload yang sedang diproses' : 'Klik atau seret file tarikan SAP ke sini'}</div>
          <div style={{ fontSize: 12, color: '#888', marginTop: 4 }}>Format .csv atau .xlsx, dengan kolom seperti tarikan SAP biasanya</div>
          {prog != null && <div style={{ height: 6, background: '#eee', borderRadius: 3, marginTop: 12, overflow: 'hidden', maxWidth: 360, marginInline: 'auto' }}>
            <div style={{ width: `${prog}%`, height: '100%', background: '#d31137', transition: 'width .2s' }} /></div>}
        </div>
        <div style={{ fontSize: 12, color: '#666', marginTop: 12, lineHeight: 1.6 }}>
          Data di dashboard pada <b>rentang tanggal file</b> (mulai tanggal 1 bulan pertamanya) akan <b>diganti</b> dengan isi file, jadi upload ulang file yang sama tidak membuat data dobel.
          Disarankan file berisi <b>3 bulan terakhir</b> agar perubahan status nota dari SAP ikut terbarui.
          Kalau revenue suatu channel turun lebih dari 10% dibanding data sebelumnya, upload otomatis ditahan untuk dicek dulu.
        </div>
        {err && <div style={{ marginTop: 10, fontSize: 12.5, color: '#d31137' }}>{err}</div>}
      </Card>

      {sel && <Card style={{ padding: 18 }}>
        <JobDetail job={sel} busy={busy} onConfirm={() => act(confirmDataJob)} onCancel={() => act(cancelDataJob)} />
      </Card>}

      <Card style={{ padding: 18 }}>
        <div style={{ fontSize: 14, fontWeight: 700, marginBottom: 2 }}>Riwayat upload</div>
        <div style={{ fontSize: 12, color: '#888', marginBottom: 10 }}>Klik salah satu baris untuk melihat detailnya.</div>
        {!jobs.length ? <div style={{ fontSize: 12.5, color: '#999', padding: '14px 0' }}>Belum ada riwayat upload.</div> : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ borderCollapse: 'collapse', width: '100%' }}>
              <thead><tr>{['#', 'Waktu', 'File', 'Oleh', 'Rentang', 'Baris', 'Status'].map((h, i) => (
                <th key={h} style={{ padding: '6px 8px', fontSize: 11, color: '#888', fontWeight: 600, textAlign: i === 5 ? 'right' : 'left', borderBottom: '1px solid #eee', whiteSpace: 'nowrap' }}>{h}</th>))}</tr></thead>
              <tbody>{jobs.map(j => (
                <tr key={j.id} onClick={() => refresh(j.id)} style={{ cursor: 'pointer', background: sel?.id === j.id ? '#fafafa' : 'transparent' }}>
                  {[j.id, waktu(j.created_at), j.filename, j.uploaded_by, j.range_from ? `${tgl(j.range_from)} – ${tgl(j.range_to)}` : '-', j.n_rows != null ? formatNumber(j.n_rows) : '-'].map((v, i) => (
                    <td key={i} style={{ padding: '7px 8px', fontSize: 12.5, borderBottom: '1px solid #f5f5f5', textAlign: i === 5 ? 'right' : 'left', whiteSpace: 'nowrap', maxWidth: i === 2 ? 220 : undefined, overflow: 'hidden', textOverflow: 'ellipsis' }}>{v}</td>))}
                  <td style={{ padding: '7px 8px', borderBottom: '1px solid #f5f5f5' }}><Badge s={j.status} /></td>
                </tr>))}</tbody>
            </table>
          </div>)}
      </Card>
    </div>
  )
}
