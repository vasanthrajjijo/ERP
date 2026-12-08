import { useEffect, useMemo, useState } from 'react'
import api, { money } from '../api'
import { useAuth } from '../auth'
import { useI18n } from '../i18n'
import { useFeedback } from '../components/FeedbackContext'
import { PageHeader, Spinner, Chip, StatCard, Modal, Field, Avatar, EmptyState } from '../components/ui'
import DataTable from '../components/DataTable'
import QrCodeSvg from '../components/QrCodeSvg'
import { getQueuedAttendanceForDate, getQueuedWorkLogs } from '../utils/offlineQueue'

const SKILLS = [
  'Handloom Weaving',
  'Terracotta Pottery',
  'Bamboo & Cane Craft',
  'Natural Dyeing',
  'Finishing & QC',
]

const WAGE_MODELS = ['Hybrid', 'Daily', 'Piece-Rate']

const ATT_TONE = {
  Present: 'success',
  'Half-Day': 'warning',
  Absent: 'danger',
}

const PAY_TONE = {
  Draft: 'neutral',
  Approved: 'info',
  Paid: 'success',
}

const BLANK_ARTISAN = {
  name: '',
  phone: '',
  village_cluster: 'Kanchipuram Handloom Cluster',
  work_center_id: '',
  primary_skill: 'Handloom Weaving',
  wage_model: 'Hybrid',
  daily_rate: 450,
  piece_rate_default: 80,
  upi_id: '',
  status: 'Active',
}

