import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from 'd3-force'
import Icon, { PATHS } from './Icon.jsx'
import { CONFIDENCE, ENTITY_COLOR, ENTITY_ICON, ENTITY_LABEL, ENTITY_TYPES, RELATION, SEARCHABLE, STRENGTH } from '../lib/entities.js'
import { isWebUrl, shortUrl } from '../lib/format.js'

const W = 1000
const H = 620
const LIMITS = [25, 50, 100, Infinity]
const LAYOUTS = [
  { id: 'force', label: 'Network', hint: 'Force-directed: connected nodes pull together' },
  { id: 'radial', label: 'Radial', hint: 'Searched values in the middle, accounts and entities in rings around them' },
  { id: 'layers', label: 'Columns', hint: 'Searched values, accounts and entities in columns, grouped by type' },
]
const EDGE_STYLE = {
  strong: { stroke: '#4ee6a1', width: 2.2 },
  medium: { stroke: '#9bb1ad', width: 1.5 },
  weak: { stroke: '#7b9395', width: 1.2, dash: '5 4' },
  ref: { stroke: '#2f4850', width: 1 },
}
const STRENGTH_ORDER = ['strong', 'medium', 'weak', 'ref']
const DERIVED = new Set(['email_domain', 'email_username'])

function radius(n) {
  if (n.kind === 'target') return 15 + (n.score / 100) * 6
  if (n.kind === 'platform') return 10 + (n.score / 100) * 5
  return 9 + (n.score / 100) * 7
}

function shorten(s, n = 24) {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s
}

const edgeKey = (a, b) => (a < b ? `${a}|${b}` : `${b}|${a}`)

/** The nodes and edges to draw, after the filters of the toolbar. */
function visibleGraph(graph, hiddenTypes, onlyShared, limit, minScore) {
  const keep = new Set()
  const pool = []
  for (const n of graph.nodes) {
    if (n.kind === 'target') keep.add(n.id)
    else if (!hiddenTypes.has(n.type) && (!onlyShared || n.shared) && n.score >= minScore) pool.push(n)
  }
  // Accounts and entities compete for the same places: the best score first
  pool.sort((a, b) => b.score - a.score || b.degree - a.degree || a.label.localeCompare(b.label))
  const shown = pool.slice(0, limit)
  for (const n of shown) keep.add(n.id)
  return {
    nodes: graph.nodes.filter((n) => keep.has(n.id)),
    edges: graph.edges.filter((e) => keep.has(e.source) && keep.has(e.target)),
    hidden: pool.length - shown.length,
  }
}

/** Positions in world units (centred on 0,0), computed once per graph and layout. */
function computeLayout(nodes, edges, mode) {
  const pos = {}
  if (!nodes.length) return pos
  if (mode === 'layers') {
    const cols = [nodes.filter((n) => n.kind === 'target'), nodes.filter((n) => n.kind === 'platform')]
    const ents = nodes.filter((n) => n.kind === 'entity').sort((a, b) => ENTITY_TYPES.indexOf(a.type) - ENTITY_TYPES.indexOf(b.type) || b.score - a.score)
    // Entities can be many: columns of at most 16, the types kept together
    for (let i = 0; i < ents.length; i += 16) cols.push(ents.slice(i, i + 16))
    const used = cols.filter((c) => c.length)
    used.forEach((col, ci) => {
      const step = col[0].kind === 'target' ? 92 : 54
      col.forEach((n, i) => {
        pos[n.id] = { x: (ci - (used.length - 1) / 2) * 250, y: (i - (col.length - 1) / 2) * step }
      })
    })
    return pos
  }
  if (mode === 'radial') {
    // Searched values on an inner circle; accounts, then entities, on outer rings, each one turned
    // towards the searches it comes from, so the sectors of the circle read as "found from this value"
    const targets = nodes.filter((n) => n.kind === 'target')
    const angle = {}
    const rT = targets.length > 1 ? Math.max(260, (targets.length * 260) / (2 * Math.PI)) : 0
    targets.forEach((n, i) => {
      angle[n.id] = (i / targets.length) * Math.PI * 2 - Math.PI / 2
      pos[n.id] = { x: Math.cos(angle[n.id]) * rT, y: Math.sin(angle[n.id]) * rT }
    })
    const nb = {}
    for (const e of edges) {
      ;(nb[e.source] ||= []).push(e.target)
      ;(nb[e.target] ||= []).push(e.source)
    }
    const meanAngle = (ids, fallback) => {
      let sx = 0
      let sy = 0
      for (const id of ids) {
        if (!(id in angle)) continue
        sx += Math.cos(angle[id])
        sy += Math.sin(angle[id])
      }
      return sx || sy ? Math.atan2(sy, sx) : fallback
    }
    let r = rT + 160
    for (const kind of ['platform', 'entity']) {
      const ring = nodes.filter((n) => n.kind === kind)
      if (!ring.length) continue
      const want = ring.map((n, i) => [n, meanAngle(nb[n.id] || [], (i / ring.length) * Math.PI * 2)])
      want.sort((a, b) => a[1] - b[1])
      r = Math.max(r, (ring.length * 34) / (2 * Math.PI))
      const start = want[0][1]
      want.forEach(([n], i) => {
        angle[n.id] = start + (i / ring.length) * Math.PI * 2
        pos[n.id] = { x: Math.cos(angle[n.id]) * r, y: Math.sin(angle[n.id]) * r }
      })
      r += 150
    }
    return pos
  }
  const simNodes = nodes.map((n, i) => {
    const a = (i / nodes.length) * Math.PI * 2
    const r = n.kind === 'target' ? 60 : 260
    return { id: n.id, kind: n.kind, r: radius(n), x: Math.cos(a) * r, y: Math.sin(a) * r }
  })
  const simEdges = edges.map((e) => ({ source: e.source, target: e.target, strength: e.strength, relation: e.relation }))
  const sim = forceSimulation(simNodes)
    .force(
      'link',
      forceLink(simEdges)
        .id((d) => d.id)
        .distance((l) => (DERIVED.has(l.relation) ? 95 : l.relation === 'account' ? 105 : 125))
        .strength((l) => (l.strength === 'strong' ? 0.9 : l.strength === 'ref' ? 0.35 : 0.6)),
    )
    .force('charge', forceManyBody().strength((d) => (d.kind === 'target' ? -1100 : -260)).distanceMax(800))
    .force('collide', forceCollide((d) => d.r + 22).iterations(3))
    .stop()
  sim.force('x', forceX(0).strength(0.02)).force('y', forceY(0).strength(0.1))
  for (let i = 0; i < 320; i++) sim.tick()
  for (const n of simNodes) pos[n.id] = { x: n.x, y: n.y }
  return pos
}

