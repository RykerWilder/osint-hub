import { useState } from 'react'
import Icon from './Icon.jsx'
import ScanPicker, { pickedToSources } from './ScanPicker.jsx'
import { createAnalysis } from '../api.js'
import { openAnalysis } from '../hooks.js'

/** New analysis: a name and the results to group. The links between them are found by the server. */
export default function AnalysisNew({ scans, onCreated }) {
  const [name, setName] = useState('')
  const [picked, setPicked] = useState({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const n = Object.keys(picked).length

  const submit = async (e) => {
    e.preventDefault()
    if (!name.trim() || busy) return
    setBusy(true)
    setError(null)
    try {
      const a = await createAnalysis(name.trim(), pickedToSources(picked, scans))
      onCreated?.()
      openAnalysis(a.id)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} noValidate className="mx-auto w-full max-w-[880px] px-4 pb-16 pt-[clamp(1.5rem,6vh,4rem)] sm:px-6">
      <div className="mb-6 flex items-start gap-4">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-ctl border border-line-strong bg-surface text-signal">
          <Icon name="layers" size={20} />
        </span>
        <div className="min-w-0">
          <h2 className="text-[26px] font-semibold leading-tight tracking-tight sm:text-[30px]">New analysis</h2>
          <p className="mt-1 max-w-[64ch] text-[15px] text-ink-2">
            Group the results of different searches in one place. The analysis finds by itself what they have in common: the same email, phone, username, domain or IP, and the platforms where accounts were found.
          </p>
        </div>
      </div>

      <label htmlFor="analysis-name" className="mb-1.5 block text-[14px] font-medium">
        Name
      </label>
      <div className="prompt min-h-12">
        <input id="analysis-name" type="text" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="e.g. Mario Rossi case" autoFocus autoComplete="off" />
      </div>

      <h3 className="mb-2 mt-7 flex items-baseline gap-2 text-[14px] font-medium">
        Results to include
        <span className="font-mono text-[12.5px] font-normal text-ink-3">{n} chosen</span>
      </h3>
      <p className="mb-3 text-[13px] text-ink-3">Here you take whole searches or single tools. To add only some results (for example two profiles out of twelve), open the search and tick them: “Add to analysis” appears at the bottom.</p>
      <ScanPicker scans={scans} value={picked} onChange={setPicked} />

      {error && (
        <p role="alert" className="mt-3 flex items-start gap-2 text-[13.5px] text-bad">
          <Icon name="alert" size={15} className="mt-0.5 shrink-0" />
          {error}
        </p>
      )}
      <div className="mt-6 flex flex-wrap items-center gap-3">
        <button type="submit" className="btn-run" disabled={!name.trim() || busy}>
          <Icon name="layers" size={17} />
          {busy ? 'Creating…' : n ? `Create analysis with ${n} ${n === 1 ? 'search' : 'searches'}` : 'Create empty analysis'}
        </button>
        <a href="#/" className="link-btn text-[14px]">
          Cancel
        </a>
      </div>
    </form>
  )
}
