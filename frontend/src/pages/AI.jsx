import { useEffect, useState, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import api, { money } from '../api'
import { useAuth } from '../auth'
import { useI18n } from '../i18n'
import { useFeedback } from '../components/FeedbackContext'
import { PageHeader, Chip, Spinner, Avatar, ProgressBar } from '../components/ui'

const SEV = { critical: 'danger', warning: 'warning', info: 'info' }

const SUGGESTED_PROMPTS = [
  'Which raw materials will run out this week?',
  "Summarize today's cluster attendance & pending wages",
  'Which craft line has the highest defect rate?',
  'Show production bottlenecks & ETAs',
]

function InsightCard({ title, icon, children, glow = false, action = null }) {
  return (
    <div className={`card p-6 relative overflow-hidden ${glow ? 'ring-1 ring-burgundy-800/30 shadow-lg shadow-burgundy-900/5' : ''}`}>
      {glow && <div className="absolute -right-20 -top-20 w-40 h-40 bg-rose-200/40 blur-3xl rounded-full" />}
      <div className="flex flex-wrap items-center justify-between gap-2 mb-5 relative z-10">
        <div className="flex items-center gap-2 text-sm font-bold text-ink-900 uppercase tracking-wider">
          <span className="text-lg">{icon}</span> {title}
        </div>
        {action}
      </div>
      <div className="relative z-10">{children}</div>
    </div>
  )
}

function AIChat() {
  const { t } = useI18n()
  const [msgs, setMsgs] = useState([
    { role: 'ai', isGreeting: true }
  ])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const endRef = useRef(null)
  const prompts = [t('aiPrompt1'), t('aiPrompt2'), t('aiPrompt3'), t('aiPrompt4')]

  const ask = async (text) => {
    const prompt = (text ?? input).trim()
    if (!prompt || sending) return
    setMsgs((m) => [...m, { role: 'user', text: prompt }])
    if (text === undefined) setInput('')
    setSending(true)
    try {
      const { data } = await api.post('/ai/chat', { message: prompt })
      setMsgs((m) => [...m, { role: 'ai', text: data.reply }])
    } catch (err) {
      setMsgs((m) => [...m, { role: 'ai', text: err.response?.data?.detail || 'Could not reach AI service.' }])
    } finally {
      setSending(false)
    }
  }

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [msgs])

  return (
    <div className="card flex flex-col h-[640px] border border-burgundy-800/20 shadow-xl shadow-burgundy-900/5 bg-gradient-to-b from-white to-rose-50/30">
      <div className="p-4 bg-burgundy-800 text-white rounded-t-2xl flex items-center gap-3">
        <div className="relative">
          <Avatar name="SVANA AI" size="sm" />
          <div className="absolute bottom-0 right-0 w-2.5 h-2.5 bg-success rounded-full border-2 border-burgundy-800" />
        </div>
        <div>
          <div className="font-semibold text-sm">{t('aiPageTitle')}</div>
          <div className="text-[10px] text-rose-200 uppercase tracking-widest">{t('liveErpConnected')}</div>
        </div>
      </div>

      {/* Prompt chips */}
      <div className="px-3 py-2 bg-paper-50 border-b border-line flex flex-wrap gap-1.5">
        {prompts.map((p) => (
          <button
            key={p}
            type="button"
            disabled={sending}
            onClick={() => ask(p)}
            className="text-[11px] px-2.5 py-1 rounded-full bg-white border border-line text-ink-700 hover:border-burgundy-800 hover:text-burgundy-800 transition-colors text-left"
          >
            {p}
          </button>
        ))}
      </div>

      <div className="flex-1 p-4 overflow-y-auto space-y-4">
        {msgs.map((m, i) => (
          <div key={i} className={`flex gap-3 ${m.role === 'user' ? 'flex-row-reverse' : ''}`}>
            {m.role === 'ai' && <Avatar name="AI" size="xs" className="shrink-0 mt-1" />}
            <div className={`p-3 rounded-2xl text-sm max-w-[85%] whitespace-pre-line ${
              m.role === 'user' ? 'bg-burgundy-800 text-white rounded-tr-sm' : 'bg-white border border-line shadow-sm text-ink-900 rounded-tl-sm'
            }`}>
              {m.isGreeting ? t('aiGreeting') : m.text}
            </div>
          </div>
        ))}
        {sending && (
          <div className="text-xs text-ink-400 italic">Analyzing live cluster data…</div>
        )}
        <div ref={endRef} />
      </div>

      <form onSubmit={(e) => { e.preventDefault(); ask() }} className="p-4 bg-white border-t border-line rounded-b-2xl flex gap-2">
        <input className="input flex-1 bg-paper-50" placeholder={t('aiAskPlaceholder')}
          value={input} onChange={(e) => setInput(e.target.value)} />
        <button type="submit" className="btn-primary px-4" disabled={!input.trim() || sending}>↑</button>
      </form>
    </div>
  )
}

