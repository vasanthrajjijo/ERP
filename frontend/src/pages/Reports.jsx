import { useEffect, useState, useMemo } from 'react'
import api, { money } from '../api'
import { useI18n } from '../i18n'
import { useFeedback } from '../components/FeedbackContext'
import { PageHeader, Spinner, StatCard, Chip, EmptyState } from '../components/ui'
import DataTable from '../components/DataTable'
import { ExportButton } from '../components/ExportButton'

const PDF_REPORTS = [
  { key: 'executive', labelKey: 'execPdf' },
  { key: 'inventory', labelKey: 'invPdf' },
  { key: 'manufacturing', labelKey: 'mfgPdf' },
  { key: 'procurement', labelKey: 'procPdf' },
]

const TABS = [
  { key: 'Sales', labelKey: 'tabSales' },
  { key: 'Inventory Aging', labelKey: 'tabInventoryAging' },
  { key: 'Purchase', labelKey: 'tabPurchase' },
  { key: 'Manufacturing', labelKey: 'tabManufacturing' },
]
const RANGES = [
  { label: '7d', days: 7 },
  { label: '30d', days: 30 },
  { label: '90d', days: 90 },
  { label: 'All', days: 9999 },
]

export default function Reports() {
  const { toast } = useFeedback()
  const { t } = useI18n()
  const [tab, setTab] = useState('Sales')
  const [downloading, setDownloading] = useState('')
  const [range, setRange] = useState(30)
  
  const [sales, setSales] = useState(null)
  const [purchase, setPurchase] = useState(null)
  const [mfg, setMfg] = useState(null)
  const [products, setProducts] = useState(null)
  const [audit, setAudit] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    Promise.all([
      api.get('/sales-orders').catch(() => ({ data: [] })),
      api.get('/purchase-orders').catch(() => ({ data: [] })),
      api.get('/manufacturing-orders').catch(() => ({ data: [] })),
      api.get('/products').catch(() => ({ data: [] })),
      api.get('/audit-logs?limit=500').catch(() => ({ data: { logs: [] } })),
    ]).then(([s, p, m, prod, aud]) => {
      setSales(s.data || [])
      setPurchase(p.data || [])
      setMfg(m.data || [])
      setProducts(prod.data || [])
      setAudit(Array.isArray(aud.data) ? aud.data : aud.data?.logs || aud.data?.items || [])
    }).finally(() => setLoading(false))
  }, [])

  // Filter by date range
  const filterByDate = (items, dateField = 'created_at') => {
    if (range > 1000) return items
    const cutoff = new Date()
    cutoff.setDate(cutoff.getDate() - range)
    return items.filter(i => new Date(i[dateField]) >= cutoff)
  }

  // --- Sales Report Data ---
  const salesData = useMemo(() => {
    if (!sales) return { lines: [], kpis: {} }
    const fSales = filterByDate(sales)
    const lines = fSales.flatMap(s => 
      s.lines.map(l => ({
        order: s.reference,
        date: s.created_at?.slice(0, 10),
        customer: s.customer,
        product: l.product,
        qty: l.ordered_qty,
        price: l.sales_price,
        total: l.total,
        status: s.status
      }))
    )
    const totalRev = lines.filter(l => !['Cancelled', 'Draft'].includes(l.status)).reduce((acc, l) => acc + l.total, 0)
    const totalItems = lines.filter(l => !['Cancelled', 'Draft'].includes(l.status)).reduce((acc, l) => acc + l.qty, 0)
    
    return {
      lines,
      kpis: { orders: fSales.length, revenue: totalRev, items: totalItems }
    }
  }, [sales, range])

  // --- Purchase Report Data ---
  const purchaseData = useMemo(() => {
    if (!purchase) return { lines: [], kpis: {} }
    const fPurchase = filterByDate(purchase)
    const lines = fPurchase.flatMap(p => 
      p.lines.map(l => ({
        order: p.reference,
        date: p.created_at?.slice(0, 10),
        vendor: p.vendor,
        product: l.product,
        qty: l.ordered_qty,
        cost: l.cost_price,
        total: l.total,
        status: p.status
      }))
    )
    const totalSpend = lines.filter(l => !['Cancelled', 'Draft'].includes(l.status)).reduce((acc, l) => acc + l.total, 0)
    
    return {
      lines,
      kpis: { orders: fPurchase.length, spend: totalSpend }
    }
  }, [purchase, range])

  // --- Mfg Report Data ---
  const mfgData = useMemo(() => {
    if (!mfg) return { lines: [], kpis: {} }
    const fMfg = filterByDate(mfg)
    const lines = fMfg.map(m => ({
      order: m.reference,
      date: m.created_at?.slice(0, 10),
      product: m.finished_product,
      qty: m.quantity,
      status: m.status,
      assignee: m.assignee || 'Unassigned'
    }))
    const totalProduced = lines.filter(l => l.status === 'Done').reduce((acc, l) => acc + l.qty, 0)
    
    return {
      lines,
      kpis: { orders: fMfg.length, produced: totalProduced }
    }
  }, [mfg, range])

  // --- Inventory Aging Data ---
  const agingData = useMemo(() => {
    if (!products || !audit) return []
    const now = Date.now()
    
    // Find last movement for each product from audit
    const lastMoves = {}
    audit.forEach(a => {
      // Stock updates or PO receipts might mention the product reference
      if ((a.module === 'Product' || a.module === 'Stock') && a.record_ref) {
        const pDate = new Date(a.timestamp || a.created_at).getTime()
        if (!lastMoves[a.record_ref] || pDate > lastMoves[a.record_ref]) {
          lastMoves[a.record_ref] = pDate
        }
      }
    })

    return products.map(p => {
      const lastMove = lastMoves[p.reference] || new Date(p.created_at || now - 86400000*120).getTime() // default to 120 days if unknown
      const ageDays = Math.floor((now - lastMove) / (1000 * 60 * 60 * 24))
      
      let tone = 'success'
      let status = '✅ Active'
      if (ageDays > 90) { tone = 'danger'; status = '⚠️ Slow Moving' }
      else if (ageDays > 30) { tone = 'warning'; status = '⏳ Moderate' }
      else if (ageDays < 5) { status = '✨ Fresh' }

      return {
        reference: p.reference,
        name: p.name,
        stock: p.on_hand_qty,
        value: p.on_hand_qty * p.cost_price,
        ageDays,
        status,
        tone
      }
    }).filter(p => p.stock > 0).sort((a, b) => b.ageDays - a.ageDays)
  }, [products, audit])

  if (loading) return <Spinner />

  return (
    <div className="animate-fade-in">
      <PageHeader title={t('reportsTitle')} subtitle={t('reportsSub')}
        actions={<>
          <div className="flex flex-wrap gap-2">
            {PDF_REPORTS.map((r) => (
              <button
                key={r.key}
                className="btn-secondary text-xs py-1.5 px-3 leading-snug"
                disabled={downloading === r.key}
                onClick={async () => {
                  setDownloading(r.key)
                  try {
                    const res = await api.get(`/reports/${r.key}.pdf`, { responseType: 'blob' })
                    const url = URL.createObjectURL(res.data)
                    const a = document.createElement('a')
                    a.href = url
                    a.download = `svana-${r.key}-report.pdf`
                    document.body.appendChild(a); a.click()
                    document.body.removeChild(a); URL.revokeObjectURL(url)
                  } catch (e) {
                    toast(e.response?.data?.detail || 'Failed to download PDF report', 'danger')
                  } finally {
                    setDownloading('')
                  }
                }}
              >
                {downloading === r.key ? t('downloading') : `📄 ${t(r.labelKey)}`}
              </button>
            ))}
          </div>
          <div className="flex bg-paper-0 border border-line rounded-lg p-0.5">
            {RANGES.map(r => (
              <button key={r.label} onClick={() => setRange(r.days)}
                className={`px-3 py-1 text-xs font-medium rounded-md transition-all ${
                  range === r.days ? 'bg-rose-100 text-burgundy-900 shadow-sm' : 'text-ink-500 hover:text-ink-900 hover:bg-paper-50'
                }`}>
                {r.label === 'All' ? t('all') : r.label}
              </button>
            ))}
          </div>
        </>} />

      {/* Tabs */}
      <div className="flex gap-1 mb-6 border-b border-line/60 pb-px overflow-x-auto no-scrollbar">
        {TABS.map(tb => (
          <button key={tb.key} onClick={() => setTab(tb.key)}
            className={`px-4 py-2.5 text-sm font-semibold border-b-2 transition-all whitespace-nowrap ${
              tab === tb.key ? 'border-burgundy-800 text-burgundy-800' : 'border-transparent text-ink-500 hover:text-ink-900 hover:border-line'
            }`}>
            {t(tb.labelKey)}
          </button>
        ))}
      </div>

      {/* --- Sales Report --- */}
      {tab === 'Sales' && (
        <div className="animate-fade-in">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
            <StatCard label={t('totalOrdersLabel')} value={salesData.kpis.orders} icon="🛍️" tone="brand" />
            <StatCard label={t('totalRevenue')} value={money(salesData.kpis.revenue)} icon="💰" tone="success" />
            <StatCard label={t('itemsSoldLabel')} value={salesData.kpis.items} icon="📦" tone="info" />
          </div>
          <div className="card overflow-hidden">
            <div className="px-4 py-3 bg-paper-50 border-b border-line flex justify-between items-center">
              <span className="font-semibold text-ink-900">{t('salesLineItems')}</span>
              <ExportButton data={salesData.lines} filename={`Sales_Report_${range}d`} columns={[
                { key: 'date', label: t('date') }, { key: 'order', label: t('orderIdCol') }, 
                { key: 'customer', label: t('customer') }, { key: 'product', label: t('product') },
                { key: 'qty', label: t('quantity') }, { key: 'price', label: t('price') },
                { key: 'total', label: t('totalLabel') }, { key: 'status', label: t('status') }
              ]} />
            </div>
            {salesData.lines.length > 0 ? (
              <DataTable rows={salesData.lines} columns={[
                { key: 'date', label: t('date') },
                { key: 'order', label: t('orderIdCol'), mono: true },
                { key: 'customer', label: t('customer') },
                { key: 'product', label: t('product') },
                { key: 'qty', label: t('qty'), right: true, mono: true },
                { key: 'total', label: t('totalLabel'), right: true, mono: true, render: r => money(r.total) },
                { key: 'status', label: t('status'), render: r => <span className="text-[10px] uppercase tracking-wider">{t(r.status, r.status)}</span> },
              ]} />
            ) : <EmptyState title={t('noSalesPeriod')} type="sales" />}
          </div>
        </div>
      )}

      {/* --- Purchase Report --- */}
      {tab === 'Purchase' && (
        <div className="animate-fade-in">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mb-6">
            <StatCard label={t('totalPosLabel')} value={purchaseData.kpis.orders} icon="🚚" tone="brand" />
            <StatCard label={t('totalSpendLabel')} value={money(purchaseData.kpis.spend)} icon="💸" tone="danger" />
          </div>
          <div className="card overflow-hidden">
            <div className="px-4 py-3 bg-paper-50 border-b border-line flex justify-between items-center">
              <span className="font-semibold text-ink-900">{t('procLineItems')}</span>
              <ExportButton data={purchaseData.lines} filename={`Purchase_Report_${range}d`} columns={[
                { key: 'date', label: t('date') }, { key: 'order', label: t('reference') }, 
                { key: 'vendor', label: t('vendor') }, { key: 'product', label: t('product') },
                { key: 'qty', label: t('quantity') }, { key: 'cost', label: t('unitCostLabel') },
                { key: 'total', label: t('totalLabel') }, { key: 'status', label: t('status') }
              ]} />
            </div>
            {purchaseData.lines.length > 0 ? (
              <DataTable rows={purchaseData.lines} columns={[
                { key: 'date', label: t('date') },
                { key: 'order', label: t('reference'), mono: true },
                { key: 'vendor', label: t('vendor') },
                { key: 'product', label: t('product') },
                { key: 'qty', label: t('qty'), right: true, mono: true },
                { key: 'total', label: t('totalLabel'), right: true, mono: true, render: r => money(r.total) },
                { key: 'status', label: t('status'), render: r => <span className="text-[10px] uppercase tracking-wider">{t(r.status, r.status)}</span> },
              ]} />
            ) : <EmptyState title={t('noPurchasesPeriod')} type="default" />}
          </div>
        </div>
      )}

      {/* --- Mfg Report --- */}
      {tab === 'Manufacturing' && (
        <div className="animate-fade-in">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mb-6">
            <StatCard label={t('workOrdersLabel')} value={mfgData.kpis.orders} icon="⚙️" tone="brand" />
            <StatCard label={t('finishedGoodsProduced')} value={mfgData.kpis.produced} icon="🏆" tone="success" />
          </div>
          <div className="card overflow-hidden">
            <div className="px-4 py-3 bg-paper-50 border-b border-line flex justify-between items-center">
              <span className="font-semibold text-ink-900">{t('productionOutput')}</span>
              <ExportButton data={mfgData.lines} filename={`Mfg_Report_${range}d`} columns={[
                { key: 'date', label: t('date') }, { key: 'order', label: t('moRefCol') }, 
                { key: 'product', label: t('finishedProduct') }, { key: 'qty', label: t('quantity') },
                { key: 'assignee', label: t('assignee') }, { key: 'status', label: t('status') }
              ]} />
            </div>
            {mfgData.lines.length > 0 ? (
              <DataTable rows={mfgData.lines} columns={[
                { key: 'date', label: t('date') },
                { key: 'order', label: t('moRefCol'), mono: true },
                { key: 'product', label: t('product') },
                { key: 'qty', label: t('qty'), right: true, mono: true },
                { key: 'assignee', label: t('assignee') },
                { key: 'status', label: t('status'), render: r => <span className="text-[10px] uppercase tracking-wider">{t(r.status, r.status)}</span> },
              ]} />
            ) : <EmptyState title={t('noProdPeriod')} type="manufacturing" />}
          </div>
        </div>
      )}

      {/* --- Inventory Aging --- */}
      {tab === 'Inventory Aging' && (
        <div className="animate-fade-in">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
            <StatCard label={t('totalStockedProducts')} value={agingData.length} icon="🏭" tone="info" />
            <StatCard label={t('slowMovingItems')} value={agingData.filter(a => a.ageDays > 90).length} icon="🐌" tone="danger" />
            <StatCard label={t('valueSlowStock')} value={money(agingData.filter(a => a.ageDays > 90).reduce((s, a) => s + a.value, 0))} icon="📉" tone="danger" />
          </div>
          <div className="card overflow-hidden">
            <div className="px-4 py-3 bg-paper-50 border-b border-line flex items-center justify-between">
              <span className="font-semibold text-ink-900">{t('inventoryAgingAnalysis')}</span>
              <ExportButton data={agingData} filename="Inventory_Aging_Report" columns={[
                { key: 'reference', label: t('reference') }, { key: 'name', label: t('product') },
                { key: 'stock', label: t('stock') }, { key: 'value', label: t('valueLabel') },
                { key: 'ageDays', label: t('ageDaysCol') }, { key: 'status', label: t('status') }
              ]} />
            </div>
            {agingData.length > 0 ? (
              <DataTable rows={agingData} columns={[
                { key: 'reference', label: t('reference'), mono: true },
                { key: 'name', label: t('product'), render: r => <span className="font-medium text-ink-900">{r.name}</span> },
                { key: 'stock', label: t('stock'), right: true, mono: true },
                { key: 'value', label: t('valueLabel'), right: true, mono: true, render: r => money(r.value) },
                { key: 'ageDays', label: t('ageDaysCol'), right: true, mono: true, render: r => (
                  <span className={`font-semibold ${r.ageDays > 90 ? 'text-danger' : r.ageDays > 30 ? 'text-warning' : 'text-success'}`}>
                    {r.ageDays}d
                  </span>
                )},
                { key: 'status', label: t('status'), render: r => <Chip tone={r.tone}>{r.status}</Chip> }
              ]} />
            ) : <EmptyState title={t('noActiveInventory')} type="product" />}
          </div>
        </div>
      )}

    </div>
  )
}
