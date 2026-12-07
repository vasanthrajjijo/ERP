import { useEffect, useState } from 'react'
import api from '../api'
import { useFeedback } from '../components/FeedbackContext'
import { PageHeader, Spinner, Chip, EmptyState, Modal, Field } from '../components/ui'
import DataTable from '../components/DataTable'

const STATUS_TONES = {
  Pending: 'warning',
  Passed: 'success',
  Failed: 'danger',
}

export default function Quality() {
  const { toast, confirm } = useFeedback()
  const [mfg, setMfg] = useState(null)
  const [inspections, setInspections] = useState(null)
  const [modal, setModal] = useState(null) // null | { mode: 'create', mo } | { mode: 'edit', qc }
  const [form, setForm] = useState({ status: 'Passed', inspected_qty: 0, defects_found: 0, notes: '' })
  const [busy, setBusy] = useState(false)

  const load = () => {
    api.get('/manufacturing-orders').then((r) => setMfg(r.data)).catch(() => setMfg([]))
    api.get('/quality').then((r) => setInspections(r.data)).catch(() => setInspections([]))
  }

  useEffect(() => { load() }, [])

  if (!mfg || !inspections) return <Spinner />

  const completedMos = mfg.filter((m) => m.status === 'Done')

  const openCreate = (mo) => {
    setForm({ status: 'Passed', inspected_qty: mo.quantity, defects_found: 0, notes: '' })
    setModal({ mode: 'create', mo })
  }

  const openEdit = (qc) => {
    setForm({
      status: qc.status,
      inspected_qty: qc.inspected_qty,
      defects_found: qc.defects_found,
      notes: qc.notes || '',
    })
    setModal({ mode: 'edit', qc })
  }

  const save = async () => {
    setBusy(true)
    try {
      if (modal.mode === 'create') {
        await api.post('/quality', {
          mo_id: modal.mo.id,
          status: form.status,
          inspected_qty: Number(form.inspected_qty),
          defects_found: Number(form.defects_found),
          notes: form.notes,
        })
        toast(`Inspection recorded for ${modal.mo.reference}`, 'success')
      } else {
        await api.put(`/quality/${modal.qc.id}`, {
          status: form.status,
          inspected_qty: Number(form.inspected_qty),
          defects_found: Number(form.defects_found),
          notes: form.notes,
        })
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
      <PageHeader title="Quality Control" subtitle="Production Inspections" />

      <div className="grid lg:grid-cols-3 gap-6">
        {/* Left Col: Completed Manufacturing Orders */}
        <div className="lg:col-span-2 space-y-6">
          <div className="card overflow-hidden">
            <div className="px-4 py-3 bg-paper-50 border-b border-line flex justify-between items-center">
              <span className="font-semibold text-ink-900">Completed Manufacturing Orders</span>
              <span className="text-xs bg-white px-2 py-1 rounded-full border border-line">{completedMos.length} completed</span>
            </div>
            {completedMos.length > 0 ? (
              <DataTable rows={completedMos} columns={[
                { key: 'reference', label: 'MO Ref', mono: true },
                { key: 'finished_product', label: 'Product', render: (r) => <span className="font-medium text-ink-900">{r.finished_product}</span> },
                { key: 'quantity', label: 'Produced Qty', right: true, mono: true, render: (r) => <span className="font-bold">{r.quantity}</span> },
                { key: 'assignee', label: 'Worker', render: (r) => r.assignee || '—' },
                { key: 'action', label: 'Action', right: true, render: (r) => (
                  <button className="btn-primary py-1 px-3 text-xs" onClick={() => openCreate(r)}>
                    + Inspect
                  </button>
                )},
              ]} />
            ) : <EmptyState title="No completed production to inspect" type="manufacturing" />}
          </div>
        </div>

        {/* Right Col: Persisted Inspection Log */}
        <div className="lg:col-span-1">
          <div className="card p-4 bg-paper-50 h-[600px] flex flex-col">
            <div className="flex items-center justify-between mb-4 pb-2 border-b border-line">
              <div className="flex items-center gap-2">
                <span className="text-lg">📋</span>
                <span className="font-semibold text-ink-900">Inspection Log</span>
              </div>
              <span className="text-xs text-ink-400">{inspections.length} records</span>
            </div>
            <div className="flex-1 overflow-y-auto no-scrollbar space-y-3">
              {inspections.length === 0 ? (
                <div className="text-center py-10 text-ink-400 text-sm">No inspections recorded yet</div>
              ) : (
                inspections.map((i) => (
                  <div key={i.id} className="bg-white p-3 rounded-xl border border-line shadow-sm">
                    <div className="flex justify-between items-center mb-1">
                      <span className="font-mono text-xs font-semibold text-burgundy-800">
                        {i.reference} · {i.mo_reference}
                      </span>
                      <Chip tone={STATUS_TONES[i.status] || 'neutral'}>{i.status}</Chip>
                    </div>
                    <div className="text-sm font-medium text-ink-900">{i.product}</div>
                    <div className="text-xs text-ink-500 mt-1">
                      Qty: {i.inspected_qty} · Defects: {i.defects_found}
                      {i.inspector ? ` · By ${i.inspector}` : ''}
                    </div>
                    {i.notes && <div className="text-xs text-ink-600 mt-1 italic">{i.notes}</div>}
                    <div className="flex items-center justify-between mt-2 pt-2 border-t border-line/40">
                      <span className="text-[11px] text-ink-400">
                        {i.created_at ? new Date(i.created_at).toLocaleString() : ''}
                      </span>
                      <div className="flex gap-2">
                        <button className="text-xs text-burgundy-800 hover:underline" onClick={() => openEdit(i)}>Edit</button>
                        <button className="text-xs text-danger hover:underline" onClick={() => remove(i)}>Delete</button>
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
          title={modal.mode === 'create' ? `Inspect · ${modal.mo.reference}` : `Edit · ${modal.qc.reference}`}
          onClose={() => setModal(null)}
          size="max-w-md"
        >
          <div className="space-y-4">
            <Field label="Result">
              <select className="input" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                <option value="Pending">Pending</option>
                <option value="Passed">Passed</option>
                <option value="Failed">Failed</option>
              </select>
            </Field>
            <div className="grid grid-cols-2 gap-4">
              <Field label="Inspected Qty">
                <input className="input" type="number" min="0" value={form.inspected_qty}
                  onChange={(e) => setForm({ ...form, inspected_qty: e.target.value })} />
              </Field>
              <Field label="Defects Found">
                <input className="input" type="number" min="0" value={form.defects_found}
                  onChange={(e) => setForm({ ...form, defects_found: e.target.value })} />
              </Field>
            </div>
            <Field label="Inspection Notes">
              <textarea className="input min-h-[80px]" value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
                placeholder="Dimensions, surface finish, packaging..." />
            </Field>
            <div className="flex justify-end gap-2 pt-2">
              <button className="btn-secondary" onClick={() => setModal(null)}>Cancel</button>
              <button className="btn-primary" onClick={save} disabled={busy}>
                {busy ? 'Saving…' : 'Save Inspection'}
              </button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}
