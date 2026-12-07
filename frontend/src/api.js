import axios from 'axios'
import { enqueueMutation, isOfflineMode } from './utils/offlineQueue'

const api = axios.create({ baseURL: '/api' })
const defaultAdapter = axios.getAdapter(axios.defaults.adapter)

api.defaults.adapter = async (cfg) => {
  const url = cfg.url || ''
  const method = (cfg.method || 'get').toLowerCase()
  const isQueueable =
    !cfg._replaying &&
    method === 'post' &&
    (url.includes('/artisans/attendance/bulk') || url.includes('/artisans/work-logs'))

  const queueOffline = () => {
    let payload = cfg.data
    if (typeof payload === 'string') {
      try { payload = JSON.parse(payload) } catch { /* keep string */ }
    }
    const type = url.includes('/attendance/bulk') ? 'attendance_bulk' : 'work_log'
    const item = enqueueMutation({ type, url, payload })
    return {
      data: { queued_offline: true, queue_item: item },
      status: 202,
      statusText: 'Accepted (Offline Queued)',
      headers: {},
      config: cfg,
    }
  }

  if (isQueueable && isOfflineMode()) {
    return queueOffline()
  }

  try {
    return await defaultAdapter(cfg)
  } catch (err) {
    if (isQueueable && !err.response) {
      return queueOffline()
    }
    throw err
  }
}

api.interceptors.request.use((cfg) => {
  const t = localStorage.getItem('token')
  if (t) cfg.headers.Authorization = `Bearer ${t}`
  return cfg
})

api.interceptors.response.use(
  (res) => res,
  (err) => {
    const url = err.config?.url || ''
    if (err.response?.status === 401 && !url.includes('/auth/login') && !url.includes('/auth/signup')) {
      localStorage.removeItem('token')
      localStorage.removeItem('user')
      window.dispatchEvent(new Event('auth:unauthorized'))
    }
    return Promise.reject(err)
  }
)

export const money = (n) =>
  '₹' + Number(n || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })

export const STATUS_TONE = {
  Draft: 'neutral', Confirmed: 'info', 'In-Progress': 'info',
  'Partially Delivered': 'warning', 'Partially Received': 'warning',
  'Fully Delivered': 'success', 'Fully Received': 'success', Done: 'success',
  Cancelled: 'danger', Available: 'success', 'Not Available': 'danger',
}

export default api
