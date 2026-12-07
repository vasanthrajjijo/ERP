import { createContext, useCallback, useContext, useState } from 'react'
import { Modal, Toast } from './ui'

const FeedbackCtx = createContext(null)

export function FeedbackProvider({ children }) {
  const [toasts, setToasts] = useState([])
  const [confirmState, setConfirmState] = useState(null)

  const toast = useCallback((message, tone = 'success') => {
    const id = Date.now() + Math.random()
    setToasts((prev) => [...prev, { id, message, tone }])
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id))
    }, 3500)
  }, [])

  const confirm = useCallback(({
    title = 'Please Confirm',
    message = 'Are you sure you want to continue?',
    confirmLabel = 'Confirm',
    cancelLabel = 'Cancel',
    tone = 'danger',
  }) => {
    return new Promise((resolve) => {
      setConfirmState({ title, message, confirmLabel, cancelLabel, tone, resolve })
    })
  }, [])

  const closeConfirm = (result) => {
    if (confirmState?.resolve) confirmState.resolve(result)
    setConfirmState(null)
  }

  return (
    <FeedbackCtx.Provider value={{ toast, confirm }}>
      {children}

      {/* Stacked Toasts */}
      <div className="fixed bottom-6 right-6 z-[200] flex flex-col gap-2 pointer-events-none">
        {toasts.map((t) => (
          <div key={t.id} className="pointer-events-auto">
            <Toast
              message={t.message}
              tone={t.tone}
              onClose={() => setToasts((prev) => prev.filter((x) => x.id !== t.id))}
            />
          </div>
        ))}
      </div>

      {/* Confirmation Modal */}
      {confirmState && (
        <Modal title={confirmState.title} onClose={() => closeConfirm(false)} size="max-w-md">
          <p className="text-sm text-ink-600 leading-relaxed mb-6">{confirmState.message}</p>
          <div className="flex justify-end gap-2">
            <button className="btn-secondary" onClick={() => closeConfirm(false)}>
              {confirmState.cancelLabel}
            </button>
            <button
              className={confirmState.tone === 'danger' ? 'btn-danger' : 'btn-primary'}
              onClick={() => closeConfirm(true)}
            >
              {confirmState.confirmLabel}
            </button>
          </div>
        </Modal>
      )}
    </FeedbackCtx.Provider>
  )
}

export const useFeedback = () => useContext(FeedbackCtx)
