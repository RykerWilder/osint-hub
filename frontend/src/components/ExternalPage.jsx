import { useEffect } from 'react'
import Icon from './Icon.jsx'
import { EXTERNAL, EXTERNAL_GROUPS } from '../lib/external.js'

const SECTIONS = [
  ['what', 'What it does'],
  ['when', 'When to use it'],
  ['notes', 'Good to know'],
]

const hostOf = (url) => {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

/** One external site: what it is, how to access it, when to use it and a link to open it. */
function SiteEntry({ site }) {
  return (
    <article id={`site-${site.id}`} className="scroll-mt-6 rounded-ctl border border-line bg-surface p-4 sm:p-5">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <h4 className="text-[17px] font-semibold">{site.name}</h4>
        <span className="flex flex-wrap gap-1.5">
          {[site.kind, site.access].filter(Boolean).map((tag) => (
            <span key={tag} className="rounded-[2px] border border-line-strong px-1.5 text-[12px] text-ink-2">
              {tag}
            </span>
          ))}
        </span>
        <a
          href={site.url}
          target="_blank"
          rel="noopener noreferrer"
          className="ml-auto inline-flex items-center gap-1.5 rounded-ctl border border-signal/60 px-2.5 py-1 text-[13px] text-signal transition-colors hover:bg-signal/10"
          title={site.url}
        >
          Open {hostOf(site.url)} <Icon name="external" size={13} />
        </a>
      </header>
      <dl className="mt-3 grid gap-3 sm:grid-cols-[150px_1fr] sm:gap-x-4">
        {SECTIONS.filter(([key]) => site[key]).map(([key, title]) => (
          <div key={key} className="contents">
            <dt className="text-[13px] font-medium uppercase tracking-wide text-ink-3 sm:pt-px">{title}</dt>
            <dd className="max-w-[72ch] text-[14.5px] leading-relaxed text-ink-2">{site[key]}</dd>
          </div>
        ))}
      </dl>
    </article>
  )
}

/** External OSINT sites and services that are not integrated in the hub, grouped by what they work on. */
export default function ExternalPage({ siteId }) {
  const groups = EXTERNAL_GROUPS.map((g) => ({ ...g, sites: EXTERNAL.filter((s) => s.group === g.id) })).filter((g) => g.sites.length)

  // #/external/SITE opens the page at that site, #/external at the top
  useEffect(() => {
    const el = siteId && document.getElementById(`site-${siteId}`)
    if (el) el.scrollIntoView({ block: 'start' })
    else document.getElementById('external-top')?.scrollIntoView({ block: 'start' })
  }, [siteId])

  return (
    <div id="external-top" className="mx-auto w-full max-w-[1000px] px-4 pb-16 pt-[clamp(1.5rem,7vh,4.5rem)] sm:px-6">
      <a href="#/" className="inline-flex items-center gap-1 text-[13px] text-ink-3 transition-colors hover:text-ink">
        <Icon name="chevronRight" size={13} className="rotate-180" /> Home
      </a>
      <h2 className="mt-3 text-[28px] font-semibold leading-tight tracking-tight sm:text-[32px]">External sites</h2>
      <p className="mt-2 max-w-[66ch] text-[15px] text-ink-2">
        {EXTERNAL.length} OSINT sites and services that are not integrated in this hub: they open in a new tab, on their own site. Nothing is sent to them from here.
      </p>

      <nav className="mt-6 rounded-ctl border border-line bg-raised p-4" aria-label="External sites">
        <ul className="grid gap-x-6 gap-y-3 sm:grid-cols-2 md:grid-cols-3">
          {groups.map((g) => (
            <li key={g.id}>
              <span className="flex items-center gap-1.5 text-[13px] font-medium text-ink-3">
                <Icon name={g.icon} size={13} /> {g.label}
              </span>
              <span className="mt-1 flex flex-wrap gap-x-3 gap-y-1">
                {g.sites.map((s) => (
                  <a key={s.id} href={`#/external/${s.id}`} className="text-[14px] text-ink-2 transition-colors hover:text-signal">
                    {s.name}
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
            <Icon name={g.icon} size={17} className="text-signal" /> {g.label}
          </h3>
          <p className="mt-1 max-w-[72ch] text-[14px] text-ink-3">{g.blurb}</p>
          <div className="mt-3 grid gap-3">
            {g.sites.map((s) => (
              <SiteEntry key={s.id} site={s} />
            ))}
          </div>
        </section>
      ))}
    </div>
  )
}
