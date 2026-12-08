import { useState, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import api from '../api'
import { useAuth } from '../auth'
import { useI18n } from '../i18n'
import { PageHeader, Field } from '../components/ui'

const ROLE_BADGE = {
  'System Administrator': 'bg-burgundy-800 text-white',
  'Admin':                'bg-burgundy-800 text-white',
  'Sales Administrator':  'bg-info-bg text-info',
  'Purchase Administrator': 'bg-warning-bg text-warning',
  'Manufacturing Administrator': 'bg-success-bg text-success',
  'Inventory Manager':    'bg-neutral-bg text-neutral',
  'Business Owner':       'bg-rose-100 text-burgundy-800',
  'Normal User':          'bg-paper-50 text-ink-600',
  'Customer':             'bg-info-bg text-info',
}

const AVATAR_SIZE_MAP = {
  16: 'w-16 h-16',
  20: 'w-20 h-20',
  24: 'w-24 h-24',
}

function Avatar({ user, size = 24, onUpload, onError }) {
  const inputRef = useRef()
  const dimClass = AVATAR_SIZE_MAP[size] || 'w-24 h-24'

  const handleFile = (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
      onError?.('Photo must be PNG, JPEG, or WebP')
      return
    }
    if (file.size > 500 * 1024) {
      onError?.('Photo must be smaller than 500 KB')
      return
    }
    const reader = new FileReader()
    reader.onload = () => onUpload(reader.result)
    reader.readAsDataURL(file)
  }

  return (
    <div className="relative group">
      {user.photo ? (
        <img src={user.photo} alt={user.name}
          className={`${dimClass} rounded-2xl object-cover border-4 border-rose-200`} />
      ) : (
        <div className={`${dimClass} rounded-2xl bg-rose-200 text-burgundy-800 grid place-items-center font-display text-5xl border-4 border-white shadow-lg`}>
          {user.name?.[0] || 'U'}
        </div>
      )}
      {onUpload && (
        <>
          <button
            onClick={() => inputRef.current.click()}
            className="absolute inset-0 rounded-2xl bg-black/40 text-white text-xs opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center"
          >
            Change photo
          </button>
          <input ref={inputRef} type="file" accept="image/*" className="hidden" onChange={handleFile} />
        </>
      )}
    </div>
  )
}