export default function AI() {
  const { toast } = useFeedback()
  const { can } = useAuth()
  const { t } = useI18n()
  const nav = useNavigate()
  const canPurchase = can('Purchase', 'create')
  const canMfgEdit = can('Manufacturing', 'edit')
  const [forecast, setForecast] = useState(null)
  const [vendors, setVendors] = useState([])
  const [mfg, setMfg] = useState(null)
  const [artisanAi, setArtisanAi] = useState(null)
  const [busy, setBusy] = useState(false)
  const [draftingPo, setDraftingPo] = useState(false)
  const [rebalancingMo, setRebalancingMo] = useState(null)

  const load = () => {
    api.get('/ai/forecast').then((r) => setForecast(r.data))
    api.get('/ai/vendors').then((r) => setVendors(r.data))
    api.get('/ai/manufacturing').then((r) => setMfg(r.data))
    api.get('/ai/artisans').then((r) => setArtisanAi(r.data)).catch(() => setArtisanAi(null))
  }

  useEffect(() => { load() }, [])

  const regen = async () => {
    setBusy(true)
    try {
      await api.post('/ai/regenerate')
      toast('AI insights refreshed from live cluster data', 'success')
      load()
    } catch (e) {
      toast(e.response?.data?.detail || 'Only administrators can regenerate insights', 'danger')
    } finally {
      setBusy(false)
    }
  }

  const draftRestockPo = async () => {
    setDraftingPo(true)
    try {
      const { data } = await api.post('/ai/auto-draft-po', {})
      const refs = (data.created_pos || []).map((p) => p.reference).join(', ')
      toast(`Created ${data.count} Draft Restock PO(s): ${refs}`, 'success')
      load()
    } catch (e) {
      toast(e.response?.data?.detail || 'No restock items eligible right now', 'danger')
    } finally {
      setDraftingPo(false)
    }
  }

  const applyRebalance = async (rec) => {
    setRebalancingMo(rec.mo_id)
    try {
      const { data } = await api.post('/ai/rebalance-mo', {
        mo_id: rec.mo_id,
        target_work_center_id: rec.target_work_center_id,
        reason: rec.reason,
      })
      toast(`Reassigned ${data.mo_reference} to ${data.target_work_center}`, 'success')
      load()
    } catch (e) {
      toast(e.response?.data?.detail || 'Failed to rebalance batch', 'danger')
    } finally {
      setRebalancingMo(null)
    }
  }

  if (!forecast) return <Spinner />

  const hasAtRisk = forecast.some((f) => f.severity === 'critical' || f.severity === 'warning')

  return (
    <div className="animate-fade-in pb-10">
      <PageHeader title={t('aiPageTitle')} subtitle={t('aiPageSub')}
        actions={
          <button className="btn-primary shadow-lg shadow-burgundy-900/20 flex items-center gap-2 leading-snug" onClick={regen} disabled={busy}>
            {busy ? '🧠 Analyzing...' : t('regenInsights')}
          </button>
        } />

      <div className="grid lg:grid-cols-3 gap-6">
        {/* Left Col: Insights */}
        <div className="lg:col-span-2 space-y-6">

          <InsightCard
            title={t('ewmaTitle')}
            icon="🔮"
            glow
            action={canPurchase && hasAtRisk && (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={draftRestockPo}
                  disabled={draftingPo}
                  className="btn-primary py-1.5 px-3 text-xs leading-snug"
                >
                  {draftingPo ? 'Drafting PO…' : t('draftRestockPo')}
                </button>
                <button type="button" onClick={() => nav('/purchase')} className="text-xs text-burgundy-800 hover:underline">
                  POs →
                </button>
              </div>
            )}
          >
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-ink-500 text-[11px] uppercase tracking-wider border-b border-line/40">
                    <th className="text-left py-2 pb-3">{t('materialCraftCol')}</th>
                    <th className="text-right pb-3">{t('ewmaDayCol')}</th>
                    <th className="text-right pb-3">{t('leadTimeCol')}</th>
                    <th className="text-right pb-3">{t('freeCol')}</th>
                    <th className="text-right pb-3">{t('runoutCol')}</th>
                    <th className="text-right pb-3">{t('reorderQtyCol')}</th>
                    <th className="text-right pb-3">{t('riskCol')}</th>
                  </tr>
                </thead>
                <tbody>
                  {forecast.map((f) => (
                    <tr key={f.product_id} className="border-b border-line/40 last:border-0 hover:bg-paper-50 transition-colors">
                      <td className="py-3 font-medium text-ink-900">{f.product}</td>
                      <td className="text-right font-mono text-ink-600">{f.daily_velocity}</td>
                      <td className="text-right font-mono text-ink-400 text-xs">{f.lead_time_days}d</td>
                      <td className="text-right font-mono text-ink-600">{f.free_to_use_qty}</td>
                      <td className="text-right font-mono font-semibold">
                        {f.runout_days == null ? <span className="text-ink-300">—</span> : (
                          <span className={f.runout_days <= 7 ? 'text-danger' : f.runout_days <= 14 ? 'text-warning' : 'text-success'}>
                            {f.runout_days}d
                          </span>
                        )}
                      </td>
                      <td className="text-right font-mono font-bold text-burgundy-800">{f.recommended_reorder_qty || '—'}</td>
                      <td className="text-right">
                        <Chip tone={SEV[f.severity]}>{f.severity === 'critical' ? `🔥 ${t('Critical')}` : f.severity === 'warning' ? `⚠️ ${t('Warning')}` : `✅ ${t('Safe')}`}</Chip>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </InsightCard>

          {/* Artisan Cluster Capacity & Skill Mentoring */}
          {artisanAi && (
            <InsightCard title={t('clusterCapTitle')} icon="🧶">
              <div className="grid sm:grid-cols-2 gap-4 mb-4">
                {artisanAi.cluster_utilization.map((c) => (
                  <div key={c.cluster} className="p-3.5 rounded-xl bg-paper-50 border border-line space-y-2">
                    <div className="flex justify-between items-center">
                      <span className="font-semibold text-sm text-ink-900">{c.cluster}</span>
                      <Chip tone={c.utilization_pct >= 75 ? 'success' : 'warning'}>{c.utilization_pct}% {t('activeLabel')}</Chip>
                    </div>
                    <ProgressBar value={c.utilization_pct} max={100} tone={c.utilization_pct >= 75 ? 'success' : 'warning'} />
                    <div className="flex justify-between text-xs text-ink-500">
                      <span>{c.present_today}/{c.active_artisans} {t('presentLabel')} · {c.units_14d} {t('units14d')}</span>
                      <span className="font-mono font-semibold text-burgundy-800">{money(c.pending_wages)} {t('dueLabel')}</span>
                    </div>
                  </div>
                ))}
              </div>
              {artisanAi.mentoring_alerts?.length > 0 && (
                <div className="pt-3 border-t border-line/60 space-y-2">
                  <div className="text-[10px] uppercase font-bold text-ink-500 tracking-wider">{t('mentoringAlertsTitle')}</div>
                  {artisanAi.mentoring_alerts.map((m) => (
                    <div key={m.artisan_id} className="p-3 rounded-xl bg-warning-bg/60 border border-warning/20 text-xs text-ink-800">
                      <span className="font-semibold">{m.artisan}:</span> {m.recommendation}
                    </div>
                  ))}
                </div>
              )}

              {artisanAi.rebalance_recommendations?.length > 0 && (
                <div className="pt-3 mt-3 border-t border-line/60 space-y-2">
                  <div className="text-[10px] uppercase font-bold text-burgundy-800 tracking-wider">
                    {t('rebalanceTitle')}
                  </div>
                  {artisanAi.rebalance_recommendations.map((rec) => (
                    <div
                      key={rec.mo_id}
                      className="p-3 rounded-xl bg-rose-50/70 border border-burgundy-800/20 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                    >
                      <div className="text-xs space-y-0.5">
                        <div className="font-semibold text-ink-900">
                          <span className="font-mono text-burgundy-800">{rec.mo_reference}</span> · {rec.product}
                        </div>
                        <div className="text-ink-600">{rec.reason}</div>
                        <div className="text-[11px] text-emerald-700 font-medium">
                          {t('optimalTarget')}: {rec.target_work_center} ({rec.skill_match})
                        </div>
                      </div>
                      {canMfgEdit && (
                        <button
                          type="button"
                          disabled={rebalancingMo === rec.mo_id}
                          onClick={() => applyRebalance(rec)}
                          className="btn-primary py-1.5 px-3 text-xs shrink-0 leading-snug"
                        >
                          {rebalancingMo === rec.mo_id ? 'Reassigning…' : t('reassignCluster')}
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </InsightCard>
          )}

          <div className="grid sm:grid-cols-2 gap-6">
            <InsightCard title={t('supplierIntelTitle')} icon="🤝">
              <div className="space-y-4">
                {vendors.map((v, i) => (
                  <div key={v.vendor_id} className="flex items-center justify-between p-3 rounded-xl border border-line bg-paper-50 hover:border-rose-200 transition-colors">
                    <div>
                      <div className="font-semibold text-sm text-ink-900 flex items-center gap-2 mb-1">
                        {v.vendor_name}
                        {i === 0 && <span className="bg-success text-white text-[9px] uppercase font-bold px-1.5 py-0.5 rounded shadow-sm">Top Pick</span>}
                      </div>
                      <div className="text-xs text-ink-500 flex items-center gap-3">
                        <span title="On Time Delivery">⏱️ {v.on_time_pct}%</span>
                        <span title="Order Fulfillment">📦 {v.fulfillment_pct}%</span>
                        <span title="Price Index">💲 {v.price_index}</span>
                      </div>
                    </div>
                    <div className="flex flex-col items-end">
                      <div className="text-[10px] text-ink-400 font-bold uppercase tracking-widest mb-0.5">Score</div>
                      <div className="font-display text-2xl text-burgundy-800 leading-none">{v.overall}</div>
                    </div>
                  </div>
                ))}
              </div>
            </InsightCard>

            <InsightCard title={t('prodRiskTitle')} icon="⚙️">
              <div className="space-y-4">
                {mfg?.risks?.length ? mfg.risks.map((r, i) => (
                  <div key={i} className="flex items-start gap-3 p-3 rounded-xl border border-line bg-paper-50">
                    <div className="mt-0.5">
                      {r.severity === 'critical' ? <span className="text-danger text-lg">⚠️</span> : <span className="text-warning text-lg">⚡</span>}
                    </div>
                    <div>
                      <div className="text-sm font-semibold text-ink-900 font-mono mb-1">{r.mo}</div>
                      <div className="text-xs text-ink-600 leading-relaxed">{r.detail}</div>
                    </div>
                  </div>
                )) : (
                  <div className="text-center py-6 text-success text-sm bg-success-bg/50 rounded-xl border border-success/20">
                    ✅ {t('noProductionRisks')}
                  </div>
                )}

                {artisanAi?.mo_eta_predictions?.length > 0 && (
                  <div className="mt-4 pt-4 border-t border-line/50">
                    <div className="text-[10px] uppercase font-bold text-ink-500 tracking-wider mb-2">{t('predictedEtasTitle')}</div>
                    <div className="space-y-1.5">
                      {artisanAi.mo_eta_predictions.map((e) => (
                        <div key={e.mo} className="flex justify-between text-xs items-center">
                          <span className="font-mono text-ink-700">{e.mo} · {e.product}</span>
                          <span className="font-semibold text-burgundy-800">{e.estimated_days}d ({e.estimated_date})</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {mfg?.bottlenecks?.length > 0 && (
                  <div className="mt-4 pt-4 border-t border-line/50">
                    <div className="text-[10px] uppercase font-bold text-ink-500 tracking-wider mb-3">{t('bottlenecksTitle')}</div>
                    <div className="space-y-2">
                      {mfg.bottlenecks.map((b, i) => (
                        <div key={i} className="flex justify-between text-sm items-center">
                          <span className="text-ink-600">{b.work_center}</span>
                          <span className="font-mono font-semibold text-danger bg-danger-bg px-2 py-0.5 rounded">{b.queued_hours}h queued</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </InsightCard>
          </div>
        </div>

        {/* Right Col: Live Chat */}
        <div className="lg:col-span-1">
          <AIChat />
        </div>
      </div>
    </div>
  )
}
