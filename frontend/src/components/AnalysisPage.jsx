import { useCallback, useEffect, useMemo, useState } from 'react'
import Icon from './Icon.jsx'
import ErrorState from './ErrorState.jsx'
import ScanPicker, { pickedToSources } from './ScanPicker.jsx'
import { addAnalysisSources, analysisReportUrl, deleteAnalysis, getAnalysis, removeAnalysisRecord, removeAnalysisSource, updateAnalysis } from '../api.js'
import { TYPE_ICON } from '../lib/types.js'
import { fmtDate, isWebUrl, shortUrl } from '../lib/format.js'

const ENTITY_ICON = { ...TYPE_ICON, name: 'idcard' }
const ENTITY_LABEL = { email: 'Email', phone: 'Phone', username: 'Username', name: 'Name', domain: 'Domain', ip: 'IP' }
const SEARCHABLE = new Set(['email', 'phone', 'username', 'domain', 'ip'])
const STRENGTH = {
  strong: { label: 'Strong', cls: 'text-signal border-signal/60' },
  medium: { label: 'Likely', cls: 'text-amber border-amber/60' },
  weak: { label: 'Possible', cls: 'text-ink-2 border-line-strong' },
}

function Stat({ label, value }) {
  return (
    <div className="rounded-ctl border border-line bg-surface px-4 py-3">
      <p className="font-mono text-[22px] font-medium tabular-nums">{value}</p>
      <p className="text-[13px] text-ink-3">{label}</p>
    </div>
  )
}

function SourceChip({ source }) {
  if (!source) return null
  return (
    <span className="inline-flex max-w-[260px] items-center gap-1.5 rounded-[2px] border border-line-strong bg-base px-1.5 py-0.5 font-mono text-[12px] text-ink-2" title={source.target}>
      <Icon name={TYPE_ICON[source.type] || 'search'} size={12} className="shrink-0" />
      <span className="truncate">{source.target}</span>
    </span>
  )
}

function PivotButton({ entity, targets, onPivot }) {
  if (!SEARCHABLE.has(entity.type) || targets.has(`${entity.type}:${entity.value}`)) return null
  return (
    <button type="button" className="btn shrink-0 px-2 py-1 text-[12.5px]" onClick={() => onPivot(entity.type, entity.display || entity.value)} title="Start a new search with this value">
      <Icon name="search" size={13} />
      Search
    </button>
  )
}

function Section({ title, count, children, aside }) {
  return (
    <section className="mt-9">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="flex items-baseline gap-2 text-[16px] font-semibold">
          {title}
          {count != null && <span className="font-mono text-[13px] font-normal text-ink-3">{count}</span>}
        </h3>
        {aside}
      </div>
      {children}
    </section>
  )
}

