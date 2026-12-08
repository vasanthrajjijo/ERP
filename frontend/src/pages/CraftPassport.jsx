import { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import axios from 'axios'
import { useI18n } from '../i18n'
import QrCodeSvg from '../components/QrCodeSvg'
import { getProductImage } from '../data/productImages'

export default function CraftPassport() {
  const { batchCode } = useParams()
  const { t, lang, setLang } = useI18n()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    setData(null)
    setError('')
    axios
      .get(`/api/public/passport/${encodeURIComponent(batchCode || '')}`)
      .then((r) => setData(r.data))
      .catch((e) => setError(e.response?.data?.detail || 'Craft Passport not found for this batch'))
  }, [batchCode])

  const shareUrl = typeof window !== 'undefined' ? window.location.href : `/passport/${batchCode}`

  const copyLink = () => {
    navigator.clipboard?.writeText(shareUrl)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <div className="min-h-screen bg-paper-50 py-8 px-4">
      <div className="max-w-xl mx-auto space-y-5">
        {/* Header Bar */}
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div>
            <div className="font-display text-2xl text-burgundy-800 leading-none">{t('brand')}</div>
            <div className="text-[10px] tracking-[0.2em] uppercase text-ink-400 mt-1">
              {data?.passport_title || t('brand')} · {t('passportSub')}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <div className="flex bg-white border border-line rounded-full p-0.5 text-[11px] font-semibold">
              {[['en', 'EN'], ['ta', 'தமிழ்'], ['hi', 'हिन्दी']].map(([code, lbl]) => (
                <button key={code} type="button" onClick={() => setLang(code)}
                  className={`px-2 py-0.5 rounded-full transition-all ${lang === code ? 'bg-burgundy-800 text-white' : 'text-ink-500 hover:text-ink-900'}`}>
                  {lbl}
                </button>
              ))}
            </div>
            <Link to="/login" className="text-xs font-semibold text-burgundy-800 hover:underline">
              {t('brand')} →
            </Link>
          </div>
        </div>

        {error ? (
          <div className="card p-8 text-center space-y-3">
            <div className="text-4xl">🏺</div>
            <h1 className="font-display text-xl text-ink-900">{t('unverifiedBatch')}</h1>
            <p className="text-sm text-ink-500">{error}</p>
          </div>
        ) : !data ? (
          <div className="card p-10 text-center text-sm text-ink-400">{t('verifyingProvenance')}</div>
        ) : (
          <>
            {/* Hero Craft Card */}
            <div className="card overflow-hidden shadow-card-lg border border-burgundy-800/15">
              <div className="gradient-brand p-5 text-white flex items-center justify-between gap-4">
                <div>
                  <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-white/15 text-[11px] font-semibold mb-2">
                    <span>✓</span> {t('fairWageCertifiedBadge')}
                  </div>
                  <h1 className="font-display text-2xl leading-tight">{data.product_name}</h1>
                  <div className="text-xs text-rose-200 font-mono mt-1">
                    Batch {data.batch_code} · SKU {data.sku || '—'}
                  </div>
                </div>
                <div className="w-16 h-16 rounded-2xl overflow-hidden bg-white shrink-0 border border-white/30">
                  <img
                    src={getProductImage(data.product_name, null, data.sku)}
                    alt={data.product_name}
                    className="w-full h-full object-cover"
                  />
                </div>
              </div>

              {/* Metrics Strip */}
              <div className="grid grid-cols-3 divide-x divide-line bg-white text-center py-4">
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-ink-400 font-bold">{t('qualityScoreLabel')}</div>
                  <div className="font-display text-2xl text-emerald-700 mt-0.5">{data.quality_score}%</div>
                </div>
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-ink-400 font-bold">{t('batchSizeLabel')}</div>
                  <div className="font-display text-2xl text-ink-900 mt-0.5">{data.inspected_qty}</div>
                </div>
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-ink-400 font-bold">{t('certifiedOnLabel')}</div>
                  <div className="text-xs font-mono font-semibold text-ink-800 mt-2">
                    {data.inspection_date ? data.inspection_date.slice(0, 10) : '—'}
                  </div>
                </div>
              </div>

              {/* Origin & QR */}
              <div className="p-5 bg-paper-50 border-t border-line flex flex-col sm:flex-row items-center gap-5">
                <QrCodeSvg value={shareUrl} size={136} label={`Craft Passport QR ${data.batch_code}`} />
                <div className="flex-1 text-center sm:text-left space-y-2">
                  <div className="text-xs uppercase tracking-wider font-bold text-ink-400">{t('originClusterLabel')}</div>
                  <div className="font-semibold text-ink-900 text-base">{data.village_cluster}</div>
                  <div className="text-xs text-ink-600">{t('craftTraditionLabel')}: {data.craft_tradition}</div>
                  <div className="flex flex-wrap gap-2 justify-center sm:justify-start pt-1">
                    <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-800 text-[11px] font-semibold">
                      {t('directWageVerified')}
                    </span>
                    <button
                      type="button"
                      onClick={copyLink}
                      className="px-2.5 py-1 rounded-full bg-white border border-line text-[11px] font-semibold text-ink-700 hover:border-burgundy-800"
                    >
                      {copied ? t('copiedLink') : t('copyPassportLink')}
                    </button>
                  </div>
                </div>
              </div>
            </div>

            {/* Makers (Zero PII — First Names & Skills Only) */}
            <div className="card p-5 space-y-3">
              <div className="eyebrow">{t('handsBehindCraft')}</div>
              {data.artisans?.length > 0 ? (
                <div className="grid sm:grid-cols-2 gap-3">
                  {data.artisans.map((a, idx) => (
                    <div key={idx} className="p-3 rounded-xl bg-paper-50 border border-line flex items-center gap-3">
                      <div className="w-9 h-9 rounded-full bg-burgundy-800 text-white grid place-items-center font-display font-semibold text-sm shrink-0">
                        {a.first_name?.[0] || 'A'}
                      </div>
                      <div className="min-w-0">
                        <div className="font-semibold text-sm text-ink-900 truncate">{a.first_name}</div>
                        <div className="text-xs text-ink-500 truncate">{a.primary_skill}</div>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-xs text-ink-500">Crafted collaboratively by {data.village_cluster}</div>
              )}
            </div>

            {/* Natural Raw Materials */}
            <div className="card p-5 space-y-3">
              <div className="eyebrow">{t('naturalRawMaterials')}</div>
              {data.raw_materials?.length > 0 ? (
                <div className="divide-y divide-line">
                  {data.raw_materials.map((m, idx) => (
                    <div key={idx} className="py-2 flex items-center justify-between text-sm">
                      <span className="font-medium text-ink-900">{m.name}</span>
                      <span className="font-mono text-xs text-ink-500">
                        {m.qty_per_unit} {m.unit} / craft
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-xs text-ink-500">Locally sourced natural craft inputs</div>
              )}
            </div>

            {/* Traceability Timeline */}
            <div className="card p-5 space-y-3">
              <div className="eyebrow">{t('provenanceTimeline')}</div>
              <ol className="space-y-3 text-sm border-l-2 border-burgundy-800/25 pl-4 ml-1">
                <li>
                  <div className="font-semibold text-ink-900">{t('step1Raw')}</div>
                  <div className="text-xs text-ink-500">
                    {(data.raw_materials || []).map((m) => m.name).join(', ') || 'Sustainable village inputs'}
                  </div>
                </li>
                <li>
                  <div className="font-semibold text-ink-900">{t('step2Handcrafted')} {data.village_cluster}</div>
                  <div className="text-xs text-ink-500">
                    {data.production_stages?.length ? data.production_stages.join(' → ') : data.craft_tradition}
                  </div>
                </li>
                <li>
                  <div className="font-semibold text-ink-900">{t('step3QcPassed')} ({data.qc_reference})</div>
                  <div className="text-xs text-ink-500">
                    {t('qualityScoreLabel')} {data.quality_score}% · {data.defects_found} {t('defectsLabel')} ({data.inspected_qty} {t('units')})
                  </div>
                </li>
                <li>
                  <div className="font-semibold text-emerald-700">{t('step4FairWage')}</div>
                  <div className="text-xs text-ink-500">{t('fairWageTrackedBy')}</div>
                </li>
              </ol>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