export default function Profile() {
  const { user, setUser, isAdmin, logout } = useAuth()
  const { t } = useI18n()
  const nav = useNavigate()
  const admin = isAdmin()
  const [form, setForm] = useState({
    name: user?.name || '',
    address: user?.address || '',
    mobile: user?.mobile || '',
    position: user?.position || '',
    photo: user?.photo || '',
  })
  const [saved, setSaved] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [pwForm, setPwForm] = useState({ current_password: '', new_password: '', confirm: '' })
  const [pwMsg, setPwMsg] = useState('')
  const [pwErr, setPwErr] = useState('')
  const [pwBusy, setPwBusy] = useState(false)

  const set = k => e => setForm(f => ({ ...f, [k]: e.target.value }))

  const save = async () => {
    setErr(''); setBusy(true)
    try {
      const body = { name: form.name, address: form.address, mobile: form.mobile, photo: form.photo }
      if (admin) body.position = form.position
      const { data } = await api.put('/auth/me', body)
      setUser(data)
      setSaved(true); setTimeout(() => setSaved(false), 2000)
    } catch (e) {
      const detail = e?.response?.data?.detail
      setErr(Array.isArray(detail) ? detail.map(d => d.msg).join(', ') : (detail || 'Save failed'))
    } finally { setBusy(false) }
  }

  const changePassword = async (e) => {
    e.preventDefault()
    setPwErr(''); setPwMsg('')
    if (pwForm.new_password !== pwForm.confirm) {
      setPwErr('New passwords do not match')
      return
    }
    setPwBusy(true)
    try {
      const { data } = await api.post('/auth/change-password', {
        current_password: pwForm.current_password,
        new_password: pwForm.new_password,
      })
      if (data.access_token) localStorage.setItem('token', data.access_token)
      setPwForm({ current_password: '', new_password: '', confirm: '' })
      setPwMsg('Password updated successfully')
    } catch (e2) {
      const detail = e2?.response?.data?.detail
      setPwErr(Array.isArray(detail) ? detail.map(d => d.msg).join(', ') : (detail || 'Password update failed'))
    } finally { setPwBusy(false) }
  }

  return (
    <div className="max-w-3xl">
      <PageHeader title={t('profileTitle')} subtitle={t('profileSub')} />

      {/* Hero card */}
      <div className="card mb-6 overflow-hidden">
        <div className="h-24 bg-burgundy-800" />
        <div className="px-6 pb-6">
          <div className="flex flex-col sm:flex-row gap-5 -mt-12 mb-4">
            <Avatar
              user={{ ...user, photo: form.photo }}
              size={24}
              onUpload={photo => { setErr(''); setForm(f => ({ ...f, photo })) }}
              onError={msg => setErr(msg)}
            />
            <div className="mt-2 sm:mt-14">
              <div className="font-display text-2xl text-ink-900 leading-none">{form.name || user?.name}</div>
              <div className="flex items-center gap-2 mt-2 flex-wrap">
                <span className={`chip text-xs ${ROLE_BADGE[user?.role] || 'bg-paper-50 text-ink-600'}`}>
                  {user?.role}
                </span>
                {user?.department && (
                  <span className="chip text-xs bg-paper-50 text-ink-600">{user.department}</span>
                )}
              </div>
            </div>
          </div>

          {/* Meta row */}
          <div className="grid sm:grid-cols-3 gap-4 text-sm border-t border-line pt-4">
            <div>
              <div className="eyebrow text-xs mb-1">{t('loginIdLabel')}</div>
              <div className="text-ink-700 font-mono">{user?.login_id}</div>
            </div>
            <div>
              <div className="eyebrow text-xs mb-1">{t('email')}</div>
              <div className="text-ink-700">{user?.email}</div>
            </div>
            <div>
              <div className="eyebrow text-xs mb-1">{t('lastLoginCol')}</div>
              <div className="text-ink-700">
                {user?.last_login ? new Date(user.last_login).toLocaleString() : t('thisSession')}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Edit form */}
      <div className="card p-6">
        <div className="eyebrow mb-4">{t('editDetails')}</div>
        {err && <div className="mb-4 p-3 bg-danger-bg text-danger rounded-xl text-sm">{err}</div>}
        <div className="grid sm:grid-cols-2 gap-4">
          <Field label={t('fullName')}>
            <input className="input" value={form.name} onChange={set('name')} />
          </Field>
          <Field label={t('mobileNumber')}>
            <input className="input" value={form.mobile} onChange={set('mobile')} />
          </Field>
          <Field label={t('address')}>
            <input className="input" value={form.address} onChange={set('address')} />
          </Field>
          <Field label={`${t('email')} ${t('readOnlyTag')}`}>
            <input className="input bg-paper-50 text-ink-400" disabled value={user?.email || ''} />
          </Field>
          <Field label={`${t('positionLabel')}${admin ? '' : ` ${t('readOnlyTag')}`}`}>
            <input
              className={`input ${admin ? '' : 'bg-paper-50 text-ink-400'}`}
              disabled={!admin}
              value={form.position}
              onChange={set('position')}
            />
          </Field>
          <Field label={`${t('department')} ${t('readOnlyTag')}`}>
            <input className="input bg-paper-50 text-ink-400" disabled value={user?.department || ''} />
          </Field>
        </div>

        {/* Permissions summary */}
        <div className="mt-6 p-4 rounded-xl bg-paper-50 border border-line">
          <div className="eyebrow text-xs mb-2">{t('permissionSummary')}</div>
          <div className="text-sm text-ink-600">
            {user?.role === 'System Administrator' || user?.role === 'Admin'
              ? t('fullAccessDesc')
              : `${t('roleLabel')}: ${user?.role}.`}
          </div>
        </div>

        <div className="flex items-center gap-3 mt-6">
          <button className="btn-primary" onClick={save} disabled={busy}>
            {busy ? t('saving') : t('saveChanges')}
          </button>
          <button className="btn-secondary text-rose-600 hover:bg-rose-50 border-rose-200" onClick={() => { logout(); nav('/login') }}>
            {t('logout')}
          </button>
          {saved && <span className="text-success text-sm font-medium">{t('savedSuccess')}</span>}
        </div>
        {!admin && (
          <p className="text-xs text-ink-400 mt-3">
            Email and department are managed by the system administrator. Hover your photo to upload a new one.
          </p>
        )}
      </div>

      {/* Change Password */}
      <form onSubmit={changePassword} className="card p-6 mt-6">
        <div className="eyebrow mb-4">{t('securityChangePw')}</div>
        {pwErr && <div className="mb-4 p-3 bg-danger-bg text-danger rounded-xl text-sm">{pwErr}</div>}
        {pwMsg && <div className="mb-4 p-3 bg-success-bg text-success rounded-xl text-sm">{pwMsg}</div>}
        <div className="grid sm:grid-cols-3 gap-4">
          <Field label={t('currentPw')}>
            <input className="input" type="password" value={pwForm.current_password}
              onChange={e => setPwForm(f => ({ ...f, current_password: e.target.value }))} required />
          </Field>
          <Field label={t('newPw')}>
            <input className="input" type="password" value={pwForm.new_password}
              onChange={e => setPwForm(f => ({ ...f, new_password: e.target.value }))} required />
          </Field>
          <Field label={t('confirmNewPw')}>
            <input className="input" type="password" value={pwForm.confirm}
              onChange={e => setPwForm(f => ({ ...f, confirm: e.target.value }))} required />
          </Field>
        </div>
        <div className="mt-4">
          <button className="btn-secondary" type="submit" disabled={pwBusy}>
            {pwBusy ? t('updating') : t('updatePw')}
          </button>
        </div>
      </form>
    </div>
  )
}