function fitView(pos, ids, pad = 70) {
  let x0 = Infinity
  let y0 = Infinity
  let x1 = -Infinity
  let y1 = -Infinity
  for (const id of ids) {
    const p = pos[id]
    if (!p) continue
    x0 = Math.min(x0, p.x)
    y0 = Math.min(y0, p.y)
    x1 = Math.max(x1, p.x)
    y1 = Math.max(y1, p.y)
  }
  if (!Number.isFinite(x0)) return { x: W / 2, y: H / 2, k: 1 }
  const k = Math.max(0.2, Math.min(1.6, Math.min((W - 2 * pad) / (x1 - x0 || 1), (H - 2 * pad - 20) / (y1 - y0 || 1))))
  return { k, x: W / 2 - ((x0 + x1) / 2) * k, y: H / 2 - ((y0 + y1) / 2) * k - 6 }
}

/** Shortest path (fewest steps) between two nodes: list of node ids, [] when they are not connected. */
function shortestPath(edges, from, to) {
  if (!from || !to || from === to) return null
  const adj = {}
  for (const e of edges) {
    ;(adj[e.source] ||= []).push(e.target)
    ;(adj[e.target] ||= []).push(e.source)
  }
  const prev = { [from]: null }
  const queue = [from]
  while (queue.length) {
    const cur = queue.shift()
    if (cur === to) break
    for (const nb of adj[cur] || []) {
      if (!(nb in prev)) {
        prev[nb] = cur
        queue.push(nb)
      }
    }
  }
  if (!(to in prev)) return []
  const path = []
  for (let c = to; c != null; c = prev[c]) path.unshift(c)
  return path
}

function neighbourhood(edges, start, hops) {
  const seen = new Set([start])
  let frontier = new Set([start])
  for (let h = 0; h < hops; h++) {
    const next = new Set()
    for (const e of edges) {
      if (frontier.has(e.source) && !seen.has(e.target)) next.add(e.target)
      if (frontier.has(e.target) && !seen.has(e.source)) next.add(e.source)
    }
    next.forEach((id) => seen.add(id))
    frontier = next
  }
  return seen
}

/**
 * Entity graph of an analysis: the searched values, the accounts and the entities, and how they connect.
 * Three layouts, filters by type, score and "in common", search, a details panel with the connections
 * of the selected node, focus on its neighbourhood, shortest path between two nodes, full screen and
 * export of the current view as SVG or PNG.
 */
