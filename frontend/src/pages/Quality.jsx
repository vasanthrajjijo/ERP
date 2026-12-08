import { useEffect, useState } from 'react'
import api from '../api'
import { useI18n } from '../i18n'
import { useFeedback } from '../components/FeedbackContext'
import { PageHeader, Spinner, Chip, EmptyState, Modal, Field, StatCard } from '../components/ui'
import DataTable from '../components/DataTable'
import QrCodeSvg from '../components/QrCodeSvg'

const STATUS_TONES = {
  Pending: 'warning',
  Passed: 'success',
  Failed: 'danger',
}

const DEFECT_CATEGORIES = [
  'None',
  'Dye / Color Bleed',
  'Weave / Surface Flaw',
  'Structural Crack',
  'Dimension Variance',
  'Packaging Defect',
]

export default function Quality() {
  const { toast, confirm } = useFeedback()
  const { t } = useI18n()
  const [mfg, setMfg] = useState(null)
  const [inspections, setInspections] = useState(null)
  const [metrics, setMetrics] = useState(null)
  const [artisans, setArtisans] = useState([])
  const [modal, setModal] = useState(null) // null | { mode: 'create', mo } | { mode: 'edit', qc }
  const [passportModal, setPassportModal] = useState(null)
  const [form, setForm] = useState({
    status: 'Passed', artisan_id: '', batch_code: '',
    defect_category: 'None', rework_required: false,
    inspected_qty: 0, defects_found: 0, notes: '',
  })
  const [busy, setBusy] = useState(false)

  const load = () => {
    api.get('/manufacturing-orders').then((r) => setMfg(r.data)).catch(() => setMfg([]))
    api.get('/quality').then((r) => setInspections(r.data)).catch(() => setInspections([]))
    api.get('/quality/metrics').then((r) => setMetrics(r.data)).catch(() => setMetrics(null))
    api.get('/artisans').then((r) => setArtisans(r.data)).catch(() => setArtisans([]))
  }

  useEffect(() => { load() }, [])

  if (!mfg || !inspections) return <Spinner />

  const completedMos = mfg.filter((m) => m.status === 'Done')

  const openCreate = (mo) => {
    setForm({
      status: 'Passed',
      artisan_id: '',
      batch_code: `BATCH-${mo.reference}`,
      defect_category: 'None',
      rework_required: false,
      inspected_qty: mo.quantity,
      defects_found: 0,
      notes: '',
    })
    setModal({ mode: 'create', mo })
  }

  const openEdit = (qc) => {
    setForm({
      status: qc.status,
      artisan_id: qc.artisan_id || '',
      batch_code: qc.batch_code || '',
      defect_category: qc.defect_category || 'None',
      rework_required: !!qc.rework_required,
      inspected_qty: qc.inspected_qty,
      defects_found: qc.defects_found,
      notes: qc.notes || '',
    })
    setModal({ mode: 'edit', qc })
  }

  const save = async () => {
    setBusy(true)
    try {
      const payload = {
        artisan_id: form.artisan_id ? Number(form.artisan_id) : null,
        batch_code: form.batch_code,
        status: form.status,
        defect_category: form.defect_category,
        rework_required: Boolean(form.rework_required || form.status === 'Failed'),
        inspected_qty: Number(form.inspected_qty),
        defects_found: Number(form.defects_found),
        notes: form.notes,
      }
      if (modal.mode === 'create') {
        await api.post('/quality', { mo_id: modal.mo.id, ...payload })
        toast(`Inspection recorded for ${modal.mo.reference}`, 'success')
      } else {
        await api.put(`/quality/${modal.qc.id}`, payload)
        toast(`Updated ${modal.qc.reference}`, 'success')
      }
      setModal(null)
      load()
    } catch (e) {
      toast(e.response?.data?.detail || e.message || 'Failed to save inspection', 'danger')
    } finally {
      setBusy(false)
    }
  }

  const createRework = async (qc) => {
    setBusy(true)
    try {
      const { data } = await api.post(`/quality/${qc.id}/create-rework-mo`)
      toast(`Created Rework MO ${data.reference} for ${qc.reference}`, 'success')
      load()
    } catch (e) {
      toast(e.response?.data?.detail || 'Failed to create rework MO', 'danger')
    } finally {
      setBusy(false)
    }
  }

  const remove = async (qc) => {
    const ok = await confirm({
      title: 'Delete Inspection',
      message: `Delete quality inspection ${qc.reference}?`,
      confirmLabel: 'Delete',
      tone: 'danger',
    })
    if (!ok) return
    try {
      await api.delete(`/quality/${qc.id}`)
      toast(`Deleted ${qc.reference}`, 'success')
      load()
    } catch (e) {
      toast(e.response?.data?.detail || e.message || 'Failed to delete inspection', 'danger')
    }
  }

  return (
    <div className="animate-fade-in pb-10">
      <PageHeader title={t('qcTitle')} subtitle={t('qcSub')} />

      {metrics && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 mb-6">
          <StatCard label={t('overallPassRate')} value={`${metrics.pass_rate_pct}%`} icon="🎯"
            tone={metrics.pass_rate_pct >= 90 ? 'success' : metrics.pass_rate_pct >= 75 ? 'warning' : 'danger'} />
          <StatCard label={t('passedBatches')} value={metrics.passed} icon="✅" tone="success" />
          <StatCard label={t('failedBatches')} value={metrics.failed} icon="⚠️" tone={metrics.failed > 0 ? 'danger' : 'neutral'} />
          <StatCard label={t('totalDefects')} value={metrics.total_defects} icon="🔍" tone={metrics.total_defects > 0 ? 'warning' : 'success'} />
        </div>
      )}

      <div className="grid lg:grid-cols-3 gap-6">
        {/* Left Col: Completed Manufacturing Orders + Defect Breakdown */}
        <div className="lg:col-span-2 space-y-6">
          <div className="card overflow-hidden">
            <div className="px-4 py-3 bg-paper-50 border-b border-line flex justify-between items-center">
              <span className="font-semibold text-ink-900">{t('completedBatches')}</span>
              <span className="text-xs bg-white px-2 py-1 rounded-full border border-line">{completedMos.length}</span>
            </div>
            {completedMos.length > 0 ? (
              <DataTable rows={completedMos} columns={[
                { key: 'reference', label: t('moRefCol'), mono: true },
                { key: 'finished_product', label: t('craftItemCol'), render: (r) => <span className="font-medium text-ink-900">{r.finished_product}</span> },
                { key: 'quantity', label: t('producedQtyCol'), right: true, mono: true, render: (r) => <span className="font-bold">{r.quantity}</span> },
                { key: 'assignee', label: t('leadCol'), render: (r) => r.assignee || '—' },
                { key: 'action', label: t('actionLabel'), right: true, render: (r) => (
                  <button className="btn-primary py-1 px-3 text-xs leading-snug" onClick={() => openCreate(r)}>
                    {t('inspectBatch')}
                  </button>
                )},
              ]} />
            ) : <EmptyState title={t('noCompletedMOs')} type="manufacturing" />}
          </div>

          {metrics?.by_defect_category?.length > 0 && (
            <div className="card p-4">
              <div className="eyebrow mb-3">{t('defectBreakdown')}</div>
              <div className="grid sm:grid-cols-2 gap-3">
                {metrics.by_defect_category.map((d) => (
                  <div key={d.category} className="p-3 rounded-xl bg-paper-50 border border-line flex items-center justify-between">
                    <div>
                      <div className="text-sm font-semibold text-ink-900">{d.category}</div>
                      <div className="text-xs text-ink-400">{d.count} {t('failedBatchesLabel')}</div>
                    </div>
                    <Chip tone="danger">{d.defects} {t('defectsLabel')}</Chip>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Right Col: Persisted Inspection Log */}
        <div className="lg:col-span-1">
          <div className="card p-4 bg-paper-50 h-[620px] flex flex-col">
            <div className="flex items-center justify-between mb-4 pb-2 border-b border-line">
              <div className="flex items-center gap-2">
                <span className="text-lg">📋</span>
                <span className="font-semibold text-ink-900">{t('inspectionLog')}</span>
              </div>
              <span className="text-xs text-ink-400">{inspections.length} {t('records')}</span>
            </div>
            <div className="flex-1 overflow-y-auto no-scrollbar space-y-3">
              {inspections.length === 0 ? (
                <div className="text-center py-10 text-ink-400 text-sm">{t('noInspectionsYet')}</div>
              ) : (
                inspections.map((i) => (
                  <div key={i.id} className="bg-white p-3 rounded-xl border border-line shadow-sm">
                    <div className="flex justify-between items-center mb-1">
                      <span className="font-mono text-xs font-semibold text-burgundy-800">
                        {i.reference} · {i.mo_reference}
                      </span>
                      <Chip tone={STATUS_TONES[i.status] || 'neutral'}>{t(i.status)}</Chip>
                    </div>
                    <div className="text-sm font-medium text-ink-900">{i.product}</div>
                    <div className="text-xs text-ink-500 mt-1">
                      {i.batch_code && <span className="font-mono mr-2">{i.batch_code}</span>}
                      Qty: {i.inspected_qty} · Defects: {i.defects_found}
                    </div>
                    {i.artisan && (
                      <div className="text-xs text-ink-600 mt-0.5">
                        Artisan: <span className="font-medium">{i.artisan}</span>
                        {i.village_cluster ? ` (${i.village_cluster})` : ''}
                      </div>
                    )}
                    {i.defect_category && i.defect_category !== 'None' && (
                      <div className="mt-1.5">
                        <Chip tone="warning" className="text-[10px]">{i.defect_category}</Chip>
                      </div>
                    )}
                    {i.notes && <div className="text-xs text-ink-600 mt-1 italic">{i.notes}</div>}
                    <div className="flex items-center justify-between mt-2 pt-2 border-t border-line/40 gap-2">
                      <div className="flex flex-wrap gap-2">
                        {i.status === 'Passed' && i.batch_code && (
                          <button
                            className="text-xs font-semibold text-emerald-700 hover:underline leading-snug"
                            onClick={() => setPassportModal(i)}
                          >
                            {t('viewQrPassport')}
                          </button>
                        )}
                        {i.status === 'Failed' && !i.rework_mo_ref && (
                          <button className="text-xs font-semibold text-warning hover:underline leading-snug" disabled={busy}
                            onClick={() => createRework(i)}>
                            {t('createReworkMo')}
                          </button>
                        )}
                        {i.rework_mo_ref && (
                          <span className="text-[11px] font-mono text-info">Rework: {i.rework_mo_ref}</span>
                        )}
                      </div>
                      <div className="flex gap-2 ml-auto">
                        <button className="text-xs text-burgundy-800 hover:underline" onClick={() => openEdit(i)}>{t('edit')}</button>
                        <button className="text-xs text-danger hover:underline" onClick={() => remove(i)}>{t('deleteLabel')}</button>
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>

      {modal && (
        <Modal
          title={modal.mode === 'create' ? `${t('inspectModalTitle')} · ${modal.mo.reference}` : `${t('edit')} · ${modal.qc.reference}`}
          onClose={() => setModal(null)}
          size="max-w-lg"
        >
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-4">
              <Field label={t('resultLabel')}>
                <select className="input" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                  <option value="Pending">{t('Pending')}</option>
                  <option value="Passed">{t('Passed')}</option>
                  <option value="Failed">{t('Failed')}</option>
                </select>
              </Field>
              <Field label={t('batchCodeLabel')}>
                <input className="input font-mono text-xs" value={form.batch_code}
                  onChange={(e) => setForm({ ...form, batch_code: e.target.value })} />
              </Field>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <Field label={t('attributedArtisanLabel')}>
                <select className="input" value={form.artisan_id}
                  onChange={(e) => setForm({ ...form, artisan_id: e.target.value })}>
                  <option value="">—</option>
                  {artisans.map((a) => (
                    <option key={a.id} value={a.id}>{a.name} ({a.village_cluster})</option>
                  ))}
                </select>
              </Field>
              <Field label={t('defectCategoryLabel')}>
                <select className="input" value={form.defect_category}
                  onChange={(e) => setForm({ ...form, defect_category: e.target.value })}>
                  {DEFECT_CATEGORIES.map((c) => <option key={c}>{c}</option>)}
                </select>
              </Field>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <Field label={t('inspectedQtyLabel')}>
                <input className="input" type="number" min="0" value={form.inspected_qty}
                  onChange={(e) => setForm({ ...form, inspected_qty: e.target.value })} />
              </Field>
              <Field label={t('defectsFoundLabel')}>
                <input className="input" type="number" min="0" value={form.defects_found}
                  onChange={(e) => setForm({ ...form, defects_found: e.target.value })} />
              </Field>
            </div>
            <label className="flex items-center gap-2 text-sm text-ink-700 cursor-pointer">
              <input type="checkbox" className="accent-burgundy-800" checked={form.rework_required}
                onChange={(e) => setForm({ ...form, rework_required: e.target.checked })} />
              {t('reworkRequiredLabel')}
            </label>
            <Field label={t('inspectionNotesLabel')}>
              <textarea className="input min-h-[80px]" value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
                placeholder="Weave density, natural dye uniformity, dimensions..." />
            </Field>
            <div className="flex justify-end gap-2 pt-2">
              <button className="btn-secondary" onClick={() => setModal(null)}>{t('cancel')}</button>
              <button className="btn-primary" onClick={save} disabled={busy}>
                {busy ? t('saving') : t('saveInspection')}
              </button>
            </div>
          </div>
        </Modal>
      )}
      {passportModal && (() => {
        const passportPath = `/passport/${encodeURIComponent(passportModal.batch_code)}`
        const fullUrl = `${window.location.origin}${passportPath}`
        return (
          <Modal
            title={`Craft Passport QR · ${passportModal.batch_code}`}
            onClose={() => setPassportModal(null)}
            size="max-w-sm"
          >
            <div className="flex flex-col items-center text-center space-y-4">
              <QrCodeSvg value={fullUrl} size={196} label={`Craft Passport ${passportModal.batch_code}`} />
              <div>
                <div className="font-semibold text-ink-900">{passportModal.product}</div>
                <div className="text-xs text-ink-500 mt-0.5">
                  {passportModal.village_cluster || 'SVANA Rural Artisan Cluster'} · {passportModal.reference}
                </div>
              </div>
              <div className="w-full p-2 rounded-lg bg-paper-50 border border-line text-[11px] font-mono text-ink-600 break-all">
                {fullUrl}
              </div>
              <div className="flex w-full gap-2">
                <button
                  type="button"
                  className="btn-secondary flex-1 text-xs"
                  onClick={() => {
                    navigator.clipboard?.writeText(fullUrl)
                    toast('Passport link copied to clipboard', 'success')
                  }}
                >
                  🔗 Copy Link
                </button>
                <a
                  href={passportPath}
                  target="_blank"
                  rel="noreferrer"
                  className="btn-primary flex-1 text-xs text-center"
                >
                  Open Passport ↗
                </a>
              </div>
            </div>
          </Modal>
        )
      })()}
    </div>
  )
}
