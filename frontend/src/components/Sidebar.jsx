import Icon from './Icon.jsx'
import Logo from './Logo.jsx'
import HistoryMenu from './HistoryMenu.jsx'
import ToolSearch from './ToolSearch.jsx'
import { CATEGORIES, TYPE_ICON } from '../lib/types.js'

/**
 * Main navigation: one entry per category (Accounts, Email, Phone...), each one leads to the page
 * with its tools. On desktop it is a column on the left; on narrow screens it becomes a bar on top
 * with the categories in a row that scrolls sideways. The search box on top finds a tool by name
 * and opens its category.
 */
export default function Sidebar({ name, tools, page, category, analyses = [], analysisId, activeId, runningTypes, ...history }) {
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

      <div className="px-2 pb-2 lg:px-3 lg:pb-0">
        <ToolSearch tools={tools} />
      </div>

      <nav aria-label="Categories" className="px-2 pb-2 lg:flex-1 lg:overflow-y-auto lg:px-3 lg:pt-2">
        <ul className="flex gap-1 overflow-x-auto lg:flex-col lg:overflow-visible">
          <li className="shrink-0">
            <a href="#/" className="navitem lg:w-full" aria-current={page === 'home' ? 'page' : undefined}>
              <Icon name="home" size={16} className="shrink-0" />
              <span className="min-w-0 flex-1 truncate">Home</span>
            </a>
          </li>
          <li className="shrink-0">
            <a href="#/external" className="navitem lg:w-full" aria-current={page === 'external' ? 'page' : undefined}>
              <Icon name="compass" size={16} className="shrink-0" />
              <span className="min-w-0 flex-1 truncate">External sites</span>
            </a>
          </li>
          <li className="shrink-0 lg:hidden">
            <a href="#/analysis/new" className="navitem" aria-current={page === 'analysis-new' || page === 'analysis' ? 'page' : undefined}>
              <Icon name="layers" size={16} className="shrink-0" />
              Analyses
            </a>
          </li>
          <li aria-hidden="true" className="hidden px-3 pb-1 pt-4 text-[12px] font-medium uppercase tracking-[0.08em] text-ink-3 lg:block">
            Categories
          </li>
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
                  {runningTypes?.has(c.id) && (
                    <span className="relative flex h-2 w-2 shrink-0" title="A search is running">
                      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-amber opacity-60" />
                      <span className="relative inline-flex h-2 w-2 rounded-full bg-amber" />
                    </span>
                  )}
                  {tools && <span className="count">{n}</span>}
                </a>
              </li>
            )
          })}
        </ul>

        <div className="hidden lg:block">
          <p className="flex items-center justify-between px-3 pb-1 pt-5 text-[12px] font-medium uppercase tracking-[0.08em] text-ink-3">
            Analyses
          </p>
          <ul className="flex flex-col gap-1">
            <li>
              <a href="#/analysis/new" className="navitem w-full text-signal" aria-current={page === 'analysis-new' ? 'page' : undefined}>
                <Icon name="plus" size={16} className="shrink-0" />
                New analysis
              </a>
            </li>
            {analyses.slice(0, 12).map((a) => (
              <li key={a.id}>
                <a href={`#/analysis/${a.id}`} className="navitem w-full" aria-current={page === 'analysis' && analysisId === a.id ? 'page' : undefined} title={a.name}>
                  <Icon name="layers" size={16} className="shrink-0" />
                  <span className="min-w-0 flex-1 truncate">{a.name}</span>
                  <span className="count">{a.sources.length}</span>
                </a>
              </li>
            ))}
            {analyses.length > 12 && (
              <li>
                <a href="#/" className="navitem w-full text-[13px]">
                  All {analyses.length} analyses
                </a>
              </li>
            )}
          </ul>
        </div>
      </nav>

      <div className="hidden border-t border-line p-3 lg:block">
        <HistoryMenu activeId={activeId} {...history} wide />
      </div>
    </aside>
  )
}
