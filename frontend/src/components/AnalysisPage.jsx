import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Icon from './Icon.jsx'
import ErrorState from './ErrorState.jsx'
import EntityGraph from './EntityGraph.jsx'
import ScanPicker, { pickedToSources } from './ScanPicker.jsx'
import { addAnalysisSources, analysisExportUrl, deleteAnalysis, getAnalysis, removeAnalysisRecord, removeAnalysisSource, updateAnalysis } from '../api.js'
import { TYPE_ICON } from '../lib/types.js'
import { CONFIDENCE, ENTITY_COLOR, ENTITY_ICON, ENTITY_LABEL, ENTITY_TYPES, SEARCHABLE, STRENGTH } from '../lib/entities.js'
import { fmtDate, isWebUrl, shortUrl } from '../lib/format.js'

const EXPORTS = [
  {
    group: 'Reports',
    items: [
      { fmt: 'pdf', label: 'PDF', hint: 'Report with summary, graph and tables, ready to share' },
      { fmt: 'html', label: 'HTML', hint: 'The same report as a single web page, prints well' },
      { fmt: 'md', label: 'Markdown', hint: 'For wikis, notes and tickets' },
      { fmt: 'txt', label: 'Text', hint: 'The plain .txt report' },
    ],
  },
  {
    group: 'Data',
    items: [
      { fmt: 'xlsx', label: 'Excel', hint: 'One sheet per table: entities, links, accounts, results' },
      { fmt: 'csv', label: 'CSV', hint: 'A .zip with one CSV per table, nodes and edges for Gephi' },
      { fmt: 'json', label: 'JSON', hint: 'Everything, including the copies of the results' },
    ],
  },
  {
    group: 'Graph and intelligence',
    items: [
      { fmt: 'graphml', label: 'GraphML', hint: 'The entity graph for Gephi, yEd, Cytoscape, Maltego' },
      { fmt: 'stix', label: 'STIX 2.1', hint: 'Observables and relationships for OpenCTI, MISP and similar platforms' },
    ],
  },
]

const TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'graph', label: 'Graph' },
  { id: 'entities', label: 'Entities' },
  { id: 'accounts', label: 'Accounts' },
  { id: 'links', label: 'Links' },
  { id: 'sources', label: 'Searches' },
  { id: 'notes', label: 'Notes' },
]

const nodeId = (e) => `${e.type}:${e.value}`

function SourceChip({ source }) {
  if (!source) return null
  return (
    <span className="inline-flex max-w-[260px] items-center gap-1.5 rounded-[2px] border border-line-strong bg-base px-1.5 py-0.5 font-mono text-[12px] text-ink-2" title={source.target}>
      <Icon name={TYPE_ICON[source.type] || 'search'} size={12} className="shrink-0" />
      <span className="truncate">{source.target}</span>
    </span>
  )
}

function StrengthTag({ strength }) {
  const st = STRENGTH[strength]
  return <span className={`inline-block w-[72px] shrink-0 rounded-[2px] border px-1.5 text-center font-mono text-[11px] uppercase leading-5 tracking-wide ${st.cls}`}>{st.label}</span>
}

function ScoreBar({ score }) {
  return (
    <span className="inline-flex items-center gap-2" title={`Score ${score} of 100`}>
      <span className="h-1.5 w-14 overflow-hidden rounded-full bg-raised">
        <span className="block h-full rounded-full bg-ink-2" style={{ width: `${score}%` }} />
      </span>
      <span className="w-6 text-right font-mono text-[12.5px] tabular-nums">{score}</span>
    </span>
  )
}

function TypeDot({ type }) {
  return <span className="inline-block h-2 w-2 shrink-0 rounded-full" style={{ background: ENTITY_COLOR[type] || ENTITY_COLOR.platform }} aria-hidden="true" />
}

function PivotButton({ entity, onPivot }) {
  if (!SEARCHABLE.has(entity.type) || entity.targets?.length) return null
  return (
    <button type="button" className="btn shrink-0 px-1.5 py-0.5 text-[12px]" onClick={() => onPivot(entity.type, entity.display || entity.value)} title="Start a new search with this value">
      <Icon name="search" size={13} />
      Search
    </button>
  )
}

