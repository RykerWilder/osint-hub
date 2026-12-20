import { useEffect } from 'react'
import Icon from './Icon.jsx'
import { CATEGORIES, TYPE_ICON } from '../lib/types.js'
import { WIKI } from '../lib/wiki.js'

const LABEL = Object.fromEntries(CATEGORIES.map((c) => [c.id, c.label]))

const SECTIONS = [
  ['what', 'What it does'],
  ['finds', 'What you get'],
  ['when', 'When to use it'],
  ['notes', 'Good to know'],
]

/** One tool of the wiki: what it does, what it finds, when to use it and its limits. */
function ToolEntry({ tool }) {
  const text = WIKI[tool.id]
  return (
    <article id={`tool-${tool.id}`} className="scroll-mt-6 rounded-ctl border border-line bg-surface p-4 sm:p-5">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <h4 className="text-[17px] font-semibold">{tool.name}</h4>
        <span className="flex flex-wrap gap-1.5">
          {tool.accepts.map((t) => (
            <a
              key={t}
              href={`#/c/${t}`}
              className="inline-flex items-center gap-1 rounded-[2px] border border-line-strong px-1.5 text-[12px] text-ink-2 transition-colors hover:border-ink-3 hover:text-ink"
              title={`Open the ${LABEL[t] || t} category`}
            >
              <Icon name={TYPE_ICON[t] || 'search'} size={11} className="shrink-0" />
              {LABEL[t] || t}
            </a>
          ))}
        </span>
        {!tool.available && <span className="rounded-[2px] border border-line-strong px-1.5 text-[12px] text-ink-3">Not installed</span>}
        {tool.homepage && (
          <a href={tool.homepage} target="_blank" rel="noreferrer" className="ml-auto inline-flex items-center gap-1 text-[13px] text-ink-3 transition-colors hover:text-signal">
            Project page <Icon name="external" size={13} />
          </a>
        )}
      </header>
      {text ? (
        <dl className="mt-3 grid gap-3 sm:grid-cols-[150px_1fr] sm:gap-x-4">
          {SECTIONS.filter(([key]) => text[key]).map(([key, title]) => (
            <div key={key} className="contents">
              <dt className="text-[13px] font-medium uppercase tracking-wide text-ink-3 sm:pt-px">{title}</dt>
              <dd className="max-w-[72ch] text-[14.5px] leading-relaxed text-ink-2">{text[key]}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="mt-3 max-w-[72ch] text-[14.5px] leading-relaxed text-ink-2">{tool.description}</p>
      )}
    </article>
  )
}

/** The tool wiki: every integrated tool, grouped by the category it belongs to. */
export default function WikiPage({ tools, toolId }) {
  const list = tools || []
  // A tool that accepts more types (e.g. username and email) is listed under the first one
  const groups = CATEGORIES.map((c) => ({ ...c, tools: list.filter((t) => t.accepts[0] === c.id) })).filter((g) => g.tools.length)

  // #/wiki/TOOL opens the page at that tool, #/wiki at the top
  useEffect(() => {
    const el = toolId && document.getElementById(`tool-${toolId}`)
    if (el) el.scrollIntoView({ block: 'start' })
    else document.getElementById('wiki-top')?.scrollIntoView({ block: 'start' })
  }, [toolId])

  return (
    <div id="wiki-top" className="mx-auto w-full max-w-[1000px] px-4 pb-16 pt-[clamp(1.5rem,7vh,4.5rem)] sm:px-6">
      <a href="#/" className="inline-flex items-center gap-1 text-[13px] text-ink-3 transition-colors hover:text-ink">
        <Icon name="chevronRight" size={13} className="rotate-180" /> Home
      </a>
      <h2 className="mt-3 text-[28px] font-semibold leading-tight tracking-tight sm:text-[32px]">Tool wiki</h2>
      <p className="mt-2 max-w-[66ch] text-[15px] text-ink-2">
        The {list.length} tools integrated in this hub, grouped by the kind of data they take. Click a category to run its tools.
      </p>

      <nav className="mt-6 rounded-ctl border border-line bg-raised p-4" aria-label="Tools">
        <ul className="grid gap-x-6 gap-y-3 sm:grid-cols-2 md:grid-cols-3">
          {groups.map((g) => (
            <li key={g.id}>
              <span className="flex items-center gap-1.5 text-[13px] font-medium text-ink-3">
                <Icon name={TYPE_ICON[g.id]} size={13} /> {g.label}
              </span>
              <span className="mt-1 flex flex-wrap gap-x-3 gap-y-1">
                {g.tools.map((t) => (
                  <a key={t.id} href={`#/wiki/${t.id}`} className="text-[14px] text-ink-2 transition-colors hover:text-signal">
                    {t.name}
                  </a>
                ))}
              </span>
            </li>
          ))}
        </ul>
      </nav>

      {groups.map((g) => (
        <section key={g.id} className="mt-9">
          <h3 className="flex items-center gap-2 text-[18px] font-semibold">
            <Icon name={TYPE_ICON[g.id]} size={17} className="text-signal" /> {g.label}
          </h3>
          <p className="mt-1 max-w-[72ch] text-[14px] text-ink-3">{g.blurb}</p>
          <div className="mt-3 grid gap-3">
            {g.tools.map((t) => (
              <ToolEntry key={t.id} tool={t} />
            ))}
          </div>
        </section>
      ))}
    </div>
  )
}
