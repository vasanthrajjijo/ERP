import { useEffect, useState, useMemo } from 'react'
import api, { money } from '../api'
import { useAuth } from '../auth'
import { useI18n } from '../i18n'
import { useFeedback } from '../components/FeedbackContext'
import { PageHeader, Spinner, Chip, EmptyState, Modal, Field } from '../components/ui'
import DataTable from '../components/DataTable'
import { InvoicePrintView } from '../components/ExportButton'

const INV_TONE = {
  Draft: 'neutral',
  Issued: 'info',
  'Partially Paid': 'warning',
  Paid: 'success',
  Overdue: 'danger',
}

export default function Invoices() {
  const { isCustomer } = useAuth()
  const { toast } = useFeedback()
  const { t } = useI18n()
  const customerMode = isCustomer()

  const [invoices, setInvoices] = useState(null)
  const [sales, setSales] = useState([])
  const [purchase, setPurchase] = useState([])
  const [view, setView] = useState('Receivable')
  const [printInvoice, setPrintInvoice] = useState(null)
  const [payModal, setPayModal] = useState(null)
  const [payForm, setPayForm] = useState({ amount: '', method: 'Bank Transfer', reference: '' })
  const [genModal, setGenModal] = useState(false)
  const [genForm, setGenForm] = useState({ orderId: '', tax_rate: 18, due_days: 30, notes: '' })
  const [busy, setBusy] = useState(false)

  const load = () => {
    api.get('/invoices').then((r) => setInvoices(r.data)).catch(() => setInvoices([]))
    if (!customerMode) {
      api.get('/sales-orders').then((r) => setSales(r.data)).catch(() => setSales([]))
      api.get('/purchase-orders').then((r) => setPurchase(r.data)).catch(() => setPurchase([]))
    }
  }

  useEffect(() => { load() }, [])

  const rows = useMemo(() => {
    if (!invoices) return []
    return invoices.filter((i) => i.invoice_type === view)
  }, [invoices, view])

  const eligibleOrders = useMemo(() => {
    if (!invoices) return []
    if (view === 'Receivable') {
      const invoicedIds = new Set(invoices.map((i) => i.sales_order_id).filter(Boolean))
      return sales.filter((s) => !['PENDING', 'CANCELLED'].includes(s.status) && !invoicedIds.has(s.id))
    }
    const invoicedIds = new Set(invoices.map((i) => i.purchase_order_id).filter(Boolean))
    return purchase.filter((p) => !['Draft', 'Cancelled'].includes(p.status) && !invoicedIds.has(p.id))
  }, [invoices, sales, purchase, view])

  if (!invoices) return <Spinner />

  const handlePrint = (inv) => {
    setPrintInvoice({
      number: inv.reference,
      date: inv.created_at?.slice(0, 10),
      customer: inv.partner,
      address: inv.partner_address || 'On File',
      total: inv.total_amount,
      lines: inv.lines?.length ? inv.lines : [{ product: inv.source_ref || 'Order Total', qty: 1, price: inv.total_amount, total: inv.total_amount }],
    })
    setTimeout(() => { window.print() }, 100)
  }

  const openPayment = (inv) => {
    setPayForm({ amount: inv.balance_due, method: 'Bank Transfer', reference: '' })
    setPayModal(inv)
  }

  const submitPayment = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      await api.post(`/invoices/${payModal.id}/payments`, {
        amount: Number(payForm.amount),
        method: payForm.method,
        reference: payForm.reference,
      })
      toast(`Payment recorded for ${payModal.reference}`, 'success')
      setPayModal(null)
      load()
    } catch (err) {
      toast(err.response?.data?.detail || err.message || 'Payment failed', 'danger')
    } finally {
      setBusy(false)
    }
  }

  const submitGenerate = async (e) => {
    e.preventDefault()
    if (!genForm.orderId) return
    setBusy(true)
    try {
      const payload = {
        tax_rate: Number(genForm.tax_rate),
        due_days: Number(genForm.due_days),
        notes: genForm.notes,
        issue_immediately: true,
      }
      if (view === 'Receivable') payload.sales_order_id = Number(genForm.orderId)
      else payload.purchase_order_id = Number(genForm.orderId)

      const { data } = await api.post('/invoices/from-order', payload)
      toast(`Created ${data.reference}`, 'success')
      setGenModal(false)
      setGenForm({ orderId: '', tax_rate: 18, due_days: 30, notes: '' })
      load()
    } catch (err) {
      toast(err.response?.data?.detail || err.message || 'Failed to generate invoice', 'danger')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div className="animate-fade-in pb-10 print:hidden">
        <PageHeader
          title={t('invoicesTitle')}
          subtitle={t('invoicesSub')}
          actions={!customerMode && (
            <button
              className="btn-primary leading-snug"
              onClick={() => {
                setGenForm({ orderId: eligibleOrders[0]?.id || '', tax_rate: 18, due_days: 30, notes: '' })
                setGenModal(true)
              }}
              disabled={eligibleOrders.length === 0}
              title={eligibleOrders.length === 0 ? 'All eligible orders are already invoiced' : ''}
            >
              {view === 'Receivable' ? t('generateInvoice') : t('generateBill')}
            </button>
          )}
        />

        <div className="flex bg-paper-0 border border-line rounded-lg p-0.5 w-fit mb-6 shadow-sm">
          <button
            onClick={() => setView('Receivable')}
            className={`px-4 py-2 text-sm font-medium rounded-md transition-all ${view === 'Receivable' ? 'bg-burgundy-800 text-white shadow-sm' : 'text-ink-500 hover:text-ink-900 hover:bg-paper-50'}`}
          >
            {t('accountsReceivable')}
          </button>
          {!customerMode && (
            <button
              onClick={() => setView('Payable')}
              className={`px-4 py-2 text-sm font-medium rounded-md transition-all ${view === 'Payable' ? 'bg-burgundy-800 text-white shadow-sm' : 'text-ink-500 hover:text-ink-900 hover:bg-paper-50'}`}
            >
              {t('accountsPayable')}
            </button>
          )}
        </div>

        <div className="card overflow-hidden">
          <div className="px-4 py-3 bg-paper-50 border-b border-line flex justify-between items-center">
            <span className="font-semibold text-ink-900">{view === 'Receivable' ? t('customerInvoices') : t('vendorBills')}</span>
            <span className="text-xs bg-white px-2 py-1 rounded-full border border-line">{rows.length} {t('records')}</span>
          </div>
          {rows.length > 0 ? (
            <DataTable
              rows={rows}
              columns={[
                { key: 'reference', label: t('invoiceNoCol'), mono: true, render: (r) => <span className="font-bold text-burgundy-800">{r.reference}</span> },
                { key: 'source_ref', label: t('sourceOrderCol'), mono: true },
                { key: 'partner', label: view === 'Receivable' ? t('customer') : t('vendor'), render: (r) => <span className="font-medium text-ink-900">{r.partner}</span> },
                { key: 'due_date', label: t('dueDate'), render: (r) => r.due_date?.slice(0, 10) || '—' },
                { key: 'total_amount', label: t('totalInclGst'), right: true, mono: true, render: (r) => <span className="font-semibold">{money(r.total_amount)}</span> },
                { key: 'balance_due', label: t('balanceDueCol'), right: true, mono: true, render: (r) => <span className={r.balance_due > 0 ? 'text-danger font-semibold' : 'text-success'}>{money(r.balance_due)}</span> },
                { key: 'status', label: t('status'), render: (r) => <Chip tone={INV_TONE[r.status] || 'neutral'}>{t(r.status, r.status)}</Chip> },
                {
                  key: 'action', label: '', right: true, render: (r) => (
                    <div className="flex justify-end gap-2">
                      {!customerMode && r.status !== 'Paid' && (
                        <button className="btn-primary py-1 px-3 text-xs leading-snug" onClick={() => openPayment(r)}>
                          {t('recordPayment')}
                        </button>
                      )}
                      <button className="btn-secondary py-1 px-3 text-xs leading-snug" onClick={() => handlePrint(r)}>
                        {t('printPdf')}
                      </button>
                    </div>
                  ),
                },
              ]}
            />
          ) : <EmptyState title={view === 'Receivable' ? t('noReceivableFound') : t('noPayableFound')} type="default" />}
        </div>
      </div>

      {/* Record Payment Modal */}
      {payModal && (
        <Modal title={`${t('recordPayment')} · ${payModal.reference}`} onClose={() => setPayModal(null)} size="max-w-md">
          <form onSubmit={submitPayment} className="space-y-4">
            <div className="p-3 rounded-xl bg-paper-50 border border-line text-sm flex justify-between">
              <span className="text-ink-500">{t('remainingBalance')}</span>
              <span className="font-mono font-bold text-burgundy-800">{money(payModal.balance_due)}</span>
            </div>
            <Field label={t('paymentAmount')}>
              <input className="input" type="number" step="0.01" min="0.01" max={payModal.balance_due}
                value={payForm.amount} onChange={(e) => setPayForm({ ...payForm, amount: e.target.value })} required />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t('methodLabel')}>
                <select className="input" value={payForm.method} onChange={(e) => setPayForm({ ...payForm, method: e.target.value })}>
                  <option>Bank Transfer</option>
                  <option>UPI</option>
                  <option>Card</option>
                  <option>Cash</option>
                </select>
              </Field>
              <Field label={t('paymentRef')}>
                <input className="input" value={payForm.reference} onChange={(e) => setPayForm({ ...payForm, reference: e.target.value })} placeholder="UTR / Txn ID" />
              </Field>
            </div>
            {payModal.payments?.length > 0 && (
              <div className="pt-2 border-t border-line">
                <div className="eyebrow text-xs mb-2">{t('previousPayments')}</div>
                <div className="space-y-1 max-h-28 overflow-y-auto text-xs">
                  {payModal.payments.map((p) => (
                    <div key={p.id} className="flex justify-between text-ink-600">
                      <span>{p.paid_at?.slice(0, 10)} · {p.method} {p.reference ? `(${p.reference})` : ''}</span>
                      <span className="font-mono font-semibold">{money(p.amount)}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" className="btn-secondary" onClick={() => setPayModal(null)}>{t('cancel')}</button>
              <button type="submit" className="btn-primary" disabled={busy}>{busy ? t('recording') : t('savePayment')}</button>
            </div>
          </form>
        </Modal>
      )}

      {/* Generate Invoice Modal */}
      {genModal && (
        <Modal title={`Generate ${view === 'Receivable' ? 'Customer Invoice' : 'Vendor Bill'}`} onClose={() => setGenModal(false)} size="max-w-md">
          <form onSubmit={submitGenerate} className="space-y-4">
            <Field label={view === 'Receivable' ? 'Sales Order' : 'Purchase Order'}>
              <select className="input" value={genForm.orderId} onChange={(e) => setGenForm({ ...genForm, orderId: e.target.value })} required>
                <option value="">Select order…</option>
                {eligibleOrders.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.reference} — {o.customer || o.vendor} ({money(o.total)})
                  </option>
                ))}
              </select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="GST / Tax Rate (%)">
                <input className="input" type="number" step="0.5" min="0" value={genForm.tax_rate}
                  onChange={(e) => setGenForm({ ...genForm, tax_rate: e.target.value })} />
              </Field>
              <Field label="Payment Terms (Days)">
                <input className="input" type="number" min="0" value={genForm.due_days}
                  onChange={(e) => setGenForm({ ...genForm, due_days: e.target.value })} />
              </Field>
            </div>
            <Field label="Notes">
              <textarea className="input" value={genForm.notes} onChange={(e) => setGenForm({ ...genForm, notes: e.target.value })} placeholder="Optional billing notes..." />
            </Field>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" className="btn-secondary" onClick={() => setGenModal(false)}>Cancel</button>
              <button type="submit" className="btn-primary" disabled={busy || !genForm.orderId}>
                {busy ? 'Generating…' : 'Generate'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {printInvoice && (
        <div className="hidden print:block w-full bg-white absolute top-0 left-0 z-[100] min-h-screen">
          <InvoicePrintView invoice={printInvoice} />
        </div>
      )}
    </>
  )
}