function GraphButton({ onClick }) {
  return (
    <button type="button" className="shrink-0 rounded-ctl p-1.5 text-ink-3 hover:bg-raised hover:text-ink" onClick={onClick} title="Show in the graph" aria-label="Show in the graph">
      <Icon name="network" size={14} />
    </button>
  )
}

function Panel({ title, count, aside, children }) {
  return (
    <section className="min-w-0 rounded-ctl border border-line bg-surface">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line px-3.5 py-2.5">
        <h3 className="flex items-baseline gap-2 text-[14.5px] font-semibold">
          {title}
          {count != null && <span className="font-mono text-[12.5px] font-normal text-ink-3">{count}</span>}
        </h3>
        {aside}
      </div>
      {children}
    </section>
  )
}

/** Download menu with every export format, grouped by use. */
function ExportMenu({ id }) {
  const [open, setOpen] = useState(false)
  const ref = useRef(null)
  useEffect(() => {
    if (!open) return
    const close = (e) => {
      if (e.type === 'keydown' ? e.key === 'Escape' : !ref.current?.contains(e.target)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', close)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', close)
    }
  }, [open])
  return (
    <div ref={ref} className="relative">
      <button type="button" className="btn" aria-expanded={open} aria-haspopup="menu" onClick={() => setOpen((v) => !v)}>
        <Icon name="download" size={15} />
        Export
        <Icon name="chevron" size={13} className={`transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-30 mt-1.5 w-[340px] animate-pop rounded-ctl border border-line-strong bg-base p-1.5 shadow-2xl">
          {EXPORTS.map((g) => (
            <div key={g.group} className="mb-1 last:mb-0">
              <p className="px-2 pb-1 pt-1.5 font-mono text-[11px] uppercase tracking-wider text-ink-3">{g.group}</p>
              {g.items.map((it) => (
                <a key={it.fmt} role="menuitem" href={analysisExportUrl(id, it.fmt)} download onClick={() => setOpen(false)} className="flex items-start gap-2.5 rounded-ctl px-2 py-1.5 hover:bg-raised">
                  <span className="mt-px w-[68px] shrink-0 text-[13.5px] font-medium">{it.label}</span>
                  <span className="text-[12.5px] leading-snug text-ink-3">{it.hint}</span>
                </a>
              ))}
            </div>
          ))}
          <div className="mt-1 border-t border-line pt-1.5">
            <a role="menuitem" href={analysisExportUrl(id, 'html', { inline: true })} target="_blank" rel="noopener noreferrer" onClick={() => setOpen(false)} className="flex items-center gap-2 rounded-ctl px-2 py-1.5 text-[13px] text-link hover:bg-raised">
              <Icon name="external" size={13} />
              Open the printable report in a new tab
            </a>
            <p className="px-2 pb-1 text-[12px] text-ink-3">The picture of the graph (PNG, SVG) is in the Graph tab.</p>
          </div>
        </div>
      )}
    </div>
  )
}

/** Page of one analysis: overview with the key findings, entity graph, tables, searches, notes and exports. */
export default function AnalysisPage({ id, scans, onChanged, onPivot }) {
  const [a, setA] = useState(null)
  const [error, setError] = useState(null)
  const [actionError, setActionError] = useState(null)
  const [renaming, setRenaming] = useState(null)
  const [adding, setAdding] = useState(false)
  const [picked, setPicked] = useState({})
  const [busy, setBusy] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [tab, setTab] = useState('overview')
  const [focusRequest, setFocusRequest] = useState(null)
  const [notes, setNotes] = useState('')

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
    setTab('overview')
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
  const showInGraph = (nid) => {
    setFocusRequest({ id: nid, at: Date.now() })
    setTab('graph')
  }

  if (error) {
    return (
      <div className="mx-auto w-full max-w-[760px] p-4 pt-[8vh] sm:p-6">
        <ErrorState title="Analysis not found" message={error} actionLabel="Back to the home page" onAction={() => (window.location.hash = '#/')} />
      </div>
    )
  }
  if (!a) return <p className="p-4 font-mono text-sm text-ink-3 sm:p-6">Loading analysis…</p>

  const c = a.correlation
  const nPicked = Object.keys(picked).length
  const empty = a.sources.length === 0
  const counts = { entities: c.entities.length, accounts: c.platforms.length, links: c.links.length, sources: a.sources.length }

  const saveName = async (e) => {
    e.preventDefault()
    if (!renaming?.trim()) return setRenaming(null)
    if (await apply(() => updateAnalysis(a.id, { name: renaming }))) setRenaming(null)
  }

  return (
    <div className="mx-auto w-full max-w-[1280px] px-4 pb-20 pt-6 sm:px-6 sm:pt-8">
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
            {a.sources.length} {a.sources.length === 1 ? 'search' : 'searches'} · {c.stats.findings} {c.stats.findings === 1 ? 'result' : 'results'} · created {fmtDate(a.created_at)} · updated {fmtDate(a.updated_at)}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn btn-primary" aria-expanded={adding} onClick={() => setAdding((v) => !v)}>
            <Icon name="plus" size={15} />
            Add results
          </button>
          {!empty && <ExportMenu id={a.id} />}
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

      {empty && !adding && (
        <div className="mt-8 rounded-ctl border border-dashed border-line-strong p-8 text-center">
          <p className="text-[15px]">This analysis is empty.</p>
          <p className="mt-1 text-[13.5px] text-ink-3">Add one or more searches from the history: the findings, the graph and the exports appear here.</p>
          <button type="button" className="btn btn-primary mt-4" onClick={() => setAdding(true)}>
            <Icon name="plus" size={15} />
            Add results
          </button>
        </div>
      )}

      {!empty && (
        <>
          {/* ---- tabs */}
          <div role="tablist" aria-label="Sections of the analysis" className="sticky top-0 z-20 -mx-4 mt-6 flex gap-1 overflow-x-auto border-b border-line bg-base/95 px-4 backdrop-blur sm:-mx-6 sm:px-6">
            {TABS.map((t) => {
              const n = counts[t.id]
              const on = tab === t.id
              return (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={on}
                  onClick={() => setTab(t.id)}
                  className={`-mb-px flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2.5 text-[14px] ${on ? 'border-signal text-ink' : 'border-transparent text-ink-2 hover:text-ink'}`}
                >
                  {t.label}
                  {n != null && <span className="font-mono text-[12px] text-ink-3">{n}</span>}
                  {t.id === 'notes' && a.notes && <span className="h-1.5 w-1.5 rounded-full bg-ink-2" title="This analysis has notes" />}
                </button>
              )
            })}
          </div>

          <div className="mt-6" role="tabpanel">
            {tab === 'overview' && <Overview a={a} onPivot={onPivot} showInGraph={showInGraph} goTo={setTab} />}
            {tab === 'graph' && <EntityGraph graph={c.graph} analysisName={a.name} onPivot={onPivot} focusRequest={focusRequest} />}
            {tab === 'entities' && <EntitiesTable c={c} sourcesById={sourcesById} onPivot={onPivot} showInGraph={showInGraph} />}
            {tab === 'accounts' && <AccountsMatrix a={a} showInGraph={showInGraph} />}
            {tab === 'links' && <LinksList c={c} sourcesById={sourcesById} onPivot={onPivot} showInGraph={showInGraph} />}
            {tab === 'sources' && <SourcesList a={a} scans={scans} busy={busy} apply={apply} />}
            {tab === 'notes' && (
              <div>
                <textarea
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  onBlur={() => notes !== (a.notes || '') && apply(() => updateAnalysis(a.id, { notes }))}
                  rows={14}
                  maxLength={20000}
                  placeholder="Your observations, hypotheses and next steps. Saved when you click outside the box, and included in every report."
                  aria-label="Notes"
                  className="w-full rounded-ctl border border-line-strong bg-base p-3 text-[14px] leading-relaxed focus:border-signal focus:outline-none"
                />
                <p className="mt-1 text-right font-mono text-[12px] text-ink-3">{notes.length} / 20000</p>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ overview */
function Overview({ a, onPivot, showInGraph, goTo }) {
  const c = a.correlation
  const st = c.stats
  const kpis = [
    { label: 'Searches', value: a.sources.length, tab: 'sources' },
    { label: 'Results', value: st.findings, tab: 'sources' },
    { label: 'Accounts', value: c.platforms.length, tab: 'accounts' },
    { label: 'Entities', value: st.entities, tab: 'entities' },
    { label: 'Strong links', value: st.by_strength.strong, tone: st.by_strength.strong ? 'text-signal' : '', tab: 'links' },
    { label: 'Likely links', value: st.by_strength.medium, tone: st.by_strength.medium ? 'text-amber' : '', tab: 'links' },
    { label: 'Possible links', value: st.by_strength.weak, tab: 'links' },
    { label: 'In common', value: st.shared_entities + st.shared_platforms, hint: 'Entities and accounts found from more than one search' },
  ]
  const findings = c.links.filter((l) => l.strength !== 'weak').slice(0, 8)
  const mix = [...ENTITY_TYPES.map((t) => [t, st.by_type[t] || 0]), ['platform', c.platforms.length]].filter(([, n]) => n > 0)
  const maxType = Math.max(1, ...mix.map(([, n]) => n))

  return (
    <div className="grid gap-5">
      <div className="grid grid-cols-2 gap-px overflow-hidden rounded-ctl border border-line bg-line sm:grid-cols-4 xl:grid-cols-8">
        {kpis.map((k) => {
          const body = (
            <>
              <p className={`font-mono text-[24px] leading-none tabular-nums ${k.tone || 'text-ink'}`}>{k.value}</p>
              <p className="mt-1.5 text-[12.5px] text-ink-3">{k.label}</p>
            </>
          )
          return k.tab ? (
            <button key={k.label} type="button" onClick={() => goTo(k.tab)} className="bg-surface p-3.5 text-left hover:bg-raised">
              {body}
            </button>
          ) : (
            <div key={k.label} className="bg-surface p-3.5" title={k.hint}>
              {body}
            </div>
          )
        })}
      </div>

      <section className="rounded-ctl border border-line bg-surface px-4 py-3.5">
        <h3 className="mb-1 font-mono text-[11.5px] uppercase tracking-wider text-ink-3">Summary</h3>
        <p className="max-w-[95ch] text-[14.5px] leading-relaxed">{c.summary}</p>
      </section>

      <div className="grid gap-5 lg:grid-cols-[1.35fr_1fr]">
        <Panel
          title="Key findings"
          count={findings.length}
          aside={
            c.links.length > findings.length && (
              <button type="button" className="link-btn text-[12.5px]" onClick={() => goTo('links')}>
                All {c.links.length} links
              </button>
            )
          }
        >
          {findings.length === 0 ? (
            <p className="px-3.5 py-4 text-[13.5px] text-ink-3">{a.sources.length > 1 ? 'No strong or likely link between the searches yet. Add more searches or follow the leads.' : 'Add at least one more search: links appear when two searches share something.'}</p>
          ) : (
            <ul className="divide-y divide-line">
              {findings.map((l, i) => (
                <li key={i} className="flex items-start gap-3 px-3.5 py-2.5">
                  <StrengthTag strength={l.strength} />
                  <span className="min-w-0 flex-1 text-[13.5px] leading-snug">{l.reason}</span>
                  {l.entity && <GraphButton onClick={() => showInGraph(nodeId(l.entity))} />}
                  {l.platform && <GraphButton onClick={() => showInGraph(`platform:${l.platform}`)} />}
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel title="Leads to follow" count={c.pivots.length} aside={<span className="text-[12px] text-ink-3">Not searched yet, by score</span>}>
          {c.pivots.length === 0 ? (
            <p className="px-3.5 py-4 text-[13.5px] text-ink-3">Nothing new to search: every email, phone number, username and domain found has already been searched.</p>
          ) : (
            <ul className="divide-y divide-line">
              {c.pivots.slice(0, 8).map((p) => (
                <li key={nodeId(p)} className="flex items-center gap-2.5 px-3.5 py-2">
                  <TypeDot type={p.type} />
                  <Icon name={ENTITY_ICON[p.type]} size={14} className="shrink-0 text-ink-3" />
                  <span className="min-w-0 flex-1 truncate font-mono text-[13px]" title={`${ENTITY_LABEL[p.type]}: ${p.display}`}>
                    {p.display}
                  </span>
                  <ScoreBar score={p.score} />
                  <GraphButton onClick={() => showInGraph(nodeId(p))} />
                  <PivotButton entity={p} onPivot={onPivot} />
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <div className="grid gap-5 lg:grid-cols-[1fr_1.35fr]">
        <Panel title="What was found" aside={<span className="text-[12px] text-ink-3">Distinct values by type</span>}>
          <ul className="space-y-2.5 px-3.5 py-3.5">
            {mix.map(([t, n]) => (
              <li key={t} className="grid grid-cols-[110px_1fr_36px] items-center gap-3 text-[13px]">
                <span className="flex items-center gap-2 text-ink-2">
                  <Icon name={ENTITY_ICON[t]} size={13} />
                  {t === 'platform' ? 'Accounts' : ENTITY_LABEL[t]}
                </span>
                <span className="h-2.5 overflow-hidden rounded-[2px] bg-raised">
                  <span className="block h-full rounded-r-[4px]" style={{ width: `${(n / maxType) * 100}%`, background: ENTITY_COLOR[t] }} />
                </span>
                <span className="text-right font-mono tabular-nums">{n}</span>
              </li>
            ))}
            {mix.length === 0 && <li className="text-[13.5px] text-ink-3">No entity recognised yet.</li>}
          </ul>
        </Panel>

        <Panel
          title="Accounts by searched value"
          count={c.platforms.length}
          aside={
            <button type="button" className="link-btn text-[12.5px]" onClick={() => goTo('accounts')}>
              Matrix
            </button>
          }
        >
          <ul className="divide-y divide-line">
            {a.sources.map((s) => {
              const own = c.platforms.filter((p) => p.hits.some((h) => h.source === s.id))
              return (
                <li key={s.id} className="px-3.5 py-2.5">
                  <p className="mb-1.5 flex flex-wrap items-center gap-2">
                    <Icon name={TYPE_ICON[s.type] || 'search'} size={14} className="text-ink-2" />
                    <span className="break-all font-mono text-[13.5px]">{s.target}</span>
                    <span className="text-[12.5px] text-ink-3">{own.length ? `${own.length} ${own.length === 1 ? 'account' : 'accounts'}` : 'no account found'}</span>
                  </p>
                  {own.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {own.map((p) => {
                        const h = p.hits.find((x) => x.source === s.id)
                        const common = p.hits.length > 1
                        const cls = `inline-flex items-center gap-1.5 rounded-[2px] border px-1.5 py-0.5 text-[12.5px] ${common ? 'border-amber/60 text-amber' : 'border-line-strong text-ink'}`
                        const title = `${h.tool_name}${common ? ', also found from other searches' : ''}`
                        return isWebUrl(h.url) ? (
                          <a key={p.key} href={h.url} target="_blank" rel="noopener noreferrer" className={`${cls} hover:border-signal hover:text-signal`} title={`${title}: ${shortUrl(h.url)}`}>
                            {p.label}
                            <Icon name="external" size={11} className="opacity-60" />
                          </a>
                        ) : (
                          <span key={p.key} className={cls} title={title}>
                            {p.label}
                          </span>
                        )
                      })}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
          {st.shared_platforms > 0 && (
            <p className="border-t border-line px-3.5 py-2 text-[12.5px] text-ink-3">
              <span className="text-amber">Amber</span>: the same platform was found from more than one search, it may be the same account.
            </p>
          )}
        </Panel>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ entities */
const SORTS = {
  score: (a, b) => b.score - a.score || a.value.localeCompare(b.value),
  value: (a, b) => a.value.localeCompare(b.value),
  type: (a, b) => ENTITY_TYPES.indexOf(a.type) - ENTITY_TYPES.indexOf(b.type) || b.score - a.score,
  sources: (a, b) => b.sources.length - a.sources.length || b.score - a.score,
  mentions: (a, b) => b.mentions - a.mentions || b.score - a.score,
}

function SortHeader({ id, sort, setSort, children, className = '' }) {
  return (
    <th className={`px-3 py-2 font-medium ${className}`} aria-sort={sort === id ? (id === 'value' || id === 'type' ? 'ascending' : 'descending') : undefined}>
      <button type="button" className={`inline-flex items-center gap-1 hover:text-ink ${sort === id ? 'text-ink' : ''}`} onClick={() => setSort(id)}>
        {children}
        {sort === id && <Icon name="chevron" size={12} />}
      </button>
    </th>
  )
}

function EntitiesTable({ c, sourcesById, onPivot, showInGraph }) {
  const [type, setType] = useState('all')
  const [query, setQuery] = useState('')
  const [conf, setConf] = useState('all')
  const [onlyShared, setOnlyShared] = useState(false)
  const [sort, setSort] = useState('score')
  const [open, setOpen] = useState(null)
  const q = query.trim().toLowerCase()
  const rows = c.entities
    .filter((e) => (type === 'all' || e.type === type) && (conf === 'all' || e.confidence === conf) && (!onlyShared || e.sources.length > 1) && (!q || e.value.includes(q) || e.display.toLowerCase().includes(q)))
    .sort(SORTS[sort])
  const sh = { sort, setSort }

  return (
    <div>
      <div className="mb-3 flex flex-col gap-2 lg:flex-row lg:items-center">
        <label className="prompt min-h-10 lg:w-[260px]">
          <span className="flex items-center pl-3 text-ink-3">
            <Icon name="search" size={15} />
          </span>
          <input type="text" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Filter" aria-label="Filter the entities" className="!text-[14px]" />
        </label>
        <div role="radiogroup" aria-label="Entity type" className="flex flex-wrap gap-1.5">
          {['all', ...ENTITY_TYPES].map((t) => {
            const n = t === 'all' ? c.entities.length : c.stats.by_type[t]
            if (t !== 'all' && !n) return null
            return (
              <button key={t} type="button" role="radio" aria-checked={type === t} className="chip" onClick={() => setType(t)}>
                {t !== 'all' && <Icon name={ENTITY_ICON[t]} size={14} />}
                {t === 'all' ? 'All' : ENTITY_LABEL[t]}
                <span className="count">{n}</span>
              </button>
            )
          })}
        </div>
        <div className="flex items-center gap-3 lg:ml-auto">
          <select value={conf} onChange={(e) => setConf(e.target.value)} aria-label="Confidence" className="rounded-ctl border border-line-strong bg-base px-2 py-1.5 text-[13px]">
            <option value="all">Any confidence</option>
            <option value="high">High confidence</option>
            <option value="medium">Medium confidence</option>
            <option value="low">Low confidence</option>
          </select>
          <label className="flex cursor-pointer items-center gap-1.5 whitespace-nowrap text-[13px] text-ink-2">
            <input type="checkbox" checked={onlyShared} onChange={(e) => setOnlyShared(e.target.checked)} className="accent-[#4ee6a1]" />
            In common
          </label>
        </div>
      </div>
      {rows.length === 0 ? (
        <p className="text-[14px] text-ink-3">{c.entities.length ? 'Nothing matches the filters.' : 'No entity recognised yet.'}</p>
      ) : (
        <div className="overflow-x-auto rounded-ctl border border-line">
          <table className="w-full min-w-[780px] text-left text-[13px]">
            <thead className="bg-surface text-[12.5px] text-ink-2">
              <tr className="border-b border-line">
                <SortHeader id="type" {...sh} className="w-[120px]">
                  Type
                </SortHeader>
                <SortHeader id="value" {...sh}>
                  Value
                </SortHeader>
                <SortHeader id="score" {...sh} className="w-[115px]">
                  Score
                </SortHeader>
                <th className="w-[100px] px-3 py-2 font-medium">Confidence</th>
                <SortHeader id="sources" {...sh} className="w-[100px]">
                  Searches
                </SortHeader>
                <SortHeader id="mentions" {...sh} className="w-[100px]">
                  Mentions
                </SortHeader>
                <th className="w-[120px] px-3 py-2">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {rows.slice(0, 500).map((e) => {
                const key = nodeId(e)
                const isOpen = open === key
                return [
                  <tr key={key} className={`${e.sources.length > 1 ? 'bg-raised/30' : ''} hover:bg-raised/50`}>
                    <td className="px-3 py-1.5">
                      <span className="inline-flex items-center gap-2 text-ink-2">
                        <TypeDot type={e.type} />
                        {ENTITY_LABEL[e.type]}
                      </span>
                    </td>
                    <td className="max-w-0 px-3 py-1.5">
                      <button type="button" className="flex w-full min-w-0 items-center gap-2 text-left" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : key)}>
                        <span className="truncate font-mono" title={e.display}>
                          {e.display}
                        </span>
                        {e.targets.length > 0 && <span className="shrink-0 text-[11.5px] text-signal">searched</span>}
                        <Icon name="chevron" size={13} className={`shrink-0 text-ink-3 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
                      </button>
                    </td>
                    <td className="px-3 py-1.5">
                      <ScoreBar score={e.score} />
                    </td>
                    <td className={`px-3 py-1.5 ${CONFIDENCE[e.confidence].cls}`}>{CONFIDENCE[e.confidence].label}</td>
                    <td className="px-3 py-1.5 font-mono tabular-nums">{e.sources.length}</td>
                    <td className="px-3 py-1.5 font-mono tabular-nums">{e.mentions}</td>
                    <td className="px-3 py-1.5">
                      <span className="flex items-center justify-end gap-1">
                        <GraphButton onClick={() => showInGraph(key)} />
                        <PivotButton entity={e} onPivot={onPivot} />
                      </span>
                    </td>
                  </tr>,
                  isOpen && (
                    <tr key={`${key}-d`} className="bg-base/40">
                      <td />
                      <td colSpan={6} className="px-3 pb-3 pt-1 text-[12.5px]">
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
                      </td>
                    </tr>
                  ),
                ]
              })}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > 500 && <p className="mt-2 text-[13px] text-ink-3">Showing 500 of {rows.length}. Narrow the list with the filters, or export the analysis for the full table.</p>}
    </div>
  )
}

