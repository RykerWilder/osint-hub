import { useEffect } from 'react'
import Icon from './Icon.jsx'
import { TYPE_ICON } from '../lib/types.js'

const LIFETIME = 15000

function Toast({ toast, onClose }) {
  useEffect(() => {
    const t = setTimeout(onClose, LIFETIME)
    return () => clearTimeout(t)
  }, [onClose])
  const done = toast.status === 'done'
  return (
    <div role="status" className="pointer-events-auto flex w-[min(92vw,380px)] animate-pop items-start gap-3 rounded-ctl border border-line-strong bg-raised p-3.5 shadow-[0_8px_30px_rgba(0,0,0,0.45)]">
      <span className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full ${done ? 'bg-signal/15 text-signal' : 'bg-amber/15 text-amber'}`}>
        <Icon name={done ? 'check' : 'stop'} size={14} strokeWidth={2.4} />
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-[14px] font-medium">{done ? 'Search finished' : 'Search stopped'}</p>
        <p className="mt-0.5 flex items-center gap-1.5 text-[13px] text-ink-2">
          <Icon name={TYPE_ICON[toast.type] || 'search'} size={13} className="shrink-0" />
          <span className="truncate font-mono">{toast.target}</span>
          <span className="shrink-0 text-ink-3">
            · {toast.count} {toast.count === 1 ? 'result' : 'results'}
          </span>
        </p>
        <a href={`#/scan/${toast.id}`} onClick={onClose} className="mt-2 inline-flex items-center gap-1 text-[13px] font-medium text-signal hover:underline">
          Open the results
          <Icon name="enter" size={13} />
        </a>
      </div>
      <button type="button" className="rounded-ctl p-1 text-ink-3 hover:bg-surface hover:text-ink" aria-label="Close the notification" onClick={onClose}>
        <Icon name="x" size={15} />
      </button>
    </div>
  )
}

/** Notifications at the bottom right: one for each search that ends while the user is elsewhere. */
export default function Toasts({ toasts, onClose }) {
  if (!toasts.length) return null
  return (
    <div aria-live="polite" className="pointer-events-none fixed bottom-4 right-4 z-50 flex flex-col items-end gap-2">
      {toasts.map((t) => (
        <Toast key={t.id} toast={t} onClose={() => onClose(t.id)} />
      ))}
    </div>
  )
}
