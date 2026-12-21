import Icon from './Icon.jsx'
import { CATEGORIES, TYPE_ICON } from '../lib/types.js'
import { fmtDate } from '../lib/format.js'

/** Home page: the tool wiki, the external sites, the analyses and the categories to run a search from. */
export default function HomePage({ analyses, tools }) {
  return (
    <div className="mx-auto w-full max-w-[1000px] px-4 pb-16 pt-[clamp(1.5rem,7vh,4.5rem)] sm:px-6">
      <h2 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[32px]">Search, then connect the dots</h2>
      <p className="mt-2 max-w-[66ch] text-[15px] text-ink-2">
        Run searches from the categories on the left. Then group their results in an analysis: the links between emails, phone numbers, usernames, domains and IPs are found automatically.
      </p>

      <a href="#/wiki" className="mt-6 flex items-center gap-4 rounded-ctl border border-line bg-raised p-5 transition-colors hover:border-signal">
        <span className="flex size-12 shrink-0 items-center justify-center rounded-ctl border border-signal/60 text-signal">
          <Icon name="book" size={22} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-[18px] font-semibold">Tool wiki</span>
          <span className="block text-[14px] text-ink-2">What every integrated tool does, what it finds and when to use it.</span>
        </span>
        <Icon name="chevronRight" size={20} className="shrink-0 text-signal" />
      </a>

      <a href="#/external" className="mt-3 flex items-center gap-4 rounded-ctl border border-line bg-raised p-5 transition-colors hover:border-signal">
        <span className="flex size-12 shrink-0 items-center justify-center rounded-ctl border border-signal/60 text-signal">
          <Icon name="compass" size={22} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-[18px] font-semibold">External sites</span>
          <span className="block text-[14px] text-ink-2">OSINT sites and services not integrated in the hub, such as face search and link analysis, with what each one is for.</span>
        </span>
        <Icon name="chevronRight" size={20} className="shrink-0 text-signal" />
      </a>

      <section className="mt-9">
        <h3 className="mb-3 flex items-baseline gap-2 text-[16px] font-semibold">
          Analyses <span className="font-mono text-[13px] font-normal text-ink-3">{analyses.length}</span>
        </h3>
        {analyses.length === 0 ? (
          <p className="text-[14px] text-ink-3">No analysis yet.</p>
        ) : (
          <ul className="grid gap-2 md:grid-cols-2">
            {analyses.map((a) => (
              <li key={a.id}>
                <a href={`#/analysis/${a.id}`} className="block rounded-ctl border border-line bg-surface p-3.5 transition-colors hover:border-ink-3">
                  <span className="flex items-center gap-2 text-[15px] font-medium">
                    <Icon name="layers" size={15} className="shrink-0 text-signal" />
                    <span className="truncate">{a.name}</span>
                  </span>
                  <span className="mt-1 block text-[12.5px] text-ink-3">
                    {a.sources.length} {a.sources.length === 1 ? 'search' : 'searches'}, updated {fmtDate(a.updated_at)}
                  </span>
                  {a.sources.length > 0 && (
                    <span className="mt-2 flex flex-wrap gap-1.5">
                      {a.sources.slice(0, 5).map((s) => (
                        <span key={s.id} className="inline-flex max-w-[200px] items-center gap-1 rounded-[2px] border border-line-strong px-1.5 font-mono text-[12px] text-ink-2">
                          <Icon name={TYPE_ICON[s.type] || 'search'} size={11} className="shrink-0" />
                          <span className="truncate">{s.target}</span>
                        </span>
                      ))}
                      {a.sources.length > 5 && <span className="text-[12px] text-ink-3">+{a.sources.length - 5}</span>}
                    </span>
                  )}
                </a>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="mt-9">
        <h3 className="mb-3 text-[16px] font-semibold">Start a search</h3>
        <ul className="grid grid-cols-2 gap-2 md:grid-cols-3">
          {CATEGORIES.map((c) => {
            const n = (tools || []).filter((t) => t.accepts.includes(c.id)).length
            return (
              <li key={c.id}>
                <a href={`#/c/${c.id}`} className="flex items-center gap-3 rounded-ctl border border-line bg-surface p-3 transition-colors hover:border-ink-3">
                  <Icon name={TYPE_ICON[c.id]} size={18} className="shrink-0 text-ink-2" />
                  <span className="min-w-0 flex-1">
                    <span className="block text-[14.5px] font-medium">{c.label}</span>
                    <span className="block text-[12.5px] text-ink-3">
                      {n} {n === 1 ? 'tool' : 'tools'}
                    </span>
                  </span>
                </a>
              </li>
            )
          })}
        </ul>
      </section>

    </div>
  )
}
