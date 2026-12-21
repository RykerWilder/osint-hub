import { useEffect, useMemo, useRef, useState } from 'react'
import Icon from './Icon.jsx'
import { TYPE_ICON } from '../lib/types.js'

const ENTITY_ICON = { ...TYPE_ICON, name: 'idcard', ip: 'network', platform: 'user' }
const KIND_LABEL = { email: 'Email', phone: 'Phone', username: 'Username', name: 'Name', domain: 'Domain', ip: 'IP', platform: 'Account' }
// Graph colours: the searched data in green, accounts in pale blue, everything else neutral
const COLOR = { target: '#4ee6a1', platform: '#62c7f5', entity: '#9bb1ad', shared: '#f0b648' }

const W = 960
const H = 520
const MAX_ENTITIES = 40

/**
 * Builds nodes and edges from the correlation:
 * - one node per search (its target), merged with the entity of the same value;
 * - one node per platform where an account was found, linked to the searches that found it;
 * - the entities found in the results (the shared ones first), linked to the searches where they appear;
 * - dashed edges for the derived links (the domain of an email, the username before the @).
 */
function buildGraph(analysis, onlyShared) {
  const c = analysis.correlation
  const nodes = new Map()
  const edges = []
  const addEdge = (a, b, dashed = false) => {
    if (a === b || !nodes.has(a) || !nodes.has(b)) return
    if (edges.some((e) => (e.a === a && e.b === b) || (e.a === b && e.b === a))) return
    edges.push({ a, b, dashed })
  }

  const srcNode = {}
  for (const s of analysis.sources) {
    const ent = c.entities.find((e) => e.targets.includes(s.id))
    const id = ent ? `${ent.type}:${ent.value}` : `src:${s.id}`
    srcNode[s.id] = id
    if (!nodes.has(id)) nodes.set(id, { id, kind: 'target', type: s.type, label: s.target, detail: 'Searched' })
  }
  for (const p of c.platforms) {
    const id = `platform:${p.key}`
    nodes.set(id, { id, kind: 'platform', type: 'platform', label: p.label, detail: `Account found from ${p.hits.length} ${p.hits.length === 1 ? 'search' : 'searches'}`, shared: p.hits.length > 1, url: p.hits.find((h) => h.url)?.url })
    for (const h of p.hits) addEdge(srcNode[h.source], id)
  }
  const pool = c.entities.filter((e) => !e.targets.length && (!onlyShared || e.sources.length > 1))
  const related = new Set(c.links.filter((l) => l.related).flatMap((l) => [`${l.entity.type}:${l.entity.value}`, `${l.related.type}:${l.related.value}`]))
  pool.sort((a, b) => b.sources.length - a.sources.length || related.has(`${b.type}:${b.value}`) - related.has(`${a.type}:${a.value}`))
  const shown = pool.slice(0, MAX_ENTITIES)
  for (const e of shown) {
    const id = `${e.type}:${e.value}`
    nodes.set(id, { id, kind: 'entity', type: e.type, label: e.display, detail: `In ${e.sources.length} ${e.sources.length === 1 ? 'search' : 'searches'}`, shared: e.sources.length > 1, entity: e })
  }
  for (const e of c.entities) {
    const id = `${e.type}:${e.value}`
    for (const sid of e.sources) if (!e.targets.includes(sid)) addEdge(srcNode[sid], id)
  }
  for (const l of c.links) if (l.related) addEdge(`${l.entity.type}:${l.entity.value}`, `${l.related.type}:${l.related.value}`, true)
  return { nodes: [...nodes.values()], edges, hidden: pool.length - shown.length }
}

/** Small force layout, computed once: repulsion between nodes, springs on the edges, a pull to the centre. */
function layout(nodes, edges) {
  const pos = {}
  const n = nodes.length
  nodes.forEach((node, i) => {
    const angle = (i / Math.max(n, 1)) * Math.PI * 2
    const r = node.kind === 'target' ? 60 : 200
    pos[node.id] = { x: W / 2 + Math.cos(angle) * r, y: H / 2 + Math.sin(angle) * r * 0.7, vx: 0, vy: 0 }
  })
  for (let step = 0; step < 400; step++) {
    const t = 1 - step / 400
    for (let i = 0; i < n; i++) {
      const a = pos[nodes[i].id]
      for (let j = i + 1; j < n; j++) {
        const b = pos[nodes[j].id]
        let dx = a.x - b.x
        let dy = a.y - b.y
        const d2 = Math.max(dx * dx + dy * dy, 25)
        const both = nodes[i].kind === 'target' && nodes[j].kind === 'target'
        const f = (both ? 30000 : 6000) / d2
        const d = Math.sqrt(d2)
        dx /= d
        dy /= d
        a.vx += dx * f
        a.vy += dy * f
        b.vx -= dx * f
        b.vy -= dy * f
      }
    }
    for (const e of edges) {
      const a = pos[e.a]
      const b = pos[e.b]
      const dx = b.x - a.x
      const dy = b.y - a.y
      const d = Math.sqrt(dx * dx + dy * dy) || 1
      const f = (d - 110) * 0.04
      a.vx += (dx / d) * f
      a.vy += (dy / d) * f
      b.vx -= (dx / d) * f
      b.vy -= (dy / d) * f
    }
    for (const node of nodes) {
      const p = pos[node.id]
      const pull = node.kind === 'target' ? 0.03 : 0.012
      p.vx += (W / 2 - p.x) * pull
      p.vy += (H / 2 - p.y) * pull * 1.6
      p.x += Math.max(-20, Math.min(20, p.vx * t))
      p.y += Math.max(-20, Math.min(20, p.vy * t))
      p.vx *= 0.5
      p.vy *= 0.5
    }
  }
  // Stretch the result to fill the drawing area, leaving room for the labels
  const xs = nodes.map((nd) => pos[nd.id].x)
  const ys = nodes.map((nd) => pos[nd.id].y)
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const mx = 90
  const my = 34
  for (const nd of nodes) {
    const p = pos[nd.id]
    p.x = x1 > x0 ? mx + ((p.x - x0) / (x1 - x0)) * (W - 2 * mx) : W / 2
    p.y = y1 > y0 ? my + ((p.y - y0) / (y1 - y0)) * (H - 2 * my - 14) : H / 2
  }
  return pos
}

