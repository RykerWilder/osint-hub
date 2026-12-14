import { useMemo, useState } from 'react'
import Icon from './Icon.jsx'
import { CATEGORIES, TYPE_ICON } from '../lib/types.js'
import { fmtDate } from '../lib/format.js'

/**
 * Choose results from the history: tick a search to take all of its tools, or open it and keep
 * only some tools. `value` is { scanId: [toolIds] }; a search that is not in it is not chosen.
 * Running searches cannot be chosen yet. `added` lists searches already in the analysis.
 */
export default function ScanPicker({ scans, value, onChange, added = [] }) {
  const [query, setQuery] = useState('')
  const [type, setType] = useState('all')
  const [open, setOpen] = useState(null)

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase()
    return scans.filter((s) => (type === 'all' || s.type === type) && (!q || s.target.toLowerCase().includes(q)))
  }, [scans, query, type])
  const typesPresent = CATEGORIES.filter((c) => scans.some((s) => s.type === c.id))

  const usable = (s) => s.jobs.filter((j) => j.status !== 'queued' && j.status !== 'running')
  const toggleScan = (s) => {
    const next = { ...value }
    if (next[s.id]) delete next[s.id]
    else next[s.id] = usable(s).map((j) => j.tool)
    onChange(next)
  }
  const toggleTool = (s, tool) => {
    const cur = value[s.id] || []
    const tools = cur.includes(tool) ? cur.filter((t) => t !== tool) : [...cur, tool]
    const next = { ...value }
    if (tools.length) next[s.id] = tools
    else delete next[s.id]
    onChange(next)
  }

  if (scans.length === 0) {
    return <p className="rounded-ctl border border-dashed border-line-strong p-5 text-[14px] text-ink-2">There are no searches in the history yet. Run a search from a category, then come back here to add its results.</p>
  }

  return (
    <div>
      <div className="flex flex-col gap-2 sm:flex-row">
        <label className="prompt min-h-10 flex-1">
          <span className="flex items-center pl-3 text-ink-3">
            <Icon name="search" size={15} />
          </span>
          <input type="text" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Filter by value" aria-label="Filter the searches" className="!text-[14px]" />
        </label>
        <div role="radiogroup" aria-label="Category" className="flex flex-wrap gap-1.5">
          {[{ id: 'all', label: 'All' }, ...typesPresent].map((c) => (
            <button key={c.id} type="button" role="radio" aria-checked={type === c.id} className="chip" onClick={() => setType(c.id)}>
              {c.id !== 'all' && <Icon name={TYPE_ICON[c.id]} size={14} />}
              {c.label}
            </button>
          ))}
        </div>
      </div>

      <ul className="mt-3 divide-y divide-line rounded-ctl border border-line-strong">
        {shown.length === 0 && <li className="p-4 text-[14px] text-ink-3">No search matches the filter.</li>}
        {shown.map((s) => {
          const running = s.status === 'running'
          const picked = value[s.id]
          const tools = usable(s)
          const isAdded = added.includes(s.id)
          return (
            <li key={s.id} className={picked ? 'bg-raised/60' : undefined}>
              <div className="flex items-center gap-3 px-3 py-2.5">
                <button
                  type="button"
                  role="checkbox"
                  aria-checked={picked ? (picked.length === tools.length ? 'true' : 'mixed') : 'false'}
                  disabled={running || tools.length === 0}
                  onClick={() => toggleScan(s)}
                  className="flex min-w-0 flex-1 items-center gap-3 text-left disabled:opacity-50"
                >
                  <span className={`flex size-4 shrink-0 items-center justify-center rounded-[2px] border ${picked ? 'border-signal bg-signal text-[#04140c]' : 'border-ink-3'}`}>
                    {picked && <Icon name={picked.length === tools.length ? 'check' : 'minus'} size={11} strokeWidth={3.4} />}
                  </span>
                  <Icon name={TYPE_ICON[s.type] || 'search'} size={16} className="shrink-0 text-ink-2" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-mono text-[14px]">{s.target}</span>
                    <span className="block text-[12.5px] text-ink-3">
                      {fmtDate(s.created_at)}, {running ? 'still running' : `${s.findings_count} ${s.findings_count === 1 ? 'result' : 'results'}`}
                      {isAdded && ' · already in this analysis (adding it again adds what is missing)'}
                    </span>
                  </span>
                </button>
                {tools.length > 1 && !running && (
                  <button type="button" className="link-btn shrink-0 text-[13px]" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? null : s.id)}>
                    {picked && picked.length < tools.length ? `${picked.length} of ${tools.length} tools` : 'Choose tools'}
                  </button>
                )}
              </div>
              {open === s.id && (
                <div className="flex animate-pop flex-wrap gap-2 px-3 pb-3 pl-10">
                  {tools.map((j) => (
                    <button key={j.tool} type="button" role="switch" aria-checked={!!picked?.includes(j.tool)} className="chip" onClick={() => toggleTool(s, j.tool)}>
                      <span className="chip-box" aria-hidden="true">
                        <Icon name="check" size={11} strokeWidth={3.4} />
                      </span>
                      {j.tool_name}
                      <span className="count">{j.findings_count}</span>
                    </button>
                  ))}
                </div>
              )}
            </li>
          )
        })}
      </ul>
    </div>
  )
}

/** { scanId: [tools] } -> the list the API expects. A search taken whole sends no tool list. */
export function pickedToSources(value, scans) {
  return Object.entries(value).map(([scanId, tools]) => {
    const s = scans.find((x) => x.id === scanId)
    const all = s ? s.jobs.filter((j) => j.status !== 'queued' && j.status !== 'running').length : -1
    return tools.length === all ? { scan_id: scanId } : { scan_id: scanId, tools }
  })
}