/** Page of one analysis: the links found between its sources, shared platforms, every entity, the sources and notes. */
export default function AnalysisPage({ id, scans, onChanged, onPivot }) {
  const [a, setA] = useState(null)
  const [error, setError] = useState(null)
  const [actionError, setActionError] = useState(null)
  const [renaming, setRenaming] = useState(null)
  const [adding, setAdding] = useState(false)
  const [picked, setPicked] = useState({})
  const [busy, setBusy] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [entityType, setEntityType] = useState('all')
  const [entityQuery, setEntityQuery] = useState('')
  const [openEntity, setOpenEntity] = useState(null)
  const [notes, setNotes] = useState('')
  const [openSource, setOpenSource] = useState(null)

  const load = useCallback(() => {
    setError(null)
    getAnalysis(id).then(
      (x) => {
        setA(x)
        setNotes(x.notes || '')
      },
      (e) => setError(e.message),
    )
  }, [id])
  useEffect(() => {
    setA(null)
    setAdding(false)
    setPicked({})
    load()
  }, [load])

  const apply = async (fn) => {
    setBusy(true)
    setActionError(null)
    try {
      const x = await fn()
      if (x) setA(x)
      onChanged?.()
      return true
    } catch (e) {
      setActionError(e.message)
      return false
    } finally {
      setBusy(false)
    }
  }

  const sourcesById = useMemo(() => Object.fromEntries((a?.sources || []).map((s) => [s.id, s])), [a])
  const targets = useMemo(() => new Set((a?.correlation.entities || []).filter((e) => e.targets.length).map((e) => `${e.type}:${e.value}`)), [a])

  if (error) {
    return (
      <div className="mx-auto w-full max-w-[760px] p-4 pt-[8vh] sm:p-6">
        <ErrorState title="Analysis not found" message={error} actionLabel="Back to the home page" onAction={() => (window.location.hash = '#/')} />
      </div>
    )
  }
  if (!a) return <p className="p-4 font-mono text-sm text-ink-3 sm:p-6">Loading analysis…</p>

  const c = a.correlation
  const shownEntities = c.entities.filter(
    (e) => (entityType === 'all' || e.type === entityType) && (!entityQuery.trim() || e.value.includes(entityQuery.trim().toLowerCase())),
  )
  const platformSources = a.sources.filter((s) => c.platforms.some((p) => p.hits.some((h) => h.source === s.id)))
  const platformsShown = c.platforms.filter((p) => p.hits.length >= 2).concat(c.platforms.filter((p) => p.hits.length < 2))
  const knownScan = new Set(scans.map((s) => s.id))
  const nPicked = Object.keys(picked).length

  const saveName = async (e) => {
    e.preventDefault()
    if (!renaming?.trim()) return setRenaming(null)
    if (await apply(() => updateAnalysis(a.id, { name: renaming }))) setRenaming(null)
  }

  return (
    <div className="mx-auto w-full max-w-[1100px] px-4 pb-20 pt-6 sm:px-6 sm:pt-8">
      {/* ---- header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-2 text-[13px] text-ink-2">
            <Icon name="layers" size={14} />
            Analysis
          </p>
          {renaming != null ? (
            <form onSubmit={saveName} className="mt-1 flex max-w-[560px] gap-2">
              <div className="prompt min-h-10 flex-1">
                <input type="text" value={renaming} maxLength={80} autoFocus onChange={(e) => setRenaming(e.target.value)} onKeyDown={(e) => e.key === 'Escape' && setRenaming(null)} aria-label="Analysis name" />
              </div>
              <button type="submit" className="btn btn-primary" disabled={busy}>
                Save
              </button>
              <button type="button" className="btn" onClick={() => setRenaming(null)}>
                Cancel
              </button>
            </form>
          ) : (
            <h2 className="mt-1 flex items-center gap-2 text-[26px] font-semibold leading-tight tracking-tight">
              <span className="min-w-0 break-words">{a.name}</span>
              <button type="button" className="rounded-ctl p-1.5 text-ink-3 hover:bg-raised hover:text-ink" aria-label="Rename the analysis" onClick={() => setRenaming(a.name)}>
                <Icon name="pencil" size={16} />
              </button>
            </h2>
          )}
          <p className="mt-1 text-[13px] text-ink-3">
            Created {fmtDate(a.created_at)}, updated {fmtDate(a.updated_at)}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn btn-primary" aria-expanded={adding} onClick={() => setAdding((v) => !v)}>
            <Icon name="plus" size={15} />
            Add results
          </button>
          <a href={analysisReportUrl(a.id)} download className="btn">
            <Icon name="download" size={15} />
            Report .txt
          </a>
          {confirmDelete ? (
            <button type="button" className="btn btn-danger border-bad" autoFocus onBlur={() => setConfirmDelete(false)} onClick={() => apply(() => deleteAnalysis(a.id)).then((ok) => ok && (window.location.hash = '#/'))}>
              Delete for good
            </button>
          ) : (
            <button type="button" className="btn btn-danger" onClick={() => setConfirmDelete(true)} aria-label="Delete the analysis">
              <Icon name="trash" size={15} />
            </button>
          )}
        </div>
      </div>

      {actionError && (
        <p role="alert" className="mt-3 flex items-start gap-2 text-[13.5px] text-bad">
          <Icon name="alert" size={15} className="mt-0.5 shrink-0" />
          {actionError}
        </p>
      )}

      {/* ---- add results */}
      {adding && (
        <div className="mt-5 animate-pop rounded-ctl border border-line-strong bg-surface p-4">
          <h3 className="mb-3 text-[15px] font-semibold">Add results from the history</h3>
          <ScanPicker scans={scans} value={picked} onChange={setPicked} added={a.sources.map((s) => s.id)} />
          <div className="mt-4 flex gap-2">
            <button
              type="button"
              className="btn btn-primary"
              disabled={!nPicked || busy}
              onClick={async () => {
                if (await apply(() => addAnalysisSources(a.id, pickedToSources(picked, scans)))) {
                  setPicked({})
                  setAdding(false)
                }
              }}
            >
              {busy ? 'Adding…' : nPicked ? `Add ${nPicked} ${nPicked === 1 ? 'search' : 'searches'}` : 'Choose searches'}
            </button>
            <button type="button" className="btn" onClick={() => setAdding(false)}>
              Close
            </button>
          </div>
        </div>
      )}

      {/* ---- numbers */}
      <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label={a.sources.length === 1 ? 'search' : 'searches'} value={a.sources.length} />
        <Stat label={c.stats.links === 1 ? 'link found' : 'links found'} value={c.stats.links} />
        <Stat label="entities" value={c.stats.entities} />
        <Stat label="platforms in common" value={c.stats.shared_platforms} />
      </div>

      {a.sources.length < 2 && (
        <p className="mt-4 flex items-start gap-2 rounded-ctl border border-line-strong bg-surface p-3 text-[14px] text-ink-2">
          <Icon name="link" size={16} className="mt-0.5 shrink-0 text-signal" />
          Links show up when the analysis holds at least two searches. Add the results of another search, for example the IP or the phone number found in these results.
        </p>
      )}

      {/* ---- links */}
      <Section title="Links found" count={c.links.length}>
        {c.links.length === 0 ? (
          <p className="text-[14px] text-ink-3">No links between the searches yet.</p>
        ) : (
          <ul className="grid gap-2">
            {c.links.map((l, i) => {
              const st = STRENGTH[l.strength]
              return (
                <li key={i} className="rounded-ctl border border-line bg-surface p-3.5">
                  <div className="flex flex-wrap items-start gap-3">
                    <span className={`mt-0.5 shrink-0 rounded-[2px] border px-1.5 font-mono text-[11.5px] uppercase leading-5 tracking-wide ${st.cls}`}>{st.label}</span>
                    <div className="min-w-0 flex-1">
                      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[15px]">
                        {l.entity ? (
                          <>
                            <Icon name={ENTITY_ICON[l.entity.type]} size={15} className="shrink-0 text-ink-2" />
                            <span className="break-all">{l.entity.display}</span>
                            {l.related && (
                              <>
                                <Icon name="link" size={13} className="text-ink-3" />
                                <Icon name={ENTITY_ICON[l.related.type]} size={15} className="shrink-0 text-ink-2" />
                                <span className="break-all">{l.related.display}</span>
                              </>
                            )}
                          </>
                        ) : (
                          <>
                            <Icon name="user" size={15} className="shrink-0 text-ink-2" />
                            Account on {l.platform_label}
                          </>
                        )}
                      </p>
                      <p className="mt-1 text-[13.5px] text-ink-2">{l.reason}</p>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {l.sources.map((sid) => (
                          <SourceChip key={sid} source={sourcesById[sid]} />
                        ))}
                      </div>
                    </div>
                    {l.entity && <PivotButton entity={l.entity} targets={targets} onPivot={onPivot} />}
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </Section>

      {/* ---- platforms */}
      {c.platforms.length > 0 && (
        <Section title="Platforms" count={c.platforms.length} aside={<p className="text-[13px] text-ink-3">Where an account was found, starting from each search</p>}>
          <div className="overflow-x-auto rounded-ctl border border-line">
            <table className="w-full min-w-[480px] border-collapse text-[13.5px]">
              <thead>
                <tr className="border-b border-line bg-surface text-left">
                  <th className="px-3 py-2 font-medium">Platform</th>
                  {platformSources.map((s) => (
                    <th key={s.id} className="px-3 py-2 font-normal">
                      <SourceChip source={s} />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {platformsShown.map((p) => (
                  <tr key={p.key} className={`border-b border-line last:border-0 ${p.hits.length >= 2 ? 'bg-raised/50' : ''}`}>
                    <td className="px-3 py-1.5">
                      {p.label}
                      {p.hits.length >= 2 && <span className="ml-2 text-[12px] text-amber">in common</span>}
                    </td>
                    {platformSources.map((s) => {
                      const h = p.hits.find((x) => x.source === s.id)
                      return (
                        <td key={s.id} className="px-3 py-1.5">
                          {h ? (
                            isWebUrl(h.url) ? (
                              <a href={h.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-signal hover:underline" title={`${h.tool_name}: ${shortUrl(h.url)}`}>
                                <Icon name="check" size={14} strokeWidth={2.6} />
                                <Icon name="external" size={12} />
                              </a>
                            ) : (
                              <Icon name="check" size={14} strokeWidth={2.6} className="text-signal" />
                            )
                          ) : (
                            <span className="text-ink-3">·</span>
                          )}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {/* ---- entities */}
      <Section title="Entities" count={c.entities.length} aside={<p className="text-[13px] text-ink-3">Everything recognised in the results</p>}>
        <div className="mb-3 flex flex-col gap-2 sm:flex-row">
          <label className="prompt min-h-10 flex-1">
            <span className="flex items-center pl-3 text-ink-3">
              <Icon name="search" size={15} />
            </span>
            <input type="text" value={entityQuery} onChange={(e) => setEntityQuery(e.target.value)} placeholder="Filter" aria-label="Filter the entities" className="!text-[14px]" />
          </label>
          <div role="radiogroup" aria-label="Entity type" className="flex flex-wrap gap-1.5">
            {['all', ...Object.keys(ENTITY_LABEL)].map((t) => {
              const n = t === 'all' ? c.entities.length : c.stats.by_type[t]
              if (t !== 'all' && !n) return null
              return (
                <button key={t} type="button" role="radio" aria-checked={entityType === t} className="chip" onClick={() => setEntityType(t)}>
                  {t !== 'all' && <Icon name={ENTITY_ICON[t]} size={14} />}
                  {t === 'all' ? 'All' : ENTITY_LABEL[t]}
                  <span className="count">{n}</span>
                </button>
              )
            })}
          </div>
        </div>
        {shownEntities.length === 0 ? (
          <p className="text-[14px] text-ink-3">{c.entities.length ? 'Nothing matches the filter.' : 'No entity recognised yet.'}</p>
        ) : (
          <ul className="divide-y divide-line rounded-ctl border border-line">
            {shownEntities.slice(0, 400).map((e) => {
              const key = `${e.type}:${e.value}`
              const isOpen = openEntity === key
              return (
                <li key={key} className={e.sources.length > 1 ? 'bg-raised/40' : undefined}>
                  <div className="flex items-center gap-3 px-3 py-2">
                    <button type="button" className="flex min-w-0 flex-1 items-center gap-3 text-left" aria-expanded={isOpen} onClick={() => setOpenEntity(isOpen ? null : key)}>
                      <Icon name={ENTITY_ICON[e.type]} size={15} className="shrink-0 text-ink-2" title={ENTITY_LABEL[e.type]} />
                      <span className="min-w-0 flex-1 truncate font-mono text-[13.5px]" title={e.display}>
                        {e.display}
                      </span>
                      {e.targets.length > 0 && <span className="shrink-0 text-[12px] text-signal">searched</span>}
                      <span className="hidden shrink-0 text-[12.5px] text-ink-3 sm:inline">
                        {e.sources.length} {e.sources.length === 1 ? 'search' : 'searches'}
                      </span>
                      <Icon name="chevron" size={14} className={`shrink-0 text-ink-3 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
                    </button>
                    <PivotButton entity={e} targets={targets} onPivot={onPivot} />
                  </div>
                  {isOpen && (
                    <div className="animate-pop px-3 pb-3 pl-10 text-[13px]">
                      <div className="mb-2 flex flex-wrap gap-1.5">
                        {e.sources.map((sid) => (
                          <SourceChip key={sid} source={sourcesById[sid]} />
                        ))}
                      </div>
                      <ul className="space-y-0.5 text-ink-2">
                        {e.targets.map((sid) => (
                          <li key={`t${sid}`}>Target of the search {sourcesById[sid]?.target}</li>
                        ))}
                        {e.seen.map((h, i) => (
                          <li key={i}>
                            {h.tool_name}
                            {h.group ? `, ${h.group}` : ''}
                            {h.label ? `: ${h.label}` : ''} <span className="text-ink-3">(in {sourcesById[h.source]?.target})</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
        {shownEntities.length > 400 && <p className="mt-2 text-[13px] text-ink-3">Showing 400 of {shownEntities.length}. Use the filter to narrow the list.</p>}
      </Section>

      {/* ---- sources */}
      <Section title="Searches in this analysis" count={a.sources.length}>
        {a.sources.length === 0 ? (
          <p className="text-[14px] text-ink-3">The analysis is empty. Use “Add results” to bring in searches from the history.</p>
        ) : (
          <ul className="divide-y divide-line rounded-ctl border border-line">
            {a.sources.map((s) => {
              const n = s.jobs.reduce((k, j) => k + j.findings.length, 0)
              const isOpen = openSource === s.id
              return (
                <li key={s.id}>
                <div className="flex items-center gap-3 px-3 py-2.5">
                  <Icon name={TYPE_ICON[s.type] || 'search'} size={16} className="shrink-0 text-ink-2" />
                  <button type="button" className="min-w-0 flex-1 text-left" aria-expanded={isOpen} onClick={() => setOpenSource(isOpen ? null : s.id)}>
                    <span className="flex items-center gap-2 font-mono text-[14px]">
                      <span className="truncate">{s.target}</span>
                      <Icon name="chevron" size={13} className={`shrink-0 text-ink-3 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
                    </span>
                    <span className="block text-[12.5px] text-ink-3">
                      {fmtDate(s.scan_created_at)}, {n} {n === 1 ? 'result' : 'results'} from {s.jobs.map((j) => j.tool_name).join(', ')}
                    </span>
                  </button>
                  {knownScan.has(s.scan_id) && (
                    <a href={`#/scan/${s.scan_id}`} className="link-btn shrink-0 text-[13px]">
                      Open search
                    </a>
                  )}
                  <button
                    type="button"
                    className="rounded-ctl p-2 text-ink-3 hover:bg-raised hover:text-bad"
                    aria-label={`Remove ${s.target} from the analysis`}
                    disabled={busy}
                    onClick={() => apply(() => removeAnalysisSource(a.id, s.id))}
                  >
                    <Icon name="x" size={15} />
                  </button>
                </div>
                {isOpen && (
                  <ul className="animate-pop border-t border-line/70 bg-base/40 py-1 pl-10 pr-3">
                    {s.jobs.flatMap((j) =>
                      j.findings.map((f, i) => (
                        <li key={`${j.tool}-${i}`} className="flex items-start gap-3 py-1 text-[13px]">
                          <span className="w-24 shrink-0 truncate text-ink-3" title={j.tool_name}>
                            {j.tool_name}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="text-ink-2">{f.label}</span>
                            {f.value && <span className="ml-2 break-words font-mono text-[12.5px]">{f.value.length > 160 ? `${f.value.slice(0, 160)}…` : f.value}</span>}
                            {isWebUrl(f.url) && (
                              <a href={f.url} target="_blank" rel="noopener noreferrer" className="ml-2 inline-flex text-link" title={f.url}>
                                <Icon name="external" size={12} />
                              </a>
                            )}
                          </span>
                          <button
                            type="button"
                            className="shrink-0 rounded-ctl p-1 text-ink-3 hover:bg-raised hover:text-bad"
                            aria-label={`Remove ${f.label} from the analysis`}
                            disabled={busy}
                            onClick={() => apply(() => removeAnalysisRecord(a.id, s.id, j.tool, { group: f.group ?? null, label: f.label, value: f.value ?? null, url: f.url ?? null }))}
                          >
                            <Icon name="x" size={13} />
                          </button>
                        </li>
                      )),
                    )}
                  </ul>
                )}
                </li>
              )
            })}
          </ul>
        )}
        <p className="mt-2 text-[12.5px] text-ink-3">Click a search to see its results one by one and remove the ones you do not need. The analysis keeps its own copy of these results: deleting a search from the history does not change it.</p>
      </Section>

      {/* ---- notes */}
      <Section title="Notes">
        <textarea
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          onBlur={() => notes !== (a.notes || '') && apply(() => updateAnalysis(a.id, { notes }))}
          rows={5}
          maxLength={20000}
          placeholder="Your observations. Saved when you click outside the box."
          aria-label="Notes"
          className="w-full rounded-ctl border border-line-strong bg-base p-3 text-[14px] focus:border-signal focus:outline-none"
        />
      </Section>
    </div>
  )
}
