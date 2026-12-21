import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Sidebar from './components/Sidebar.jsx'
import HomePage from './components/HomePage.jsx'
import AnalysisNew from './components/AnalysisNew.jsx'
import AnalysisPage from './components/AnalysisPage.jsx'
import WikiPage from './components/WikiPage.jsx'
import ExternalPage from './components/ExternalPage.jsx'
import CommandBar from './components/CommandBar.jsx'
import Workspace from './components/Workspace.jsx'
import ErrorState from './components/ErrorState.jsx'
import DropOverlay from './components/DropOverlay.jsx'
import Toasts from './components/Toasts.jsx'
import { cancelScan, clearScans, createScan, deleteScan, getMeta, listAnalyses, listScans, uploadScan } from './api.js'
import { openCategory, openScan, useFileDrop, useRoute, useScanStream } from './hooks.js'
import { CATEGORY_IDS, DEFAULT_CATEGORY, DEFAULT_TYPES } from './lib/types.js'

// What is typed in each category is kept apart, so moving between categories loses nothing
const EMPTY_DRAFT = { values: {}, file: null }

export default function App() {
  const [meta, setMeta] = useState(null)
  const [metaError, setMetaError] = useState(null)
  const [scans, setScans] = useState([])
  const [analyses, setAnalyses] = useState([])
  const [draft, setDraft] = useState(EMPTY_DRAFT)
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState(null)
  const [formError, setFormError] = useState(null)
  const submitted = useRef(null) // the search started from the command bar: { id, target, file }
  const [toasts, setToasts] = useState([])
  const lastStatus = useRef({}) // scan id -> status seen last time the history was read
  const lastScanFor = useRef({}) // category -> last search opened in it

  const route = useRoute()
  const scanId = route.scanId
  const { scan, error: streamError } = useScanStream(scanId)

  // The category shown: the one in the address, or the one of the open search, or the last one visited
  const [lastCategory, setLastCategory] = useState(DEFAULT_CATEGORY)
  const routeCategory = CATEGORY_IDS.includes(route.category) ? route.category : null
  const category = routeCategory || (scanId && scan ? scan.type : lastCategory)
  useEffect(() => {
    if (CATEGORY_IDS.includes(category)) setLastCategory(category)
  }, [category])

  const loadMeta = useCallback(() => {
    setMetaError(null)
    getMeta().then(setMeta, (e) => setMetaError(e.message))
  }, [])
  const refreshScans = useCallback(() => {
    listScans().then(setScans, () => {})
  }, [])
  const refreshAnalyses = useCallback(() => {
    listAnalyses().then(setAnalyses, () => {})
  }, [])

  useEffect(() => {
    loadMeta()
    refreshScans()
    refreshAnalyses()
  }, [loadMeta, refreshScans, refreshAnalyses])

  // Coming back to the home page or opening an analysis: the lists may have changed elsewhere
  useEffect(() => {
    if (route.page === 'home' || route.page.startsWith('analysis')) {
      refreshScans()
      refreshAnalyses()
    }
  }, [route.page, route.analysisId, refreshScans, refreshAnalyses])

  // Searches keep running on the server whatever page is open. While one is running the history is
  // read again every few seconds, so the sidebar stays up to date and the end of each search is noticed.
  const anyRunning = scans.some((s) => s.status === 'running')
  useEffect(() => {
    if (!anyRunning) return undefined
    const t = setInterval(refreshScans, 3000)
    return () => clearInterval(t)
  }, [anyRunning, refreshScans])

  // A search seen running and now over: a notification with a link to its results,
  // unless its results are already on screen
  useEffect(() => {
    const before = lastStatus.current
    const ended = scans.filter((s) => before[s.id] === 'running' && s.status !== 'running' && s.id !== scanId)
    lastStatus.current = Object.fromEntries(scans.map((s) => [s.id, s.status]))
    if (ended.length) {
      setToasts((list) => [
        ...list.filter((t) => !ended.some((e) => e.id === t.id)),
        ...ended.map((s) => ({ id: s.id, target: s.target, type: s.type, status: s.status, count: s.findings_count })),
      ])
    }
  }, [scans, scanId])
  const closeToast = useCallback((id) => setToasts((list) => list.filter((t) => t.id !== id)), [])

  // Remember the search open in each category; going back to that category while it is still running reopens it
  useEffect(() => {
    if (scan?.id && scan.type) lastScanFor.current[scan.type] = scan.id
  }, [scan?.id, scan?.type])
  useEffect(() => {
    if (route.page !== 'category') return
    const id = lastScanFor.current[route.category]
    if (id && scans.some((s) => s.id === id && s.status === 'running')) window.location.replace(`#/scan/${id}`)
  }, [route.page, route.category, scans])
  const runningTypes = useMemo(() => new Set(scans.filter((s) => s.status === 'running').map((s) => s.type)), [scans])

  // Refresh the history when a search changes state (started, finished, stopped)
  useEffect(() => {
    refreshScans()
  }, [scan?.id, scan?.status, refreshScans])

  // When the search started from the command bar is over, clear the input so the next one starts clean.
  // If the user already typed something else in the meantime, it is left alone.
  useEffect(() => {
    const sent = submitted.current
    if (!sent || !scan || scan.id !== sent.id || scan.status === 'running') return
    submitted.current = null
    setDraft((d) => {
      if (sent.file) return d.file === sent.file ? { ...d, file: null } : d
      const unchanged = (d.values[sent.type] || '').trim() === sent.target
      return unchanged ? { ...d, values: { ...d.values, [sent.type]: '' } } : d
    })
  }, [scan?.id, scan?.status])

  const appName = meta?.app.name
  useEffect(() => {
    document.title = appName || 'osint-hub'
  }, [appName])

  const typeLabels = useMemo(() => Object.fromEntries((meta?.types || DEFAULT_TYPES).map((t) => [t.id, t.label])), [meta])
  const maxMb = meta?.limits?.max_upload_mb ?? 100

  // A file dropped anywhere on the page goes to the File category
  const chooseFile = useCallback((file) => {
    setFormError(null)
    setDraft((d) => ({ ...d, file }))
    if (file) openCategory('file')
  }, [])
  const setValue = (value) => setDraft((d) => ({ ...d, values: { ...d.values, [category]: value } }))
  const switchCategory = (type, value) => {
    setFormError(null)
    setDraft((d) => ({ ...d, values: { ...d.values, [type]: value } }))
    openCategory(type)
  }
  const dragging = useFileDrop(chooseFile, !!meta && !busy)

  const start = async (payload) => {
    setBusy(true)
    setProgress(null)
    setFormError(null)
    try {
      let created
      if (payload.type === 'file') {
        if (payload.file.size > maxMb * 1024 * 1024) throw new Error(`File too large: the limit is ${maxMb} MB.`)
        created = await uploadScan(payload.file, { tools: payload.tools, onProgress: setProgress })
      } else {
        created = await createScan(payload)
      }
      submitted.current = { id: created.id, type: payload.type, target: payload.target, file: payload.file }
      openScan(created.id)
      if (window.innerWidth < 1280) {
        setTimeout(() => document.getElementById('results')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80)
      }
    } catch (e) {
      setFormError(e.message)
    } finally {
      setBusy(false)
      setProgress(null)
    }
  }

  const remove = async (id) => {
    try {
      await deleteScan(id)
    } catch {
      /* already deleted */
    }
    if (id === scanId) openCategory(category)
    refreshScans()
  }

  const clearHistory = async () => {
    try {
      await clearScans()
    } finally {
      lastScanFor.current = {}
      setToasts([])
      if (scanId) openCategory(category)
      refreshScans()
    }
  }

  const message = (text) => <p className="p-4 font-mono text-sm text-ink-3 sm:p-6">{text}</p>

  let view
  if (scan) {
    view = (
      <Workspace
        key={scan.id}
        scan={scan}
        typeLabel={typeLabels[scan.type] || scan.type}
        onCancel={() => cancelScan(scan.id).catch(() => {})}
        analyses={analyses}
        onAnalysesChanged={refreshAnalyses}
      />
    )
  } else if (scanId && streamError) {
    view = (
      <div className="p-4 sm:p-6">
        <ErrorState title="Search not found" message={streamError} actionLabel="Back to start" onAction={() => openCategory(category)} />
      </div>
    )
  } else {
    view = message('Loading search…')
  }

  let body
  if (meta && (route.page === 'category' || route.page === 'scan')) {
    body = (
      <>
        {/* The form of the category: the whole page when no search is open, docked to the top above the results otherwise */}
        <div className={scanId ? 'shrink-0 border-b border-line bg-surface' : 'flex-1 lg:overflow-y-auto'}>
          <CommandBar
            key={category}
            meta={meta}
            type={category}
            value={draft.values[category] || ''}
            onValue={setValue}
            file={draft.file}
            onFile={chooseFile}
            busy={busy}
            progress={progress}
            error={formError}
            onSubmit={start}
            hasScan={!!scanId}
            onSwitch={switchCategory}
          />
        </div>
        {scanId && (
          <main id="results" className="min-h-0 flex-1 xl:overflow-hidden">
            {view}
          </main>
        )}
      </>
    )
  } else if (meta) {
    let page
    if (route.page === 'analysis-new') page = <AnalysisNew scans={scans} onCreated={refreshAnalyses} />
    else if (route.page === 'wiki') page = <WikiPage tools={meta.tools} toolId={route.toolId} />
    else if (route.page === 'external') page = <ExternalPage siteId={route.siteId} />
    else if (route.page === 'analysis') page = <AnalysisPage id={route.analysisId} scans={scans} onChanged={refreshAnalyses} onPivot={switchCategory} />
    else page = <HomePage analyses={analyses} tools={meta.tools} />
    body = <main className="flex-1 lg:overflow-y-auto">{page}</main>
  } else if (metaError) {
    body = (
      <main className="flex-1 overflow-y-auto p-4 sm:p-6">
        <div className="mx-auto w-full max-w-[760px] pt-[8vh]">
          <ErrorState title="The server is not responding" message={metaError} actionLabel="Try again" onAction={loadMeta} />
        </div>
      </main>
    )
  } else {
    body = <main className="flex-1">{message('Connecting to the backend…')}</main>
  }

  return (
    <div className="flex min-h-dvh flex-col lg:h-dvh lg:flex-row lg:overflow-hidden">
      <Sidebar
        name={appName}
        tools={meta?.tools}
        page={route.page}
        category={route.page === 'category' || (scanId && scan) ? category : null}
        analyses={analyses}
        analysisId={route.analysisId}
        scans={scans}
        activeId={scanId}
        typeLabels={typeLabels}
        onOpen={openScan}
        onDelete={remove}
        onClear={clearHistory}
        runningTypes={runningTypes}
      />
      <div className={`flex min-w-0 flex-1 flex-col lg:min-h-0 ${scanId ? 'lg:overflow-y-auto xl:overflow-hidden' : ''}`}>{body}</div>
      {dragging && <DropOverlay maxMb={maxMb} />}
      <Toasts toasts={toasts} onClose={closeToast} />
    </div>
  )
}
