import { useEffect, useRef, useState } from 'react'
import Icon from './Icon.jsx'
import { addAnalysisSources, createAnalysis } from '../api.js'

/**
 * Bar shown when single results of a search are selected: add them to an existing analysis
 * or to a new one. `records` is the list the API expects: [{ tool, group, label, value, url }].
 */
export default function AddToAnalysis({ scanId, records, analyses, onDone, onClear }) {
  const [open, setOpen] = useState(false)
  const [target, setTarget] = useState(analyses[0]?.id || 'new')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [done, setDone] = useState(null) // { id, name, n }
  const box = useRef(null)

  useEffect(() => {
    if (!open) return undefined
    const onDown = (e) => box.current && !box.current.contains(e.target) && setOpen(false)
    const onKey = (e) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', onDown)
    window.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      window.removeEventListener('keydown', onKey)
    }
  }, [open])

  const n = records.length
  const submit = async (e) => {
    e.preventDefault()
    if (busy || (target === 'new' && !name.trim())) return
    setBusy(true)
    setError(null)
    const sources = [{ scan_id: scanId, records }]
    try {
      const a = target === 'new' ? await createAnalysis(name.trim(), sources) : await addAnalysisSources(target, sources)
      setDone({ id: a.id, name: a.name, n })
      setOpen(false)
      setName('')
      onDone?.()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  if (n === 0 && done) {
    return (
      <div className="sticky bottom-0 z-20 mt-6 flex flex-wrap items-center gap-3 rounded-ctl border border-signal/50 bg-surface px-4 py-2.5 text-[14px] shadow-[0_-8px_24px_rgba(0,0,0,0.35)]">
        <Icon name="check" size={16} strokeWidth={2.6} className="text-signal" />
        <span className="flex-1">
          {done.n} {done.n === 1 ? 'result' : 'results'} added to “{done.name}”.
        </span>
        <a href={`#/analysis/${done.id}`} className="link-btn">
          Open analysis
        </a>
        <button type="button" className="rounded-ctl p-1 text-ink-3 hover:text-ink" aria-label="Close" onClick={() => setDone(null)}>
          <Icon name="x" size={15} />
        </button>
      </div>
    )
  }
  if (n === 0) return null

  return (
    <div ref={box} className="sticky bottom-0 z-20 mt-6">
      {open && (
        <form onSubmit={submit} className="absolute bottom-full right-0 mb-2 w-[min(92vw,380px)] animate-pop rounded-ctl border border-line-strong bg-surface p-4 shadow-[0_12px_32px_rgba(0,0,0,0.5)]">
          <p className="mb-2 text-[14px] font-medium">Add to</p>
          <div className="max-h-56 space-y-1 overflow-y-auto" role="radiogroup" aria-label="Analysis">
            {analyses.map((a) => (
              <label key={a.id} className="flex cursor-pointer items-center gap-2 rounded-ctl px-2 py-1.5 text-[14px] hover:bg-raised">
                <input type="radio" name="analysis" checked={target === a.id} onChange={() => setTarget(a.id)} className="accent-[var(--color-signal)]" />
                <Icon name="layers" size={14} className="shrink-0 text-ink-3" />
                <span className="min-w-0 flex-1 truncate">{a.name}</span>
              </label>
            ))}
            <label className="flex cursor-pointer items-center gap-2 rounded-ctl px-2 py-1.5 text-[14px] text-signal hover:bg-raised">
              <input type="radio" name="analysis" checked={target === 'new'} onChange={() => setTarget('new')} className="accent-[var(--color-signal)]" />
              <Icon name="plus" size={14} className="shrink-0" />
              New analysis
            </label>
          </div>
          {target === 'new' && (
            <div className="prompt mt-2 min-h-10">
              <input type="text" value={name} maxLength={80} autoFocus onChange={(e) => setName(e.target.value)} placeholder="Name of the new analysis" aria-label="Name of the new analysis" className="!text-[14px]" />
            </div>
          )}
          {error && <p className="mt-2 text-[13px] text-bad">{error}</p>}
          <button type="submit" className="btn btn-primary mt-3 w-full" disabled={busy || (target === 'new' && !name.trim())}>
            {busy ? 'Adding…' : `Add ${n} ${n === 1 ? 'result' : 'results'}`}
          </button>
        </form>
      )}
      <div className="flex flex-wrap items-center gap-3 rounded-ctl border border-signal/50 bg-surface px-4 py-2.5 text-[14px] shadow-[0_-8px_24px_rgba(0,0,0,0.35)]">
        <span className="font-mono text-signal">{n}</span>
        <span className="flex-1">{n === 1 ? 'result selected' : 'results selected'}</span>
        <button type="button" className="link-btn text-[13px]" onClick={onClear}>
          Clear
        </button>
        <button type="button" className="btn btn-primary" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          <Icon name="layers" size={15} />
          Add to analysis
        </button>
      </div>
    </div>
  )
}