export default function EntityGraph({ graph, analysisName, onPivot, focusRequest }) {
  const [mode, setMode] = useState('force')
  const [hiddenTypes, setHiddenTypes] = useState(() => new Set())
  const [onlyShared, setOnlyShared] = useState(false)
  const [limit, setLimit] = useState(50)
  const [minScore, setMinScore] = useState(0)
  const [labels, setLabels] = useState('auto')
  const [query, setQuery] = useState('')
  const [hover, setHover] = useState(null)
  const [hoverEdge, setHoverEdge] = useState(null)
  const [selected, setSelected] = useState(null)
  const [focusHops, setFocusHops] = useState(0)
  const [pathFrom, setPathFrom] = useState(null)
  const [pathTo, setPathTo] = useState(null)
  const [fullscreen, setFullscreen] = useState(false)
  const [copied, setCopied] = useState(false)

  const vis = useMemo(() => visibleGraph(graph, hiddenTypes, onlyShared, limit, minScore), [graph, hiddenTypes, onlyShared, limit, minScore])
  // Focus: only the neighbourhood of the selected node
  const shownIds = useMemo(() => {
    if (!focusHops || !selected || !vis.nodes.some((n) => n.id === selected)) return null
    return neighbourhood(vis.edges, selected, focusHops)
  }, [focusHops, selected, vis])
  const nodes = useMemo(() => (shownIds ? vis.nodes.filter((n) => shownIds.has(n.id)) : vis.nodes), [vis, shownIds])
  const edges = useMemo(() => (shownIds ? vis.edges.filter((e) => shownIds.has(e.source) && shownIds.has(e.target)) : vis.edges), [vis, shownIds])
  const byId = useMemo(() => Object.fromEntries(graph.nodes.map((n) => [n.id, n])), [graph])

  const auto = useMemo(() => computeLayout(nodes, edges, mode), [nodes, edges, mode])
  const [moved, setMoved] = useState({})
  const pos = useMemo(() => ({ ...auto, ...moved }), [auto, moved])
  const [view, setView] = useState(() => fitView(auto, Object.keys(auto)))
  useEffect(() => {
    setMoved({})
    setView(fitView(auto, Object.keys(auto)))
  }, [auto])

  const svgRef = useRef(null)
  const boxRef = useRef(null)
  const drag = useRef(null)
  const viewRef = useRef(view)
  viewRef.current = view
  const [dragging, setDragging] = useState(null)

  const centreOn = useCallback(
    (id) => {
      const p = pos[id]
      if (!p) return
      setView((v) => {
        const k = Math.max(v.k, 1)
        return { k, x: W / 2 - p.x * k, y: H / 2 - p.y * k }
      })
    },
    [pos],
  )

  // Selection asked from outside ("Show in graph" in the tables): make the node visible, select it, centre on it
  const pendingCentre = useRef(null)
  useEffect(() => {
    const n = focusRequest?.id && byId[focusRequest.id]
    if (!n) return
    if (hiddenTypes.has(n.type)) setHiddenTypes((s) => new Set([...s].filter((t) => t !== n.type)))
    if (n.kind !== 'target' && !vis.nodes.some((x) => x.id === n.id)) {
      setLimit(Infinity)
      setMinScore(0)
      setOnlyShared(false)
    }
    setFocusHops(0)
    setSelected(n.id)
    pendingCentre.current = n.id
  }, [focusRequest]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (pendingCentre.current && pos[pendingCentre.current]) {
      centreOn(pendingCentre.current)
      pendingCentre.current = null
    }
  }, [pos, centreOn])

  useEffect(() => {
    const onFs = () => setFullscreen(document.fullscreenElement === boxRef.current)
    const onKey = (e) => {
      if (e.key !== 'Escape' || document.fullscreenElement) return
      setSelected(null)
      setPathFrom(null)
      setPathTo(null)
    }
    document.addEventListener('fullscreenchange', onFs)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('fullscreenchange', onFs)
      document.removeEventListener('keydown', onKey)
    }
  }, [])

  const svgPoint = (ev) => {
    const m = svgRef.current?.getScreenCTM()
    if (!m) return { x: 0, y: 0 }
    const pt = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(m.inverse())
    return { x: pt.x, y: pt.y }
  }
  const zoomAt = (cx, cy, factor) =>
    setView((v) => {
      const k = Math.max(0.15, Math.min(5, v.k * factor))
      const f = k / v.k
      return { k, x: cx - (cx - v.x) * f, y: cy - (cy - v.y) * f }
    })
  // The wheel zooms around the mouse; a native listener so the page does not scroll at the same time
  useEffect(() => {
    const svg = svgRef.current
    if (!svg) return
    const onWheel = (ev) => {
      ev.preventDefault()
      const p = svgPoint(ev)
      zoomAt(p.x, p.y, Math.exp(-ev.deltaY * 0.0015))
    }
    svg.addEventListener('wheel', onWheel, { passive: false })
    return () => svg.removeEventListener('wheel', onWheel)
  })

  const choose = (id, shift) => {
    if (shift && selected && id !== selected) {
      setPathFrom(selected)
      setPathTo(id)
      return
    }
    if (pathFrom && !pathTo && id !== pathFrom) {
      setPathTo(id)
      return
    }
    setSelected((cur) => (cur === id ? null : id))
  }

  const onPointerDown = (ev, nodeId) => {
    if (ev.button !== 0) return
    ev.stopPropagation()
    const p = svgPoint(ev)
    const v = viewRef.current
    if (nodeId) {
      const np = pos[nodeId]
      drag.current = { kind: 'node', id: nodeId, ox: (p.x - v.x) / v.k - np.x, oy: (p.y - v.y) / v.k - np.y, sx: p.x, sy: p.y, moved: false, shift: ev.shiftKey }
    } else {
      drag.current = { kind: 'pan', sx: p.x, sy: p.y, vx: v.x, vy: v.y, moved: false }
    }
    svgRef.current.setPointerCapture(ev.pointerId)
    setDragging(drag.current.kind)
  }
  const onPointerMove = (ev) => {
    const d = drag.current
    if (!d) return
    const p = svgPoint(ev)
    if (!d.moved && Math.hypot(p.x - d.sx, p.y - d.sy) < 3) return
    d.moved = true
    if (d.kind === 'node') {
      const v = viewRef.current
      setMoved((m) => ({ ...m, [d.id]: { x: (p.x - v.x) / v.k - d.ox, y: (p.y - v.y) / v.k - d.oy } }))
    } else {
      setView((v) => ({ ...v, x: d.vx + p.x - d.sx, y: d.vy + p.y - d.sy }))
    }
  }
  const onPointerUp = () => {
    const d = drag.current
    drag.current = null
    setDragging(null)
    if (!d || d.moved) return
    if (d.kind === 'node') choose(d.id, d.shift)
    else if (!pathFrom || pathTo) setSelected(null)
  }

  const path = useMemo(() => (pathFrom && pathTo ? shortestPath(vis.edges, pathFrom, pathTo) : null), [vis, pathFrom, pathTo])
  const pathNodes = useMemo(() => new Set(path || []), [path])
  const pathEdges = useMemo(() => {
    const s = new Set()
    for (let i = 0; path && i < path.length - 1; i++) s.add(edgeKey(path[i], path[i + 1]))
    return s
  }, [path])
  const clearPath = () => {
    setPathFrom(null)
    setPathTo(null)
  }

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return []
    return nodes.filter((n) => n.label.toLowerCase().includes(q) || n.value.toLowerCase().includes(q)).slice(0, 8)
  }, [query, nodes])

  const exportImage = async (kind) => {
    const svg = svgRef.current
    if (!svg) return
    const clone = svg.cloneNode(true)
    clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
    clone.setAttribute('width', String(W * 2))
    clone.setAttribute('height', String(H * 2))
    clone.querySelectorAll('[data-export="skip"]').forEach((el) => el.remove())
    const src = new XMLSerializer().serializeToString(clone)
    const base = `${(analysisName || 'analysis').replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '').toLowerCase() || 'analysis'}-graph`
    const download = (blob, name) => {
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = name
      a.click()
      setTimeout(() => URL.revokeObjectURL(url), 2000)
    }
    const svgBlob = new Blob([src], { type: 'image/svg+xml;charset=utf-8' })
    if (kind === 'svg') return download(svgBlob, `${base}.svg`)
    const url = URL.createObjectURL(svgBlob)
    const img = new Image()
    await new Promise((resolve, reject) => {
      img.onload = resolve
      img.onerror = reject
      img.src = url
    })
    const canvas = document.createElement('canvas')
    canvas.width = W * 2
    canvas.height = H * 2
    canvas.getContext('2d').drawImage(img, 0, 0, W * 2, H * 2)
    URL.revokeObjectURL(url)
    canvas.toBlob((b) => b && download(b, `${base}.png`), 'image/png')
  }

  const toggleFullscreen = () => {
    if (document.fullscreenElement) document.exitFullscreen()
    else boxRef.current?.requestFullscreen?.()
  }

  if (graph.nodes.length < 2) {
    return <p className="text-[14px] text-ink-3">The graph appears once the searches in this analysis have results.</p>
  }

  const focus = hover || selected
  const near = new Set(focus ? [focus, ...edges.flatMap((e) => (e.source === focus ? [e.target] : e.target === focus ? [e.source] : []))] : [])
  const sel = selected ? byId[selected] : null
  const legendTypes = [...ENTITY_TYPES, 'platform'].filter((t) => graph.nodes.some((n) => n.type === t && n.kind !== 'target'))
  const toggleType = (t) =>
    setHiddenTypes((s) => {
      const next = new Set(s)
      if (next.has(t)) next.delete(t)
      else next.add(t)
      return next
    })
  const showLabel = (n) => {
    if (n.kind === 'target' || n.id === focus || pathNodes.has(n.id)) return true
    if (labels === 'none') return false
    if (labels === 'all') return true
    return n.score >= 40 || near.has(n.id) || view.k >= 1.35 || nodes.length <= 30
  }
  const hoverNode = hover ? byId[hover] : null
  const hp = hover && pos[hover]
  const edgeTip = hoverEdge && edges.find((e) => e.id === hoverEdge)
  const top = [...vis.nodes].sort((a, b) => b.degree - a.degree || b.score - a.score).slice(0, 5)
  const connections = sel
    ? graph.edges
        .filter((e) => e.source === sel.id || e.target === sel.id)
        .map((e) => ({ e, other: byId[e.source === sel.id ? e.target : e.source] }))
        .filter((x) => x.other)
        .sort((a, b) => STRENGTH_ORDER.indexOf(a.e.strength) - STRENGTH_ORDER.indexOf(b.e.strength) || b.other.score - a.other.score)
    : []
  const pick = (id) => {
    setSelected(id)
    centreOn(id)
  }

  return (
    <div ref={boxRef} className={`flex flex-col overflow-hidden rounded-ctl border border-line bg-surface ${fullscreen ? 'h-screen' : ''}`}>
      {/* ---- toolbar */}
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2 text-[12.5px]">
        <div role="radiogroup" aria-label="Layout" className="inline-flex overflow-hidden rounded-ctl border border-line-strong">
          {LAYOUTS.map((l) => (
            <button key={l.id} type="button" role="radio" aria-checked={mode === l.id} title={l.hint} onClick={() => setMode(l.id)} className={`px-2.5 py-1 ${mode === l.id ? 'bg-raised text-ink' : 'text-ink-2 hover:text-ink'}`}>
              {l.label}
            </button>
          ))}
        </div>
        <label className="prompt min-h-8 w-[200px]">
          <span className="flex items-center pl-2.5 text-ink-3">
            <Icon name="search" size={14} />
          </span>
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && matches[0]) {
                pick(matches[0].id)
                setQuery('')
              }
            }}
            placeholder="Find a node"
            aria-label="Find a node in the graph"
            className="!py-1 !text-[13px]"
          />
        </label>
        <select value={String(limit)} onChange={(e) => setLimit(Number(e.target.value))} aria-label="How many accounts and entities to draw" className="rounded-ctl border border-line-strong bg-base px-2 py-1 text-ink">
          {LIMITS.map((l) => (
            <option key={l} value={String(l)}>
              {l === Infinity ? 'All nodes' : `Top ${l} nodes`}
            </option>
          ))}
        </select>
        <select value={String(minScore)} onChange={(e) => setMinScore(Number(e.target.value))} aria-label="Minimum score" className="rounded-ctl border border-line-strong bg-base px-2 py-1 text-ink">
          <option value="0">Any score</option>
          <option value="40">Score 40+</option>
          <option value="70">Score 70+</option>
        </select>
        <select value={labels} onChange={(e) => setLabels(e.target.value)} aria-label="Labels" className="rounded-ctl border border-line-strong bg-base px-2 py-1 text-ink">
          <option value="auto">Labels: smart</option>
          <option value="all">Labels: all</option>
          <option value="none">Labels: searched only</option>
        </select>
        <label className="flex cursor-pointer items-center gap-1.5 text-ink-2">
          <input type="checkbox" checked={onlyShared} onChange={(e) => setOnlyShared(e.target.checked)} className="accent-[#4ee6a1]" />
          Only in common
        </label>
        <span className="ml-auto inline-flex items-center gap-1">
          <button type="button" className="btn px-2 py-1" onClick={() => zoomAt(W / 2, H / 2, 1.25)} aria-label="Zoom in" title="Zoom in">
            <Icon name="plus" size={14} />
          </button>
          <button type="button" className="btn px-2 py-1" onClick={() => zoomAt(W / 2, H / 2, 0.8)} aria-label="Zoom out" title="Zoom out">
            <Icon name="minus" size={14} />
          </button>
          <button type="button" className="btn px-2 py-0.5 text-[12.5px]" onClick={() => setView(fitView(pos, nodes.map((n) => n.id)))} title="Fit the whole graph in view">
            Fit
          </button>
          <button
            type="button"
            className="btn px-2 py-0.5 text-[12.5px]"
            onClick={() => {
              setMoved({})
              setView(fitView(auto, Object.keys(auto)))
            }}
            title="Put the nodes back where the layout placed them"
          >
            Reset
          </button>
          <button type="button" className="btn px-2 py-0.5 text-[12.5px]" onClick={() => exportImage('png')} title="Download the graph as you see it now, as a PNG image">
            <Icon name="download" size={13} />
            PNG
          </button>
          <button type="button" className="btn px-2 py-0.5 text-[12.5px]" onClick={() => exportImage('svg')} title="Download the graph as you see it now, as an SVG image">
            SVG
          </button>
          <button type="button" className="btn px-2 py-1" onClick={toggleFullscreen} aria-label={fullscreen ? 'Leave full screen' : 'Full screen'} title={fullscreen ? 'Leave full screen' : 'Full screen'}>
            <Icon name={fullscreen ? 'x' : 'crosshair'} size={14} />
          </button>
        </span>
      </div>

      {/* ---- legend: also the filter by type */}
      <div className="flex flex-wrap items-center gap-1.5 border-b border-line px-3 py-1.5 text-[12.5px]" role="group" aria-label="Show or hide a type">
        <span className="mr-1 inline-flex items-center gap-1.5 text-ink-2">
          <svg width="16" height="16" aria-hidden="true">
            <circle cx="8" cy="8" r="6" fill="none" stroke="#4ee6a1" strokeWidth="2" />
          </svg>
          Searched
        </span>
        {legendTypes.map((t) => {
          const off = hiddenTypes.has(t)
          const n = graph.nodes.filter((x) => x.type === t && x.kind !== 'target').length
          return (
            <button
              key={t}
              type="button"
              aria-pressed={!off}
              onClick={() => toggleType(t)}
              title={off ? `Show ${ENTITY_LABEL[t]}` : `Hide ${ENTITY_LABEL[t]}`}
              className={`inline-flex items-center gap-1.5 rounded-[2px] border px-1.5 py-0.5 ${off ? 'border-line text-ink-3 line-through opacity-60' : 'border-line-strong text-ink-2 hover:text-ink'}`}
            >
              <svg width="12" height="12" aria-hidden="true">
                {t === 'platform' ? <rect x="1" y="1" width="10" height="10" rx="2.5" fill={ENTITY_COLOR[t]} /> : <circle cx="6" cy="6" r="5" fill={ENTITY_COLOR[t]} />}
              </svg>
              <Icon name={ENTITY_ICON[t]} size={12} />
              {ENTITY_LABEL[t]}
              <span className="font-mono text-ink-3">{n}</span>
            </button>
          )
        })}
        <span className="ml-auto hidden items-center gap-3 text-ink-3 xl:inline-flex">
          <EdgeKey s="strong" label="Strong" />
          <EdgeKey s="medium" label="Likely" />
          <EdgeKey s="weak" label="Possible" />
          <EdgeKey s="ref" label="Source" />
        </span>
      </div>

      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        {/* ---- drawing */}
        <div className="relative min-w-0 flex-1 bg-[#0f171a]">
          {pathFrom && !pathTo && (
            <p className="absolute left-3 top-3 z-10 rounded-ctl border border-amber/60 bg-base/95 px-2.5 py-1.5 text-[12.5px] text-amber">
              Click the node to reach from {shorten(byId[pathFrom]?.label || '', 28)}.{' '}
              <button type="button" className="underline" onClick={clearPath}>
                Cancel
              </button>
            </p>
          )}
          {matches.length > 0 && (
            <ul className="absolute left-3 top-3 z-10 w-[260px] rounded-ctl border border-line-strong bg-base/95 py-1 text-[12.5px] shadow-lg" aria-label="Nodes found">
              {matches.map((m) => (
                <li key={m.id}>
                  <button
                    type="button"
                    className="flex w-full items-center gap-2 px-2.5 py-1 text-left hover:bg-raised"
                    onClick={() => {
                      pick(m.id)
                      setQuery('')
                    }}
                  >
                    <Icon name={ENTITY_ICON[m.type] || 'search'} size={13} className="shrink-0 text-ink-3" />
                    <span className="truncate font-mono">{m.label}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <svg
            ref={svgRef}
            viewBox={`0 0 ${W} ${H}`}
            preserveAspectRatio="xMidYMid meet"
            className={`block w-full touch-none select-none ${fullscreen ? 'h-full' : 'h-auto'} ${dragging ? 'cursor-grabbing' : 'cursor-grab'}`}
            role="img"
            aria-label={`Graph of the analysis: ${nodes.length} nodes and ${edges.length} links`}
            onPointerDown={(ev) => onPointerDown(ev, null)}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
          >
            <defs>
              {/* Dot grid: it moves and zooms with the graph */}
              <pattern id="graph-dots" width="28" height="28" patternUnits="userSpaceOnUse" patternTransform={`translate(${view.x},${view.y}) scale(${view.k})`}>
                <circle cx="14" cy="14" r="1.1" fill="#22343a" />
              </pattern>
            </defs>
            <rect width={W} height={H} fill="#0f171a" />
            <rect width={W} height={H} fill="url(#graph-dots)" />
            <g transform={`translate(${view.x},${view.y}) scale(${view.k})`}>
              {edges.map((e) => {
                const a = pos[e.source]
                const b = pos[e.target]
                if (!a || !b) return null
                const onPath = pathEdges.has(edgeKey(e.source, e.target))
                const lit = focus && (e.source === focus || e.target === focus)
                const st = EDGE_STYLE[e.strength]
                const dim = (focus && !lit) || (pathEdges.size > 0 && !onPath)
                return (
                  <g key={e.id} onMouseEnter={() => !drag.current && setHoverEdge(e.id)} onMouseLeave={() => setHoverEdge(null)}>
                    <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="transparent" strokeWidth={10 / view.k} data-export="skip" />
                    <line
                      x1={a.x}
                      y1={a.y}
                      x2={b.x}
                      y2={b.y}
                      stroke={onPath ? '#f0b648' : lit && e.strength === 'ref' ? '#7b9395' : st.stroke}
                      strokeWidth={(onPath ? 3 : lit ? st.width + 0.6 : st.width) / Math.sqrt(view.k)}
                      strokeDasharray={st.dash || (DERIVED.has(e.relation) ? '5 4' : undefined)}
                      strokeLinecap="round"
                      opacity={dim ? 0.18 : 1}
                    />
                  </g>
                )
              })}
              {nodes.map((n) => {
                const p = pos[n.id]
                if (!p) return null
                const r = radius(n)
                const fill = ENTITY_COLOR[n.type] || ENTITY_COLOR.platform
                const dim = (focus && !near.has(n.id)) || (pathNodes.size > 0 && !pathNodes.has(n.id))
                const s = r * 1.05
                return (
                  <g
                    key={n.id}
                    transform={`translate(${p.x},${p.y})`}
                    opacity={dim ? 0.22 : 1}
                    className={dragging ? 'cursor-grabbing' : 'cursor-pointer'}
                    onMouseEnter={() => !drag.current && setHover(n.id)}
                    onMouseLeave={() => setHover(null)}
                    onPointerDown={(ev) => onPointerDown(ev, n.id)}
                  >
                    {(n.id === selected || pathNodes.has(n.id)) && <circle r={r + 10} fill="none" stroke={pathNodes.has(n.id) ? '#f0b648' : '#d8e6e3'} strokeWidth={1.5} strokeDasharray="3 3" />}
                    {n.searched && <circle r={r + 5} fill="none" stroke="#4ee6a1" strokeWidth={2.4} />}
                    {n.shared && !n.searched && <circle r={r + 4} fill="none" stroke="#d8e6e3" strokeWidth={1.2} strokeDasharray="2 2.5" />}
                    {n.kind === 'platform' ? (
                      <rect x={-r} y={-r} width={2 * r} height={2 * r} rx={r * 0.32} fill={fill} stroke="#0c1215" strokeWidth={2} />
                    ) : (
                      <circle r={r} fill={fill} stroke="#0c1215" strokeWidth={2} />
                    )}
                    <g transform={`translate(${-s / 2},${-s / 2}) scale(${s / 24})`} fill="none" stroke="#0c1215" strokeWidth={2.3} strokeLinecap="round" strokeLinejoin="round" pointerEvents="none">
                      {PATHS[ENTITY_ICON[n.type] || 'search']}
                    </g>
                    {showLabel(n) && (
                      <text
                        y={r + (n.searched ? 19 : 14) / Math.min(1, view.k)}
                        textAnchor="middle"
                        fontSize={(n.kind === 'target' ? 13.5 : 11.5) / (view.k < 1 ? view.k : Math.sqrt(view.k))}
                        fontFamily="IBM Plex Mono, ui-monospace, monospace"
                        fill={n.kind === 'target' ? '#d8e6e3' : '#b4c6c3'}
                        fontWeight={n.kind === 'target' ? 600 : 400}
                        paintOrder="stroke"
                        stroke="#0f171a"
                        strokeWidth={4 / (view.k < 1 ? view.k : Math.sqrt(view.k))}
                        strokeLinejoin="round"
                      >
                        {shorten(n.label, n.kind === 'target' ? 32 : 24)}
                      </text>
                    )}
                  </g>
                )
              })}
            </g>
          </svg>
          {hoverNode && hp && !dragging && (
            <div
              className="pointer-events-none absolute z-10 max-w-[280px] rounded-ctl border border-line-strong bg-base/95 px-2.5 py-2 text-[12.5px] shadow-lg"
              style={{ left: `${Math.min(70, Math.max(0, ((hp.x * view.k + view.x) / W) * 100 + 2))}%`, top: `${Math.min(78, Math.max(0, ((hp.y * view.k + view.y) / H) * 100 + 3))}%` }}
            >
              <p className="flex items-center gap-1.5 text-ink-3">
                <Icon name={ENTITY_ICON[hoverNode.type] || 'search'} size={12} />
                {ENTITY_LABEL[hoverNode.type] || hoverNode.type}
                {hoverNode.searched && <span className="text-signal">· searched</span>}
              </p>
              <p className="break-all font-mono text-ink">{hoverNode.label}</p>
              <p className="mt-1 text-ink-2">
                Score <span className="font-mono text-ink">{hoverNode.score}</span> · {hoverNode.degree} {hoverNode.degree === 1 ? 'link' : 'links'} · {hoverNode.sources.length} {hoverNode.sources.length === 1 ? 'search' : 'searches'}
              </p>
            </div>
          )}
          {edgeTip && !hoverNode && !dragging && (
            <div className="pointer-events-none absolute bottom-3 left-3 z-10 max-w-[80%] rounded-ctl border border-line-strong bg-base/95 px-2.5 py-1.5 text-[12.5px] shadow-lg">
              <span className={`mr-2 rounded-[2px] border px-1 font-mono text-[10.5px] uppercase ${STRENGTH[edgeTip.strength].cls}`}>{STRENGTH[edgeTip.strength].label}</span>
              <span className="text-ink-2">{edgeTip.label}</span>
            </div>
          )}
        </div>

        {/* ---- details panel */}
        <aside className={`w-full shrink-0 overflow-y-auto border-t border-line p-3.5 text-[13px] lg:w-[290px] lg:border-l lg:border-t-0 ${fullscreen ? '' : 'lg:max-h-[640px]'}`} aria-label="Details">
          {path && (
            <div className="mb-4 rounded-ctl border border-amber/50 bg-amber/5 p-2.5">
              <p className="mb-1.5 flex items-center justify-between font-semibold text-amber">
                {path.length ? `Path: ${path.length - 1} ${path.length === 2 ? 'step' : 'steps'}` : 'No path'}
                <button type="button" className="text-[12px] font-normal text-ink-2 underline" onClick={clearPath}>
                  Clear
                </button>
              </p>
              {path.length ? (
                <ol className="space-y-0.5">
                  {path.map((id, i) => (
                    <li key={id} className="flex items-center gap-1.5">
                      <span className="w-4 shrink-0 text-right font-mono text-[11px] text-ink-3">{i + 1}</span>
                      <Icon name={ENTITY_ICON[byId[id]?.type] || 'search'} size={12} className="shrink-0 text-ink-3" />
                      <span className="truncate font-mono text-[12.5px]">{byId[id]?.label}</span>
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="text-ink-2">These two nodes are not connected in the graph as it is filtered now.</p>
              )}
            </div>
          )}
          {sel ? (
            <NodeDetails
              node={sel}
              connections={connections}
              focusHops={focusHops}
              setFocusHops={setFocusHops}
              onSelect={pick}
              onPath={() => {
                setPathFrom(sel.id)
                setPathTo(null)
              }}
              onPivot={onPivot}
              copied={copied}
              onCopy={() => {
                navigator.clipboard?.writeText(sel.label).then(() => {
                  setCopied(true)
                  setTimeout(() => setCopied(false), 1200)
                })
              }}
            />
          ) : (
            <div>
              <h4 className="mb-2 text-[13.5px] font-semibold">Graph overview</h4>
              <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-ink-2">
                <dt>Nodes drawn</dt>
                <dd className="text-right font-mono text-ink">
                  {nodes.length}
                  <span className="text-ink-3"> / {graph.stats.nodes}</span>
                </dd>
                <dt>Links drawn</dt>
                <dd className="text-right font-mono text-ink">
                  {edges.length}
                  <span className="text-ink-3"> / {graph.stats.edges}</span>
                </dd>
                <dt>Separate groups</dt>
                <dd className="text-right font-mono text-ink">{graph.stats.components}</dd>
                <dt>Density</dt>
                <dd className="text-right font-mono text-ink">{graph.stats.density.toFixed(3)}</dd>
              </dl>
              {vis.hidden > 0 && (
                <p className="mt-2 text-[12.5px] text-ink-3">
                  {vis.hidden} {vis.hidden === 1 ? 'node with a lower score is' : 'nodes with a lower score are'} not drawn.{' '}
                  <button type="button" className="text-link underline" onClick={() => setLimit(Infinity)}>
                    Show all
                  </button>
                </p>
              )}
              <h4 className="mb-1.5 mt-4 text-[13.5px] font-semibold">Most connected</h4>
              <ul className="space-y-0.5">
                {top.map((n) => (
                  <li key={n.id}>
                    <button type="button" className="flex w-full items-center gap-2 rounded-ctl px-1.5 py-1 text-left hover:bg-raised" onClick={() => pick(n.id)}>
                      <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: ENTITY_COLOR[n.type] || ENTITY_COLOR.platform }} />
                      <span className="min-w-0 flex-1 truncate font-mono text-[12.5px]">{n.label}</span>
                      <span className="font-mono text-[12px] text-ink-3">{n.degree}</span>
                    </button>
                  </li>
                ))}
              </ul>
              <p className="mt-4 text-[12.5px] leading-relaxed text-ink-3">
                Click a node for its details, drag it to move it, use the wheel to zoom. Shift+click a second node to see the shortest path between the two. The size of a node follows its score; a dashed ring marks a value found in more than one search.
              </p>
            </div>
          )}
        </aside>
      </div>
    </div>
  )
}

function NodeDetails({ node, connections, focusHops, setFocusHops, onSelect, onPath, onPivot, copied, onCopy }) {
  const conf = CONFIDENCE[node.confidence]
  return (
    <div>
      <p className="flex flex-wrap items-center gap-1.5 text-[12px] text-ink-3">
        <Icon name={ENTITY_ICON[node.type] || 'search'} size={13} />
        {ENTITY_LABEL[node.type] || node.type}
        {node.searched && <span className="rounded-[2px] border border-signal/60 px-1 text-[11px] text-signal">searched</span>}
        {node.shared && !node.searched && <span className="rounded-[2px] border border-line-strong px-1 text-[11px] text-ink-2">in common</span>}
      </p>
      <p className="mt-1 break-all font-mono text-[14px] leading-snug">{node.label}</p>
      <div className="mt-3">
        <div className="mb-1 flex items-baseline justify-between text-[12px]">
          <span className="text-ink-2">Score</span>
          <span>
            <span className="font-mono text-ink">{node.score}</span>
            <span className={`ml-2 ${conf.cls}`}>{conf.label} confidence</span>
          </span>
        </div>
        <div className="h-1.5 overflow-hidden rounded-full bg-raised">
          <div className="h-full rounded-full bg-ink-2" style={{ width: `${node.score}%` }} />
        </div>
      </div>
      <div className="mt-3 grid grid-cols-3 gap-2 text-center">
        {[
          [node.degree, 'links'],
          [node.sources.length, node.sources.length === 1 ? 'search' : 'searches'],
          [node.tools.length, node.tools.length === 1 ? 'tool' : 'tools'],
        ].map(([v, l]) => (
          <div key={l} className="rounded-ctl border border-line p-1.5">
            <p className="font-mono text-[15px]">{v}</p>
            <p className="text-[11.5px] text-ink-3">{l}</p>
          </div>
        ))}
      </div>
      {node.tools.length > 0 && <p className="mt-2 text-[12px] text-ink-3">Seen by {node.tools.join(', ')}</p>}
      <div className="mt-3 flex flex-wrap gap-1.5">
        {!node.searched && SEARCHABLE.has(node.type) && (
          <button type="button" className="btn btn-primary px-2 py-1 text-[12.5px]" onClick={() => onPivot(node.type, node.label)}>
            <Icon name="search" size={13} />
            Search this
          </button>
        )}
        {isWebUrl(node.url) && (
          <a href={node.url} target="_blank" rel="noopener noreferrer" className="btn px-2 py-1 text-[12.5px]" title={shortUrl(node.url)}>
            <Icon name="external" size={13} />
            Open
          </a>
        )}
        <button type="button" className="btn px-2 py-1 text-[12.5px]" onClick={onCopy}>
          {copied ? 'Copied' : 'Copy'}
        </button>
        <button type="button" className="btn px-2 py-1 text-[12.5px]" onClick={onPath} title="Then click another node to see the shortest path">
          Path to…
        </button>
      </div>
      <div className="mt-3 flex items-center gap-1.5 text-[12.5px] text-ink-2">
        <span className="mr-0.5">Focus</span>
        {[0, 1, 2].map((h) => (
          <button key={h} type="button" aria-pressed={focusHops === h} onClick={() => setFocusHops(h)} className={`rounded-ctl border px-1.5 py-0.5 ${focusHops === h ? 'border-signal text-signal' : 'border-line-strong hover:text-ink'}`}>
            {h === 0 ? 'Off' : `${h} ${h === 1 ? 'step' : 'steps'}`}
          </button>
        ))}
      </div>
      <h4 className="mb-1.5 mt-4 text-[13px] font-semibold">
        Connections <span className="font-mono font-normal text-ink-3">{connections.length}</span>
      </h4>
      <ul className="space-y-0.5">
        {connections.slice(0, 60).map(({ e, other }) => (
          <li key={e.id}>
            <button type="button" className="w-full rounded-ctl px-1.5 py-1 text-left hover:bg-raised" onClick={() => onSelect(other.id)} title={e.label}>
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: ENTITY_COLOR[other.type] || ENTITY_COLOR.platform }} />
                <span className="min-w-0 flex-1 truncate font-mono text-[12.5px]">{other.label}</span>
                {e.strength !== 'ref' && <span className={`shrink-0 font-mono text-[10.5px] uppercase ${STRENGTH[e.strength].cls.split(' ')[0]}`}>{STRENGTH[e.strength].label}</span>}
              </span>
              <span className="block truncate pl-3.5 text-[11.5px] text-ink-3">{RELATION[e.relation] || e.relation}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

function EdgeKey({ s, label }) {
  const st = EDGE_STYLE[s]
  return (
    <span className="inline-flex items-center gap-1.5">
      <svg width="22" height="8" aria-hidden="true">
        <line x1="1" y1="4" x2="21" y2="4" stroke={s === 'ref' ? '#4a6670' : st.stroke} strokeWidth={st.width + 0.3} strokeDasharray={st.dash} />
      </svg>
      {label}
    </span>
  )
}