export default function Artisans() {
  const { can } = useAuth()
  const { t } = useI18n()
  const { toast } = useFeedback()
  const canEdit = can('Artisans', 'create') || can('Manufacturing', 'create')
  const canPay = can('Artisans', 'approve') || can('Manufacturing', 'approve')

  const todayStr = new Date().toISOString().slice(0, 10)
  const twoWeeksAgo = new Date(Date.now() - 14 * 86400000).toISOString().slice(0, 10)

  const [tab, setTab] = useState('directory') // directory | attendance | payroll
  const [artisans, setArtisans] = useState(null)
  const [wcs, setWcs] = useState([])
  const [mos, setMos] = useState([])
  const [attDate, setAttDate] = useState(todayStr)
  const [attRows, setAttRows] = useState([])
  const [workLogs, setWorkLogs] = useState([])
  const [payouts, setPayouts] = useState([])
  const [clusterFilter, setClusterFilter] = useState('All')

  // Modals
  const [artModal, setArtModal] = useState(null)
  const [logModal, setLogModal] = useState(false)
  const [logForm, setLogForm] = useState({
    artisan_id: '', mo_id: '', work_order_id: '', work_date: todayStr,
    units_completed: 1, defective_units: 0, piece_rate_applied: '', notes: '',
  })
  const [payRange, setPayRange] = useState({ period_start: twoWeeksAgo, period_end: todayStr })
  const [payModal, setPayModal] = useState(null)
  const [payMethod, setPayMethod] = useState('UPI')
  const [slipModal, setSlipModal] = useState(null)
  const [upiModal, setUpiModal] = useState(null)
  const [fieldNote, setFieldNote] = useState('')
  const [parsedNote, setParsedNote] = useState(null)
  const [parsingNote, setParsingNote] = useState(false)
  const [queuedAtt, setQueuedAtt] = useState([])
  const [queuedLogs, setQueuedLogs] = useState([])
  const [busy, setBusy] = useState(false)

  const refreshQueueSnapshot = (d = attDate) => {
    setQueuedAtt(getQueuedAttendanceForDate(d))
    setQueuedLogs(getQueuedWorkLogs())
  }

  const loadAll = async () => {
    try {
      const [aRes, wcRes, moRes, attRes, wlRes, pRes] = await Promise.all([
        api.get('/artisans'),
        api.get('/work-centers').catch(() => ({ data: [] })),
        api.get('/manufacturing-orders').catch(() => ({ data: [] })),
        api.get(`/artisans/attendance?att_date=${attDate}`),
        api.get('/artisans/work-logs'),
        api.get('/artisans/payouts'),
      ])
      setArtisans(aRes.data)
      setWcs(wcRes.data)
      setMos(moRes.data)
      setAttRows(attRes.data.records || [])
      setWorkLogs(wlRes.data)
      setPayouts(pRes.data)
    } catch (e) {
      toast(e.response?.data?.detail || 'Failed to load artisan cluster data', 'danger')
    }
  }

  useEffect(() => {
    loadAll()
    refreshQueueSnapshot(attDate)
    const onQueueChange = () => refreshQueueSnapshot(attDate)
    const onSynced = () => {
      refreshQueueSnapshot(attDate)
      loadAll()
    }
    window.addEventListener('svana:queue-change', onQueueChange)
    window.addEventListener('svana:queue-synced', onSynced)
    return () => {
      window.removeEventListener('svana:queue-change', onQueueChange)
      window.removeEventListener('svana:queue-synced', onSynced)
    }
  }, [])

  useEffect(() => {
    refreshQueueSnapshot(attDate)
    api.get(`/artisans/attendance?att_date=${attDate}`)
      .then((r) => setAttRows(r.data.records || []))
      .catch(() => {})
  }, [attDate])

  const clusters = useMemo(() => {
    if (!artisans) return ['All']
    const set = new Set(artisans.map((a) => a.village_cluster).filter(Boolean))
    return ['All', ...Array.from(set)]
  }, [artisans])

  const filteredArtisans = useMemo(() => {
    if (!artisans) return []
    if (clusterFilter === 'All') return artisans
    return artisans.filter((a) => a.village_cluster === clusterFilter)
  }, [artisans, clusterFilter])

  const mergedAttRows = useMemo(() => {
    const qMap = {}
    for (const q of queuedAtt) {
      for (const rec of q.payload?.records || []) {
        qMap[rec.artisan_id] = rec
      }
    }
    return attRows.map((r) => (
      qMap[r.artisan_id]
        ? { ...r, status: qMap[r.artisan_id].status, shift: qMap[r.artisan_id].shift, queuedOffline: true }
        : r
    ))
  }, [attRows, queuedAtt])

  const displayWorkLogs = useMemo(() => {
    const aMap = Object.fromEntries((artisans || []).map((a) => [a.id, a]))
    const mMap = Object.fromEntries((mos || []).map((m) => [m.id, m]))
    const optimistic = queuedLogs.slice().reverse().map((q) => {
      const p = q.payload || {}
      const art = aMap[p.artisan_id]
      const mo = mMap[p.mo_id]
      const rate = p.piece_rate_applied ?? art?.piece_rate_default ?? 0
      return {
        id: `offline-${q.id}`,
        queuedOffline: true,
        work_date: p.work_date || todayStr,
        artisan: art?.name || `Artisan #${p.artisan_id}`,
        mo_reference: mo?.reference || `MO #${p.mo_id}`,
        product: mo?.finished_product || 'Craft Batch',
        operation: 'Queued Local Sync',
        units_completed: p.units_completed,
        defective_units: p.defective_units || 0,
        gross_piece_earnings: Number(p.units_completed || 0) * Number(rate || 0),
      }
    })
    return [...optimistic, ...workLogs]
  }, [queuedLogs, workLogs, artisans, mos, todayStr])

  const fairWageStats = useMemo(() => {
    const WAGE_FLOOR = 400
    const paidTotal = payouts.filter((p) => p.status === 'Paid').reduce((s, p) => s + (p.net_payable || 0), 0)
    const totalDays = payouts.reduce((s, p) => s + (p.days_worked || 0), 0)
    const totalWages = payouts.reduce((s, p) => s + (p.net_payable || 0), 0)
    const avgDaily = totalDays > 0 ? Math.round(totalWages / totalDays) : 0
    const zeroDefectEligible = payouts.filter((p) => (p.defective_units || 0) === 0 && (p.units_produced || 0) > 0).length
    return { paidTotal, avgDaily, wageFloor: WAGE_FLOOR, zeroDefectEligible }
  }, [payouts])

  const kpis = useMemo(() => {
    const active = (artisans || []).filter((a) => a.status === 'Active')
    const presentToday = mergedAttRows.filter((r) => (r.recorded || r.queuedOffline) && r.status !== 'Absent').length
    const totalUnits = displayWorkLogs.reduce((s, w) => s + (w.units_completed || 0), 0)
    const pendingWages = payouts.filter((p) => p.status !== 'Paid').reduce((s, p) => s + (p.net_payable || 0), 0)
    return { total: active.length, presentToday, totalUnits, pendingWages }
  }, [artisans, mergedAttRows, displayWorkLogs, payouts])

  if (!artisans) return <Spinner />

  const saveArtisan = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const payload = {
        ...artModal,
        work_center_id: artModal.work_center_id ? Number(artModal.work_center_id) : null,
        daily_rate: Number(artModal.daily_rate),
        piece_rate_default: Number(artModal.piece_rate_default),
      }
      if (artModal.id) {
        await api.put(`/artisans/${artModal.id}`, payload)
        toast(`Updated ${artModal.name}`, 'success')
      } else {
        await api.post('/artisans', payload)
        toast(`Added artisan ${artModal.name}`, 'success')
      }
      setArtModal(null)
      loadAll()
    } catch (err) {
      toast(err.response?.data?.detail || 'Failed to save artisan', 'danger')
    } finally {
      setBusy(false)
    }
  }

  const setAttStatus = (artisanId, status) => {
    setAttRows((prev) => prev.map((r) => (
      r.artisan_id === artisanId
        ? { ...r, status, shift: status === 'Half-Day' ? 'Half Day' : 'Full Day' }
        : r
    )))
  }

  const saveBulkAttendance = async () => {
    setBusy(true)
    try {
      const res = await api.post('/artisans/attendance/bulk', {
        date: attDate,
        records: mergedAttRows.map((r) => ({
          artisan_id: r.artisan_id,
          shift: r.shift || 'Full Day',
          status: r.status,
          notes: r.notes || '',
        })),
      })
      if (res.data?.queued_offline) {
        refreshQueueSnapshot(attDate)
        toast(`Attendance for ${attDate} queued offline — will sync when reconnected`, 'warning')
      } else {
        toast(`Saved cluster attendance for ${attDate}`, 'success')
        loadAll()
      }
    } catch (err) {
      toast(err.response?.data?.detail || 'Failed to save attendance', 'danger')
    } finally {
      setBusy(false)
    }
  }

  const selectedMo = mos.find((m) => m.id === Number(logForm.mo_id))

  const saveWorkLog = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const res = await api.post('/artisans/work-logs', {
        artisan_id: Number(logForm.artisan_id),
        mo_id: Number(logForm.mo_id),
        work_order_id: logForm.work_order_id ? Number(logForm.work_order_id) : null,
        work_date: logForm.work_date,
        units_completed: Number(logForm.units_completed),
        defective_units: Number(logForm.defective_units || 0),
        piece_rate_applied: logForm.piece_rate_applied === '' ? null : Number(logForm.piece_rate_applied),
        notes: logForm.notes,
      })
      setLogModal(false)
      if (res.data?.queued_offline) {
        refreshQueueSnapshot(attDate)
        toast('Work log queued offline — will sync automatically when online', 'warning')
      } else {
        toast('Production output logged', 'success')
        loadAll()
      }
    } catch (err) {
      toast(err.response?.data?.detail || 'Failed to log work', 'danger')
    } finally {
      setBusy(false)
    }
  }

  const parseNote = async (e) => {
    e.preventDefault()
    if (!fieldNote.trim()) return
    setParsingNote(true)
    try {
      const { data } = await api.post('/ai/parse-field-note', { note: fieldNote, default_date: attDate })
      setParsedNote(data)
    } catch (err) {
      toast(err.response?.data?.detail || 'Could not parse field note', 'danger')
    } finally {
      setParsingNote(false)
    }
  }

  const startVoiceDictation = () => {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SpeechRec) {
      toast('Voice dictation not supported in this browser — type note directly', 'info')
      return
    }
    const rec = new SpeechRec()
    rec.lang = 'en-IN'
    rec.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript
      if (transcript) setFieldNote(transcript)
    }
    rec.onerror = () => toast('Microphone unavailable', 'warning')
    rec.start()
  }

  const confirmParsedNote = async () => {
    if (!parsedNote) return
    setBusy(true)
    try {
      if (parsedNote.intent === 'attendance_bulk') {
        const res = await api.post('/artisans/attendance/bulk', {
          date: parsedNote.payload.date,
          records: parsedNote.payload.records.map((r) => ({
            artisan_id: r.artisan_id,
            shift: r.shift,
            status: r.status,
            notes: r.notes,
          })),
        })
        if (res.data?.queued_offline) {
          refreshQueueSnapshot(parsedNote.payload.date)
          toast('Parsed attendance queued offline', 'warning')
        } else {
          toast(`Saved attendance for ${parsedNote.payload.records.length} artisan(s)`, 'success')
          loadAll()
        }
      } else {
        const p = parsedNote.payload
        const res = await api.post('/artisans/work-logs', {
          artisan_id: p.artisan_id,
          mo_id: p.mo_id,
          work_order_id: p.work_order_id || null,
          work_date: p.work_date,
          units_completed: p.units_completed,
          defective_units: p.defective_units || 0,
          piece_rate_applied: p.piece_rate_applied,
          notes: p.notes || '',
        })
        if (res.data?.queued_offline) {
          refreshQueueSnapshot(attDate)
          toast('Parsed work log queued offline', 'warning')
        } else {
          toast(`Logged ${p.units_completed} units for ${p.artisan_name}`, 'success')
          loadAll()
        }
      }
      setParsedNote(null)
      setFieldNote('')
    } catch (err) {
      toast(err.response?.data?.detail || 'Failed to apply parsed field note', 'danger')
    } finally {
      setBusy(false)
    }
  }

  const calculatePayroll = async () => {
    setBusy(true)
    try {
      const { data } = await api.post('/artisans/payouts/calculate', payRange)
      toast(`Calculated ${data.length} artisan payouts`, 'success')
      loadAll()
    } catch (err) {
      toast(err.response?.data?.detail || 'Payroll calculation failed', 'danger')
    } finally {
      setBusy(false)
    }
  }

  const confirmPayout = async () => {
    if (!payModal) return
    setBusy(true)
    try {
      await api.post(`/artisans/payouts/${payModal.id}/pay`, { payment_method: payMethod })
      toast(`Paid ${money(payModal.net_payable)} to ${payModal.artisan} via ${payMethod}`, 'success')
      setPayModal(null)
      loadAll()
    } catch (err) {
      toast(err.response?.data?.detail || 'Payment update failed', 'danger')
    } finally {
      setBusy(false)
    }
  }

  const whatsappSummary = (p) => (
    `🌿 *SVANA Rural ERP — Artisan Wage Slip*\n` +
    `Ref: ${p.reference}\n` +
    `Artisan: ${p.artisan} (${p.artisan_code})\n` +
    `Cluster: ${p.village_cluster}\n` +
    `Period: ${p.period_start} to ${p.period_end}\n` +
    `Days Worked: ${p.days_worked} (Base: ₹${p.base_wage})\n` +
    `Units Completed: ${p.units_produced} (Piece: ₹${p.piece_earnings})\n` +
    `Defect Deduction (${p.defective_units} pcs): -₹${p.defect_deduction}\n` +
    `*Net Payable: ₹${p.net_payable}* (${p.status}${p.status === 'Paid' ? ` via ${p.payment_method}` : ''})\n` +
    `— SVANA Rural ERP`
  )

  return (
    <div className="animate-fade-in pb-10">
      <PageHeader
        title={t('artisansTitle')}
        subtitle={t('artisansSub')}
        actions={canEdit && (
          <div className="flex gap-2 flex-wrap">
            <button className="btn-secondary leading-snug" onClick={() => {
              setLogForm({
                artisan_id: artisans[0]?.id || '',
                mo_id: mos[0]?.id || '',
                work_order_id: '',
                work_date: todayStr,
                units_completed: 1,
                defective_units: 0,
                piece_rate_applied: '',
                notes: '',
              })
              setLogModal(true)
            }}>
              {t('logCraftOutput')}
            </button>
            <button className="btn-primary leading-snug" onClick={() => setArtModal({ ...BLANK_ARTISAN })}>
              {t('addArtisan')}
            </button>
          </div>
        )}
      />

      {/* KPI Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 mb-6">
        <StatCard label={t('activeArtisans')} value={kpis.total} icon="🧶" tone="brand" />
        <StatCard label={t('checkedInToday')} value={kpis.presentToday} icon="✅" tone="success" />
        <StatCard label={t('loggedCraftUnits')} value={kpis.totalUnits} icon="🏺" tone="info" />
        <StatCard label={t('pendingWages')} value={money(kpis.pendingWages)} icon="💰" tone={kpis.pendingWages > 0 ? 'warning' : 'success'} />
      </div>

      {/* Smart Field Note Quick-Entry Bar */}
      {canEdit && (
        <div className="card p-4 mb-6 bg-gradient-to-r from-paper-0 to-rose-50/40 border border-burgundy-800/15">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
            <div className="flex items-center gap-2">
              <span className="text-base">🎙️</span>
              <span className="text-xs font-bold uppercase tracking-wider text-burgundy-800">{t('smartFieldNote')}</span>
              <span className="text-[11px] text-ink-400 hidden sm:inline">
                Natural English / Tanglish shorthand → instant preview
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {[
                'Kavitha Devi completed 12 woven stoles today, 1 defect',
                'Mark all Kanchipuram weavers present today',
              ].map((ex) => (
                <button
                  key={ex}
                  type="button"
                  onClick={() => setFieldNote(ex)}
                  className="text-[10px] px-2 py-0.5 rounded-full bg-white border border-line text-ink-600 hover:border-burgundy-800"
                >
                  {ex.slice(0, 36)}…
                </button>
              ))}
            </div>
          </div>
          <form onSubmit={parseNote} className="flex flex-col sm:flex-row gap-2">
            <input
              className="input flex-1 bg-white text-sm"
              value={fieldNote}
              onChange={(e) => setFieldNote(e.target.value)}
              placeholder={t('smartNotePlaceholder')}
            />
            <div className="flex gap-2">
              <button
                type="button"
                onClick={startVoiceDictation}
                className="btn-secondary text-xs px-3 leading-snug"
                title="Voice dictation"
              >
                {t('dictate')}
              </button>
              <button type="submit" className="btn-primary text-xs px-4 leading-snug" disabled={!fieldNote.trim() || parsingNote}>
                {parsingNote ? 'Parsing…' : t('parseNote')}
              </button>
            </div>
          </form>

          {parsedNote && (
            <div className="mt-3 p-3.5 rounded-xl bg-white border border-burgundy-800/25 shadow-sm space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Chip tone="info">{parsedNote.intent === 'attendance_bulk' ? 'Attendance Sheet' : 'Craft Work Log'}</Chip>
                  <span className="text-sm font-semibold text-ink-900">{parsedNote.summary}</span>
                </div>
                <span className="text-[11px] font-mono text-emerald-700">
                  {Math.round((parsedNote.confidence || 0.85) * 100)}% match
                </span>
              </div>
              {parsedNote.warnings?.length > 0 && (
                <div className="text-xs text-warning">{parsedNote.warnings.join(' · ')}</div>
              )}
              <div className="flex justify-end gap-2 pt-1">
                <button type="button" className="btn-secondary py-1 px-3 text-xs" onClick={() => setParsedNote(null)}>
                  Discard
                </button>
                <button type="button" className="btn-primary py-1 px-3 text-xs" disabled={busy} onClick={confirmParsedNote}>
                  {busy ? 'Saving…' : '✓ Confirm & Save'}
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-1 mb-6 border-b border-line/60 pb-px overflow-x-auto no-scrollbar">
        {[
          ['directory', t('tabDirectory')],
          ['attendance', t('tabAttendance')],
          ['payroll', t('tabPayroll')],
        ].map(([key, label]) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={`px-4 py-2.5 text-sm font-semibold border-b-2 transition-all whitespace-nowrap ${
              tab === key ? 'border-burgundy-800 text-burgundy-800' : 'border-transparent text-ink-500 hover:text-ink-900'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* TAB 1: DIRECTORY */}
      {tab === 'directory' && (
        <div className="space-y-4">
          <div className="flex gap-2 flex-wrap">
            {clusters.map((c) => (
              <button
                key={c}
                onClick={() => setClusterFilter(c)}
                className={`px-3 py-1.5 rounded-full text-xs font-medium border transition-all ${
                  clusterFilter === c
                    ? 'bg-burgundy-800 text-white border-burgundy-800'
                    : 'bg-paper-0 text-ink-600 border-line hover:bg-paper-50'
                }`}
              >
                {c}
              </button>
            ))}
          </div>
          <div className="card overflow-hidden">
            {filteredArtisans.length > 0 ? (
              <DataTable
                onRow={(r) => canEdit && setArtModal({ ...r, work_center_id: r.work_center_id || '' })}
                rows={filteredArtisans}
                columns={[
                  { key: 'code', label: t('reference'), mono: true },
                  {
                    key: 'name', label: t('artisanNameCol'), render: (r) => (
                      <div className="flex items-center gap-2.5">
                        <Avatar name={r.name} size="xs" />
                        <div>
                          <div className="font-semibold text-ink-900">{r.name}</div>
                          <div className="text-[11px] text-ink-400">{r.phone || r.upi_id || '—'}</div>
                        </div>
                      </div>
                    ),
                  },
                  { key: 'village_cluster', label: t('villageClusterCol') },
                  { key: 'primary_skill', label: t('primarySkillCol'), render: (r) => <Chip tone="info">{r.primary_skill}</Chip> },
                  { key: 'wage_model', label: t('methodLabel') },
                  { key: 'daily_rate', label: t('rateCol'), right: true, mono: true, render: (r) => `${money(r.daily_rate)} / ${money(r.piece_rate_default)}` },
                  { key: 'status', label: t('status'), render: (r) => <Chip tone={r.status === 'Active' ? 'success' : 'neutral'}>{t(r.status, r.status)}</Chip> },
                ]}
              />
            ) : <EmptyState title="No artisans in this cluster" type="default" />}
          </div>
        </div>
      )}

      {/* TAB 2: DAILY ATTENDANCE */}
      {tab === 'attendance' && (
        <div className="card overflow-hidden">
          <div className="px-4 py-3 bg-paper-50 border-b border-line flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="font-semibold text-ink-900">{t('clusterRollCall')}</span>
              <input type="date" className="input py-1.5 text-sm w-auto bg-white" value={attDate}
                onChange={(e) => setAttDate(e.target.value)} />
            </div>
            {canEdit && (
              <button className="btn-primary leading-snug" onClick={saveBulkAttendance} disabled={busy}>
                {busy ? 'Saving…' : t('saveAttendance')}
              </button>
            )}
          </div>
          <div className="divide-y divide-line">
            {mergedAttRows.map((r) => (
              <div key={r.artisan_id} className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-paper-50/70">
                <div className="flex items-center gap-3">
                  <Avatar name={r.name} size="sm" />
                  <div>
                    <div className="font-semibold text-ink-900">
                      {r.name} <span className="font-mono text-xs text-ink-400 ml-1">{r.code}</span>
                    </div>
                    <div className="text-xs text-ink-500">{r.village_cluster} · {r.primary_skill}</div>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {['Present', 'Half-Day', 'Absent'].map((st) => (
                    <button
                      key={st}
                      type="button"
                      disabled={!canEdit}
                      onClick={() => setAttStatus(r.artisan_id, st)}
                      className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all ${
                        r.status === st
                          ? (st === 'Present'
                            ? 'bg-success text-white border-success'
                            : st === 'Half-Day'
                              ? 'bg-warning text-white border-warning'
                              : 'bg-danger text-white border-danger')
                          : 'bg-white text-ink-500 border-line hover:bg-paper-50'
                      }`}
                    >
                      {t(st)}
                    </button>
                  ))}
                  {r.queuedOffline ? (
                    <Chip tone="warning" className="ml-1">{t('queuedOffline')}</Chip>
                  ) : (
                    <Chip tone={ATT_TONE[r.status] || 'neutral'} className="hidden md:inline-flex ml-1">
                      {r.recorded ? 'Saved' : 'Unsaved'}
                    </Chip>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 3: WORK LOGS & WAGE PAYOUTS */}
      {tab === 'payroll' && (
        <div className="space-y-6">
          {/* Fair-Wage & Skill Transparency Banner */}
          <div className="card p-4 bg-gradient-to-r from-emerald-50/80 via-white to-paper-50 border border-emerald-200 flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-emerald-100 text-emerald-800 grid place-items-center text-lg shrink-0">
                🌿
              </div>
              <div>
                <div className="text-xs font-bold uppercase tracking-wider text-emerald-800">
                  {t('fairWageBanner')}
                </div>
                <div className="text-xs text-ink-600 mt-0.5">
                  Daily Floor Benchmark: <span className="font-mono font-semibold">{money(fairWageStats.wageFloor)}/day</span>
                </div>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-5 text-sm">
              <div>
                <div className="text-[10px] uppercase tracking-wider text-ink-400 font-bold">{t('disbursedCycle')}</div>
                <div className="font-display text-xl text-emerald-800">{money(fairWageStats.paidTotal)}</div>
              </div>
              <div>
                <div className="text-[10px] uppercase tracking-wider text-ink-400 font-bold">{t('avgDailyEarnings')}</div>
                <div className="font-display text-xl text-burgundy-800 flex items-center gap-1.5">
                  {money(fairWageStats.avgDaily)}
                  {fairWageStats.avgDaily >= fairWageStats.wageFloor && (
                    <Chip tone="success" className="text-[10px]">Above Floor</Chip>
                  )}
                </div>
              </div>
              <div>
                <div className="text-[10px] uppercase tracking-wider text-ink-400 font-bold">{t('zeroDefectBonus')}</div>
                <div className="font-display text-xl text-ink-900">{fairWageStats.zeroDefectEligible} artisan(s)</div>
              </div>
            </div>
          </div>

          {/* Calculate Payroll Bar */}
          <div className="card p-4 bg-paper-50 flex flex-wrap items-end justify-between gap-4">
            <div className="flex flex-wrap items-end gap-3">
              <Field label="Period Start">
                <input type="date" className="input bg-white py-1.5 text-sm" value={payRange.period_start}
                  onChange={(e) => setPayRange({ ...payRange, period_start: e.target.value })} />
              </Field>
              <Field label="Period End">
                <input type="date" className="input bg-white py-1.5 text-sm" value={payRange.period_end}
                  onChange={(e) => setPayRange({ ...payRange, period_end: e.target.value })} />
              </Field>
            </div>
            {canPay && (
              <button className="btn-primary leading-snug" onClick={calculatePayroll} disabled={busy}>
                {busy ? 'Calculating…' : t('calcPayroll')}
              </button>
            )}
          </div>

          {/* Payouts Table */}
          <div className="card overflow-hidden">
            <div className="px-4 py-3 bg-paper-50 border-b border-line flex justify-between items-center">
              <span className="font-semibold text-ink-900">{t('artisanWagePayouts')}</span>
              <span className="text-xs bg-white px-2 py-1 rounded-full border border-line">{payouts.length} slips</span>
            </div>
            {payouts.length > 0 ? (
              <DataTable
                rows={payouts}
                columns={[
                  { key: 'reference', label: t('reference'), mono: true },
                  { key: 'artisan', label: t('artisanNameCol'), render: (r) => <div><div className="font-medium text-ink-900">{r.artisan}</div><div className="text-[11px] text-ink-400">{r.village_cluster}</div></div> },
                  { key: 'days_worked', label: t('date'), right: true, mono: true },
                  { key: 'units_produced', label: t('units'), right: true, mono: true },
                  { key: 'base_wage', label: t('grossWageCol'), right: true, mono: true, render: (r) => money(r.base_wage) },
                  { key: 'piece_earnings', label: t('outputCol'), right: true, mono: true, render: (r) => money(r.piece_earnings) },
                  { key: 'defect_deduction', label: t('defectDeductCol'), right: true, mono: true, render: (r) => <span className="text-danger">{r.defect_deduction > 0 ? `-${money(r.defect_deduction)}` : '—'}</span> },
                  { key: 'net_payable', label: t('netPayoutCol'), right: true, mono: true, render: (r) => <span className="font-bold text-burgundy-800">{money(r.net_payable)}</span> },
                  { key: 'status', label: t('status'), render: (r) => <Chip tone={PAY_TONE[r.status] || 'neutral'}>{t(r.status, r.status)}</Chip> },
                  {
                    key: 'actions', label: '', right: true, render: (r) => (
                      <div className="flex justify-end gap-2 whitespace-nowrap">
                        <button className="btn-secondary py-1 px-2.5 text-xs whitespace-nowrap" onClick={() => setSlipModal(r)}>Slip</button>
                        <button className="btn-secondary py-1 px-2.5 text-xs whitespace-nowrap" onClick={() => setUpiModal(r)}>UPI QR</button>
                        {canPay && r.status !== 'Paid' && (
                          <button className="btn-primary py-1 px-2.5 text-xs whitespace-nowrap" onClick={() => { setPayMethod('UPI'); setPayModal(r) }}>Pay</button>
                        )}
                      </div>
                    ),
                  },
                ]}
              />
            ) : <EmptyState title="No payouts calculated yet" type="default" />}
          </div>

          {/* Work Logs Table */}
          <div className="card overflow-hidden">
            <div className="px-4 py-3 bg-paper-50 border-b border-line flex justify-between items-center">
              <span className="font-semibold text-ink-900">{t('recentWorkLogs')}</span>
              <span className="text-xs bg-white px-2 py-1 rounded-full border border-line">{displayWorkLogs.length} entries</span>
            </div>
            {displayWorkLogs.length > 0 ? (
              <DataTable
                rows={displayWorkLogs}
                columns={[
                  { key: 'work_date', label: t('date') },
                  {
                    key: 'artisan', label: t('artisanNameCol'), render: (r) => (
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-ink-900">{r.artisan}</span>
                        {r.queuedOffline && <Chip tone="warning" className="text-[10px]">{t('queuedOffline')}</Chip>}
                      </div>
                    ),
                  },
                  { key: 'mo_reference', label: t('moRefCol'), mono: true },
                  { key: 'product', label: t('craftItemCol') },
                  { key: 'operation', label: t('operationCol'), render: (r) => r.operation || 'General' },
                  { key: 'units_completed', label: t('units'), right: true, mono: true },
                  { key: 'defective_units', label: t('defectsLabel'), right: true, mono: true },
                  { key: 'gross_piece_earnings', label: t('grossWageCol'), right: true, mono: true, render: (r) => money(r.gross_piece_earnings) },
                ]}
              />
            ) : <EmptyState title="No craft work logs recorded" type="manufacturing" />}
          </div>
        </div>
      )}

      {/* Add/Edit Artisan Modal */}
      {artModal && (
        <Modal title={artModal.id ? `Edit · ${artModal.name}` : 'Add Rural Artisan'} onClose={() => setArtModal(null)} size="max-w-lg">
          <form onSubmit={saveArtisan} className="space-y-4">
            <div className="grid sm:grid-cols-2 gap-4">
              <Field label="Artisan Name *">
                <input className="input" value={artModal.name} onChange={(e) => setArtModal({ ...artModal, name: e.target.value })} required />
              </Field>
              <Field label="Phone">
                <input className="input" value={artModal.phone} onChange={(e) => setArtModal({ ...artModal, phone: e.target.value })} placeholder="+91 ..." />
              </Field>
              <Field label="Village / Cluster *">
                <input className="input" value={artModal.village_cluster} onChange={(e) => setArtModal({ ...artModal, village_cluster: e.target.value })} required />
              </Field>
              <Field label="Work Center">
                <select className="input" value={artModal.work_center_id} onChange={(e) => setArtModal({ ...artModal, work_center_id: e.target.value })}>
                  <option value="">Optional…</option>
                  {wcs.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
                </select>
              </Field>
              <Field label="Primary Skill">
                <select className="input" value={artModal.primary_skill} onChange={(e) => setArtModal({ ...artModal, primary_skill: e.target.value })}>
                  {SKILLS.map((s) => <option key={s}>{s}</option>)}
                </select>
              </Field>
              <Field label="Wage Model">
                <select className="input" value={artModal.wage_model} onChange={(e) => setArtModal({ ...artModal, wage_model: e.target.value })}>
                  {WAGE_MODELS.map((m) => <option key={m}>{m}</option>)}
                </select>
              </Field>
              <Field label="Daily Base Rate (₹)">
                <input className="input" type="number" min="0" value={artModal.daily_rate} onChange={(e) => setArtModal({ ...artModal, daily_rate: e.target.value })} />
              </Field>
              <Field label="Default Piece Rate (₹/unit)">
                <input className="input" type="number" min="0" value={artModal.piece_rate_default} onChange={(e) => setArtModal({ ...artModal, piece_rate_default: e.target.value })} />
              </Field>
              <Field label="UPI ID">
                <input className="input" value={artModal.upi_id} onChange={(e) => setArtModal({ ...artModal, upi_id: e.target.value })} placeholder="name@upi" />
              </Field>
              <Field label="Status">
                <select className="input" value={artModal.status} onChange={(e) => setArtModal({ ...artModal, status: e.target.value })}>
                  <option>Active</option>
                  <option>Inactive</option>
                </select>
              </Field>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" className="btn-secondary" onClick={() => setArtModal(null)}>Cancel</button>
              <button type="submit" className="btn-primary" disabled={busy}>{busy ? 'Saving…' : 'Save Artisan'}</button>
            </div>
          </form>
        </Modal>
      )}

      {/* Log Craft Work Modal */}
      {logModal && (
        <Modal title="Log Craft Output" onClose={() => setLogModal(false)} size="max-w-md">
          <form onSubmit={saveWorkLog} className="space-y-4">
            <Field label="Artisan *">
              <select className="input" value={logForm.artisan_id} onChange={(e) => setLogForm({ ...logForm, artisan_id: e.target.value })} required>
                <option value="">Select artisan…</option>
                {artisans.filter((a) => a.status === 'Active').map((a) => (
                  <option key={a.id} value={a.id}>{a.name} ({a.village_cluster})</option>
                ))}
              </select>
            </Field>
            <Field label="Manufacturing Order *">
              <select className="input" value={logForm.mo_id} onChange={(e) => setLogForm({ ...logForm, mo_id: e.target.value, work_order_id: '' })} required>
                <option value="">Select MO…</option>
                {mos.map((m) => (
                  <option key={m.id} value={m.id}>{m.reference} — {m.finished_product}</option>
                ))}
              </select>
            </Field>
            {selectedMo?.work_orders?.length > 0 && (
              <Field label="Craft Stage (Work Order)">
                <select className="input" value={logForm.work_order_id} onChange={(e) => setLogForm({ ...logForm, work_order_id: e.target.value })}>
                  <option value="">General MO output</option>
                  {selectedMo.work_orders.map((w) => <option key={w.id} value={w.id}>{w.operation}</option>)}
                </select>
              </Field>
            )}
            <div className="grid grid-cols-3 gap-3">
              <Field label="Units Done *">
                <input className="input" type="number" step="0.5" min="0.5" value={logForm.units_completed}
                  onChange={(e) => setLogForm({ ...logForm, units_completed: e.target.value })} required />
              </Field>
              <Field label="Defects">
                <input className="input" type="number" step="0.5" min="0" value={logForm.defective_units}
                  onChange={(e) => setLogForm({ ...logForm, defective_units: e.target.value })} />
              </Field>
              <Field label="Rate (₹)">
                <input className="input" type="number" min="0" placeholder="Default" value={logForm.piece_rate_applied}
                  onChange={(e) => setLogForm({ ...logForm, piece_rate_applied: e.target.value })} />
              </Field>
            </div>
            <Field label="Work Date">
              <input className="input" type="date" value={logForm.work_date}
                onChange={(e) => setLogForm({ ...logForm, work_date: e.target.value })} />
            </Field>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" className="btn-secondary" onClick={() => setLogModal(false)}>Cancel</button>
              <button type="submit" className="btn-primary" disabled={busy}>{busy ? 'Saving…' : 'Log Work'}</button>
            </div>
          </form>
        </Modal>
      )}

      {/* Pay Modal */}
      {payModal && (
        <Modal title={`Disburse Wage · ${payModal.reference}`} onClose={() => setPayModal(null)} size="max-w-sm">
          <div className="space-y-4">
            <div className="p-3 bg-paper-50 rounded-xl border border-line text-sm space-y-1">
              <div className="font-semibold text-ink-900">{payModal.artisan}</div>
              <div className="text-xs text-ink-500">UPI: {payModal.upi_id || 'On file'}</div>
              <div className="text-lg font-mono font-bold text-burgundy-800 pt-1">{money(payModal.net_payable)}</div>
            </div>
            <Field label="Payment Method">
              <select className="input" value={payMethod} onChange={(e) => setPayMethod(e.target.value)}>
                <option>UPI</option>
                <option>Bank Transfer</option>
                <option>Cash</option>
              </select>
            </Field>
            <div className="flex justify-end gap-2">
              <button className="btn-secondary" onClick={() => setPayModal(null)}>Cancel</button>
              <button className="btn-primary" onClick={confirmPayout} disabled={busy}>
                {busy ? 'Processing…' : 'Confirm Payment'}
              </button>
            </div>
          </div>
        </Modal>
      )}

      {/* Digital Wage Slip + WhatsApp Summary */}
      {slipModal && (
        <Modal title={`${t('digitalWageSlip')} · ${slipModal.reference}`} onClose={() => setSlipModal(null)} size="max-w-md">
          <div className="space-y-4">
            <pre className="p-4 bg-paper-50 border border-line rounded-xl text-xs whitespace-pre-wrap font-sans text-ink-800 leading-relaxed">
              {whatsappSummary(slipModal)}
            </pre>
            <div className="flex justify-end gap-2">
              <button className="btn-secondary" onClick={() => setSlipModal(null)}>Close</button>
              <button className="btn-primary" onClick={() => {
                navigator.clipboard?.writeText(whatsappSummary(slipModal))
                toast('WhatsApp wage slip copied to clipboard', 'success')
              }}>
                📲 Copy WhatsApp Summary
              </button>
            </div>
          </div>
        </Modal>
      )}

      {/* UPI Scan & Pay QR Modal */}
      {upiModal && (() => {
        const vpa = upiModal.upi_id || `${(upiModal.artisan || 'artisan').toLowerCase().replace(/[^a-z0-9]/g, '')}@svana.upi`
        const upiUri = `upi://pay?pa=${encodeURIComponent(vpa)}&pn=${encodeURIComponent(upiModal.artisan || 'Artisan')}&am=${Number(upiModal.net_payable || 0).toFixed(2)}&cu=INR`
        return (
          <Modal title={`UPI Payout QR · ${upiModal.reference}`} onClose={() => setUpiModal(null)} size="max-w-sm">
            <div className="flex flex-col items-center text-center space-y-4">
              <QrCodeSvg value={upiUri} size={196} label={`UPI Payment QR for ${upiModal.artisan}`} />
              <div>
                <div className="font-semibold text-ink-900">{upiModal.artisan}</div>
                <div className="text-xs font-mono text-ink-500 mt-0.5">{vpa}</div>
                <div className="font-display text-2xl text-burgundy-800 mt-1">{money(upiModal.net_payable)}</div>
              </div>
              <div className="flex w-full gap-2">
                <button className="btn-secondary flex-1 text-xs" onClick={() => setUpiModal(null)}>Close</button>
                {canPay && upiModal.status !== 'Paid' && (
                  <button
                    className="btn-primary flex-1 text-xs leading-snug"
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true)
                      try {
                        await api.post(`/artisans/payouts/${upiModal.id}/pay`, { payment_method: 'UPI' })
                        toast(`Marked ${upiModal.reference} paid via UPI`, 'success')
                        setUpiModal(null)
                        loadAll()
                      } catch (err) {
                        toast(err.response?.data?.detail || 'Failed to mark paid', 'danger')
                      } finally {
                        setBusy(false)
                      }
                    }}
                  >
                    {t('markPaidUpi')}
                  </button>
                )}
              </div>
            </div>
          </Modal>
        )
      })()}
    </div>
  )
}
