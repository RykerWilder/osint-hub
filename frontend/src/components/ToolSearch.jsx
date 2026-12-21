import { useId, useMemo, useRef, useState } from 'react'
import Icon from './Icon.jsx'
import { CATEGORIES, TYPE_ICON } from '../lib/types.js'
import { EXTERNAL } from '../lib/external.js'

const LABEL = Object.fromEntries(CATEGORIES.map((c) => [c.id, c.label]))
const norm = (s) => (s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')

/**
 * Finds a tool by name and opens the category it belongs to (e.g. "holehe" -> Email).
 * A tool that takes more kinds of data (Blackbird: username and email) gives one result per category.
 * Names that start with the text come first, then names that contain it, then the category, then a word
 * of the description (from 3 letters on, so a single letter does not list every tool).
 * The external sites (FaceCheck.ID, Maltego...) are found by name too and open the External sites page.
 */
export function searchTools(tools, query) {
  const q = norm(query.trim())
  if (!q) return []
  const scored = []
  for (const t of tools || []) {
    const name = norm(t.name)
    const id = norm(t.id)
    let score
    if (name.startsWith(q) || id.startsWith(q)) score = 0
    else if (name.includes(q) || id.includes(q)) score = 1
    else if (t.accepts.some((a) => norm(LABEL[a]).startsWith(q))) score = 2
    else if (q.length >= 3 && norm(t.description).split(/[^a-z0-9]+/).some((w) => w.startsWith(q))) score = 3
    else continue
    for (const a of t.accepts) if (LABEL[a]) scored.push({ key: `${t.id}:${a}`, tool: t, category: a, score })
  }
  for (const s of EXTERNAL) {
    const name = norm(s.name)
    const id = norm(s.id)
    let score
    if (name.startsWith(q) || id.startsWith(q)) score = 0
    else if (name.includes(q) || id.includes(q)) score = 1
    else if (q.length >= 3 && norm(s.description).split(/[^a-z0-9]+/).some((w) => w.startsWith(q))) score = 3
    else continue
    scored.push({ key: `external:${s.id}`, tool: s, external: true, score })
  }
  return scored.sort((x, y) => x.score - y.score).slice(0, 8)
}

export default function ToolSearch({ tools }) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const input = useRef(null)
  const listId = useId()
  const results = useMemo(() => searchTools(tools, query), [tools, query])
  const shown = open && query.trim() !== ''

  const go = (r) => {
    window.location.hash = r.external ? `#/external/${r.tool.id}` : `#/c/${r.category}`
    setQuery('')
    setOpen(false)
    input.current?.blur()
  }

  const onKeyDown = (e) => {
    if (e.key === 'ArrowDown' && results.length) {
      e.preventDefault()
      setOpen(true)
      setActive((i) => (i + 1) % results.length)
    } else if (e.key === 'ArrowUp' && results.length) {
      e.preventDefault()
      setActive((i) => (i - 1 + results.length) % results.length)
    } else if (e.key === 'Enter' && results[active]) {
      e.preventDefault()
      go(results[active])
    } else if (e.key === 'Escape') {
      setQuery('')
      setOpen(false)
    }
  }

  return (
    <div className="relative">
      <label className="flex items-center gap-2 rounded-ctl border border-line bg-surface px-2.5 py-1.5 transition-colors focus-within:border-signal/70">
        <Icon name="search" size={15} className="shrink-0 text-ink-3" />
        <span className="sr-only">Search a tool</span>
        <input
          ref={input}
          type="search"
          value={query}
          placeholder="Search a tool…"
          autoComplete="off"
          spellCheck={false}
          role="combobox"
          aria-expanded={shown}
          aria-controls={listId}
          aria-activedescendant={shown && results[active] ? `${listId}-${active}` : undefined}
          onChange={(e) => {
            setQuery(e.target.value)
            setActive(0)
            setOpen(true)
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setOpen(false)}
          onKeyDown={onKeyDown}
          className="min-w-0 flex-1 bg-transparent text-[14px] text-ink outline-none [&::-webkit-search-cancel-button]:hidden"
        />
      </label>
      {shown && (
        <ul id={listId} role="listbox" className="absolute inset-x-0 top-full z-50 mt-1 overflow-hidden rounded-ctl border border-line-strong bg-raised py-1 shadow-lg">
          {results.length === 0 ? (
            <li className="px-3 py-2 text-[13px] text-ink-3">No tool matches.</li>
          ) : (
            results.map((r, i) => (
              <li
                key={r.key}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === active}
                // mousedown, so the choice happens before the input loses focus and the list closes
                onMouseDown={(e) => {
                  e.preventDefault()
                  go(r)
                }}
                onMouseEnter={() => setActive(i)}
                className={`flex cursor-pointer items-center gap-2 px-3 py-1.5 text-[14px] ${i === active ? 'bg-surface text-ink' : 'text-ink-2'}`}
              >
                <span className="min-w-0 flex-1 truncate">{r.tool.name}</span>
                <span className="inline-flex shrink-0 items-center gap-1 text-[12px] text-ink-3">
                  <Icon name={r.external ? 'compass' : TYPE_ICON[r.category] || 'search'} size={12} />
                  {r.external ? 'External site' : LABEL[r.category]}
                </span>
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  )
}
