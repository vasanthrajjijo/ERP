const QUEUE_KEY = 'svana_offline_queue_v1'
const LEGACY_QUEUE_KEY = 'kottravai_offline_queue_v1'
const SIM_KEY = 'svana_sim_offline'
const LEGACY_SIM_KEY = 'kottravai_sim_offline'

function emit(name, detail = {}) {
  window.dispatchEvent(new CustomEvent(name, { detail }))
}

export function isSimulatedOffline() {
  return (localStorage.getItem(SIM_KEY) ?? localStorage.getItem(LEGACY_SIM_KEY)) === '1'
}

export function setSimulatedOffline(enabled) {
  localStorage.setItem(SIM_KEY, enabled ? '1' : '0')
  emit('svana:offline-change', { simulated: !!enabled })
}

export function isOfflineMode() {
  return (typeof navigator !== 'undefined' && navigator.onLine === false) || isSimulatedOffline()
}

export function getQueue() {
  try {
    const raw = localStorage.getItem(QUEUE_KEY) ?? localStorage.getItem(LEGACY_QUEUE_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function saveQueue(items) {
  localStorage.setItem(QUEUE_KEY, JSON.stringify(items))
  if (localStorage.getItem(LEGACY_QUEUE_KEY)) localStorage.removeItem(LEGACY_QUEUE_KEY)
  emit('svana:queue-change', { count: items.length, items })
}

export function getPendingCount() {
  return getQueue().length
}

export function enqueueMutation({ type, url, payload, meta = {} }) {
  const queue = getQueue()
  const item = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    type,
    url,
    payload,
    meta,
    createdAt: new Date().toISOString(),
  }
  queue.push(item)
  saveQueue(queue)
  return item
}

export function clearQueue() {
  saveQueue([])
}

export function getQueuedAttendanceForDate(attDate) {
  return getQueue().filter((q) => q.type === 'attendance_bulk' && q.payload?.date === attDate)
}

export function getQueuedWorkLogs() {
  return getQueue().filter((q) => q.type === 'work_log')
}

export async function replayQueue(api) {
  const queue = getQueue()
  if (queue.length === 0) return { synced: 0, remaining: 0, errors: [] }

  const remaining = []
  const errors = []
  let synced = 0

  for (let i = 0; i < queue.length; i++) {
    const item = queue[i]
    try {
      await api.post(item.url, item.payload, { _replaying: true })
      synced += 1
    } catch (err) {
      // Network failure -> stop and keep remaining items intact for next sync
      if (!err.response) {
        remaining.push(...queue.slice(i))
        errors.push('Connection lost during sync')
        break
      }
      errors.push(err.response?.data?.detail || `Failed syncing ${item.type}`)
      remaining.push(item)
    }
  }

  saveQueue(remaining)
  if (synced > 0) {
    emit('svana:queue-synced', { synced, remaining: remaining.length })
  }
  return { synced, remaining: remaining.length, errors }
}
