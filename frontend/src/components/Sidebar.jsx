import Icon from './Icon.jsx'
import Logo from './Logo.jsx'
import HistoryMenu from './HistoryMenu.jsx'
import { CATEGORIES, TYPE_ICON } from '../lib/types.js'

/**
 * Main navigation: one entry per category (Accounts, Email, Phone...), each one leads to the page
 * with its tools. On desktop it is a column on the left; on narrow screens it becomes a bar on top
 * with the categories in a row that scrolls sideways.
 */
export default function Sidebar({ name, tools, category, activeId, ...history }) {
  const countFor = (id) => (tools || []).filter((t) => t.accepts.includes(id)).length

  return (
    <aside className="shrink-0 border-b border-line bg-base lg:flex lg:w-[232px] lg:flex-col lg:border-b-0 lg:border-r">
      <div className="flex h-12 items-center justify-between gap-3 px-4 lg:h-14 lg:px-5">
        <h1 className="m-0">
          <a href="#/" className="flex items-center gap-2.5" title="Back to the start">
            <Logo />
            <span className="whitespace-nowrap font-mono text-[15px] font-semibold tracking-tight">{name || 'osint-hub'}</span>
          </a>
        </h1>
        <div className="lg:hidden">
          <HistoryMenu activeId={activeId} {...history} />
        </div>
      </div>

      <nav aria-label="Categories" className="px-2 pb-2 lg:flex-1 lg:overflow-y-auto lg:px-3 lg:pt-2">
        <p className="mb-1 hidden px-3 text-[12px] font-medium uppercase tracking-[0.08em] text-ink-3 lg:block">Categories</p>
        <ul className="flex gap-1 overflow-x-auto lg:flex-col lg:overflow-visible">
          {CATEGORIES.map((c) => {
            const n = countFor(c.id)
            return (
              <li key={c.id} className="shrink-0">
                <a
                  href={`#/c/${c.id}`}
                  className="navitem lg:w-full"
                  aria-current={c.id === category ? 'page' : undefined}
                  title={`${c.label}: ${n} ${n === 1 ? 'tool' : 'tools'}`}
                >
                  <Icon name={TYPE_ICON[c.id]} size={16} className="shrink-0" />
                  <span className="min-w-0 flex-1 truncate">{c.label}</span>
                  {tools && <span className="count">{n}</span>}
                </a>
              </li>
            )
          })}
        </ul>
      </nav>

      <div className="hidden border-t border-line p-3 lg:block">
        <HistoryMenu activeId={activeId} {...history} wide />
      </div>
    </aside>
  )
}