/* ------------------------------------------------------------------ accounts */
function AccountsMatrix({ a, showInGraph }) {
  const c = a.correlation
  const [onlyShared, setOnlyShared] = useState(false)
  const rows = c.platforms.filter((p) => !onlyShared || p.hits.length > 1)
  if (!c.platforms.length) return <p className="text-[14px] text-ink-3">No account found in the searches of this analysis.</p>
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-[13px] text-ink-3">Where each searched value has an account. A row with more than one mark may be the same account reached from different data.</p>
        <label className="flex cursor-pointer items-center gap-1.5 text-[13px] text-ink-2">
          <input type="checkbox" checked={onlyShared} onChange={(e) => setOnlyShared(e.target.checked)} className="accent-[#4ee6a1]" />
          Only found from more than one search
        </label>
      </div>
      <div className="overflow-x-auto rounded-ctl border border-line">
        <table className="w-full text-[13px]">
          <thead className="bg-surface text-[12.5px] text-ink-2">
            <tr className="border-b border-line">
              <th className="sticky left-0 bg-surface px-3 py-2 text-left font-medium">Platform</th>
              {a.sources.map((s) => (
                <th key={s.id} className="px-3 py-2 text-center font-medium" title={s.target}>
                  <span className="inline-flex max-w-[160px] items-center gap-1.5">
                    <Icon name={TYPE_ICON[s.type] || 'search'} size={12} className="shrink-0" />
                    <span className="truncate font-mono text-[12px]">{s.target}</span>
                  </span>
                </th>
              ))}
              <th className="px-3 py-2 text-right font-medium">Score</th>
              <th className="w-10">
                <span className="sr-only">Graph</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((p) => (
              <tr key={p.key} className="hover:bg-raised/40">
                <td className={`sticky left-0 bg-base px-3 py-1.5 ${p.hits.length > 1 ? 'text-amber' : ''}`}>{p.label}</td>
                {a.sources.map((s) => {
                  const h = p.hits.find((x) => x.source === s.id)
                  if (!h) {
                    return (
                      <td key={s.id} className="px-3 py-1.5 text-center text-line-strong">
                        ·
                      </td>
                    )
                  }
                  return (
                    <td key={s.id} className="px-3 py-1.5 text-center">
                      {isWebUrl(h.url) ? (
                        <a href={h.url} target="_blank" rel="noopener noreferrer" className="inline-flex text-signal hover:opacity-80" title={`${h.tool_name}: ${shortUrl(h.url)}`} aria-label={`Open the ${p.label} account found from ${s.target}`}>
                          <Icon name="check" size={15} />
                        </a>
                      ) : (
                        <span className="inline-flex text-signal" title={h.tool_name}>
                          <Icon name="check" size={15} />
                        </span>
                      )}
                    </td>
                  )
                })}
                <td className="px-3 py-1.5 text-right">
                  <ScoreBar score={p.score} />
                </td>
                <td className="px-1">
                  <GraphButton onClick={() => showInGraph(`platform:${p.key}`)} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ links */
function LinksList({ c, sourcesById, onPivot, showInGraph }) {
  const [strength, setStrength] = useState('all')
  const byKey = useMemo(() => Object.fromEntries(c.entities.map((e) => [nodeId(e), e])), [c])
  if (!c.links.length) return <p className="text-[14px] text-ink-3">No links between the searches yet. Links appear when two searches share a value or an account.</p>
  const rows = c.links.filter((l) => strength === 'all' || l.strength === strength)
  return (
    <div>
      <div role="radiogroup" aria-label="Strength" className="mb-3 flex flex-wrap gap-1.5">
        {['all', 'strong', 'medium', 'weak'].map((s) => {
          const n = s === 'all' ? c.links.length : c.stats.by_strength[s]
          if (s !== 'all' && !n) return null
          return (
            <button key={s} type="button" role="radio" aria-checked={strength === s} className="chip" onClick={() => setStrength(s)}>
              {s === 'all' ? 'All' : STRENGTH[s].label}
              <span className="count">{n}</span>
            </button>
          )
        })}
      </div>
      <ul className="divide-y divide-line rounded-ctl border border-line">
        {rows.map((l, i) => (
          <li key={i} className="flex items-start gap-3 px-3 py-2.5">
            <StrengthTag strength={l.strength} />
            <div className="min-w-0 flex-1">
              <p className="text-[13.5px] leading-snug">{l.reason}</p>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {l.sources.map((sid) => (
                  <SourceChip key={sid} source={sourcesById[sid]} />
                ))}
              </div>
            </div>
            {l.entity && <GraphButton onClick={() => showInGraph(nodeId(l.entity))} />}
            {l.platform && <GraphButton onClick={() => showInGraph(`platform:${l.platform}`)} />}
            {l.entity && <PivotButton entity={byKey[nodeId(l.entity)] || l.entity} onPivot={onPivot} />}
          </li>
        ))}
      </ul>
      <p className="mt-2 text-[12.5px] text-ink-3">Strong: a searched value found in another search, or an email of a searched domain. Likely: the same value or platform reached from different searches. Possible: the part before the @ of an email is a username.</p>
    </div>
  )
}

/* ------------------------------------------------------------------ sources */
function SourcesList({ a, scans, busy, apply }) {
  const [openSource, setOpenSource] = useState(null)
  const knownScan = new Set(scans.map((s) => s.id))
  return (
    <div>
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
                <button type="button" className="rounded-ctl p-2 text-ink-3 hover:bg-raised hover:text-bad" aria-label={`Remove ${s.target} from the analysis`} disabled={busy} onClick={() => apply(() => removeAnalysisSource(a.id, s.id))}>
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
      <p className="mt-2 text-[12.5px] text-ink-3">Click a search to review its results and remove the ones you do not need: the correlation, the graph and the exports follow.</p>
    </div>
  )
}
