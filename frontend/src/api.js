import axios from 'axios'

const api = axios.create({ baseURL: '/api' })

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