function shorten(s, n = 22) {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s
}

/** Network graph of the analysis: searches, accounts and entities, and how they connect. */
export default function EntityGraph({ analysis, onPivot, searchable }) {
  const [onlyShared, setOnlyShared] = useState(false)
  const [hover, setHover] = useState(null)
  const [selected, setSelected] = useState(null)
  const { nodes, edges, hidden } = useMemo(() => buildGraph(analysis, onlyShared), [analysis, onlyShared])
  const auto = useMemo(() => layout(nodes, edges), [nodes, edges])
  // Positions moved by hand and the view (pan and zoom): both start again when the graph changes
  const [moved, setMoved] = useState({})
  const [view, setView] = useState({ x: 0, y: 0, k: 1 })
  const [dragging, setDragging] = useState(null)
  const svgRef = useRef(null)
  const drag = useRef(null)
  const viewRef = useRef(view)
  viewRef.current = view
  useEffect(() => {
    setMoved({})
    setView({ x: 0, y: 0, k: 1 })
  }, [auto])
  const pos = useMemo(() => ({ ...auto, ...moved }), [auto, moved])

  // Point of the drawing (viewBox units) under the mouse
  const svgPoint = (ev) => {
    const svg = svgRef.current
    const m = svg.getScreenCTM()
    if (!m) return { x: 0, y: 0 }
    const pt = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(m.inverse())
    return { x: pt.x, y: pt.y }
  }
  const zoomAt = (cx, cy, factor) =>
    setView((v) => {
      const k = Math.max(0.4, Math.min(4, v.k * factor))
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

  const onPointerDown = (ev, nodeId) => {
    if (ev.button !== 0) return
    ev.stopPropagation()
    const p = svgPoint(ev)
    const v = viewRef.current
    if (nodeId) {
      const np = pos[nodeId]
      drag.current = { kind: 'node', id: nodeId, ox: (p.x - v.x) / v.k - np.x, oy: (p.y - v.y) / v.k - np.y, sx: p.x, sy: p.y, moved: false }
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
    if (d.kind === 'node') setSelected((cur) => (cur === d.id ? null : d.id))
    else setSelected(null)
  }

  if (nodes.length < 2) {
    return <p className="text-[14px] text-ink-3">The graph appears once the searches in this analysis have results.</p>
  }

  const focus = hover || selected
  const near = new Set(focus ? [focus, ...edges.flatMap((e) => (e.a === focus ? [e.b] : e.b === focus ? [e.a] : []))] : [])
  const sel = nodes.find((n) => n.id === selected)

  return (
    <div className="rounded-ctl border border-line bg-surface">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-line px-3 py-2 text-[12.5px] text-ink-2">
        <Legend color={COLOR.target} label="Searched" />
        <Legend color={COLOR.platform} label="Account" />
        <Legend color={COLOR.entity} label="Found in the results" />
        <Legend color={COLOR.shared} label="In common" ring />
        <span className="ml-auto inline-flex items-center gap-1">
          <button type="button" className="btn px-2 py-0.5 text-[13px]" onClick={() => zoomAt(W / 2, H / 2, 1.25)} aria-label="Zoom in">+</button>
          <button type="button" className="btn px-2 py-0.5 text-[13px]" onClick={() => zoomAt(W / 2, H / 2, 0.8)} aria-label="Zoom out">−</button>
          <button
            type="button"
            className="btn px-2 py-0.5 text-[12.5px]"
            onClick={() => {
              setMoved({})
              setView({ x: 0, y: 0, k: 1 })
            }}
            title="Put the nodes and the view back as they were"
          >
            Reset
          </button>
        </span>
        <label className="flex cursor-pointer items-center gap-1.5">
          <input type="checkbox" checked={onlyShared} onChange={(e) => setOnlyShared(e.target.checked)} className="accent-[#4ee6a1]" />
          Only entities in common
        </label>
      </div>
      <svg
        ref={svgRef}
        viewBox={`0 0 ${W} ${H}`}
        className={`block h-auto w-full touch-none select-none ${dragging ? 'cursor-grabbing' : 'cursor-grab'}`}
        role="img"
        aria-label="Graph of the entities and their links"
        onPointerDown={(ev) => onPointerDown(ev, null)}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        <defs>
          {/* Chequered background: it moves and zooms with the graph */}
          <pattern id="graph-checks" width="40" height="40" patternUnits="userSpaceOnUse" patternTransform={`translate(${view.x},${view.y}) scale(${view.k})`}>
            <rect width="40" height="40" fill="#111a1e" />
            <rect width="20" height="20" fill="#152227" />
            <rect x="20" y="20" width="20" height="20" fill="#152227" />
          </pattern>
        </defs>
        <rect width={W} height={H} fill="url(#graph-checks)" />
        <g transform={`translate(${view.x},${view.y}) scale(${view.k})`}>
        {edges.map((e, i) => {
          const a = pos[e.a]
          const b = pos[e.b]
          const lit = focus && (e.a === focus || e.b === focus)
          return (
            <line
              key={i}
              x1={a.x}
              y1={a.y}
              x2={b.x}
              y2={b.y}
              stroke={lit ? '#d8e6e3' : '#2c434b'}
              strokeWidth={lit ? 1.6 : 1}
              strokeDasharray={e.dashed ? '4 4' : undefined}
              opacity={focus && !lit ? 0.35 : 1}
            />
          )
        })}
        {nodes.map((n) => {
          const p = pos[n.id]
          const r = n.kind === 'target' ? 13 : n.kind === 'platform' ? 8 : 6
          const fill = COLOR[n.kind]
          const dim = focus && !near.has(n.id)
          return (
            <g
              key={n.id}
              transform={`translate(${p.x},${p.y})`}
              opacity={dim ? 0.25 : 1}
              className={dragging ? 'cursor-grabbing' : 'cursor-pointer'}
              onMouseEnter={() => !drag.current && setHover(n.id)}
              onMouseLeave={() => setHover(null)}
              onPointerDown={(ev) => onPointerDown(ev, n.id)}
            >
              {n.shared && <circle r={r + 4} fill="none" stroke={COLOR.shared} strokeWidth={1.6} />}
              <circle r={r} fill={fill} fillOpacity={n.kind === 'target' ? 1 : 0.9} stroke="#0c1215" strokeWidth={2} />
              <text
                y={r + 13}
                textAnchor="middle"
                fontSize={n.kind === 'target' ? 13 : 11}
                fontFamily="IBM Plex Mono, monospace"
                fill={n.kind === 'target' ? '#d8e6e3' : '#9bb1ad'}
                fontWeight={n.kind === 'target' ? 600 : 400}
                paintOrder="stroke"
                stroke="#111a1e"
                strokeWidth={3.5}
              >
                {shorten(n.label, n.kind === 'target' ? 30 : 22)}
              </text>
              <title>{`${KIND_LABEL[n.type] || n.type}: ${n.label}`}</title>
            </g>
          )
        })}
        </g>
      </svg>
      <div className="flex min-h-11 flex-wrap items-center gap-3 border-t border-line px-3 py-2 text-[13px]">
        {sel ? (
          <>
            <Icon name={ENTITY_ICON[sel.type] || 'search'} size={15} className="text-ink-2" />
            <span className="font-mono">{sel.label}</span>
            <span className="text-ink-3">
              {KIND_LABEL[sel.type] || sel.type} · {sel.detail}
            </span>
            {sel.url && /^https?:\/\//.test(sel.url) && (
              <a href={sel.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-link hover:underline">
                Open <Icon name="external" size={12} />
              </a>
            )}
            {sel.entity && searchable.has(sel.type) && (
              <button type="button" className="btn ml-auto px-2 py-1 text-[12.5px]" onClick={() => onPivot(sel.type, sel.label)}>
                <Icon name="search" size={13} />
                Search this
              </button>
            )}
          </>
        ) : (
          <span className="text-ink-3">
            Click a node to see what it is. Drag the nodes or the background to move them, use the wheel to zoom.{hidden > 0 && ` ${hidden} less relevant ${hidden === 1 ? 'entity is' : 'entities are'} not drawn: see the full list below.`}
          </span>
        )}
      </div>
    </div>
  )
}

function Legend({ color, label, ring }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <svg width="12" height="12" aria-hidden="true">
        {ring ? <circle cx="6" cy="6" r="4.5" fill="none" stroke={color} strokeWidth="1.6" /> : <circle cx="6" cy="6" r="5" fill={color} />}
      </svg>
      {label}
    </span>
  )
}
