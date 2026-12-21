import { useEffect } from 'react'
import Icon from './Icon.jsx'
import { EXTERNAL, EXTERNAL_GROUPS } from '../lib/external.js'

const GROUP = Object.fromEntries(EXTERNAL_GROUPS.map((g) => [g.id, g]))

const hostOf = (url) => {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

/** One external site as a small card: what it works on, name, address, a short description and its tags. The whole card opens the site. */
function SiteCard({ site, group, selected }) {
  return (
    <a
      id={`site-${site.id}`}
      href={site.url}
      target="_blank"
      rel="noopener noreferrer"
      title={`Open ${site.url} in a new tab`}
      className={`group flex scroll-mt-6 flex-col rounded-ctl border bg-surface p-3.5 transition-colors hover:border-signal ${selected ? 'border-signal' : 'border-line'}`}
    >
      {group && (
        <span className="mb-1.5 flex items-center gap-1.5 text-[12px] font-medium text-signal">
          <Icon name={group.icon} size={12} /> {group.label}
        </span>
      )}
      <span className="flex items-center gap-2">
        <span className="min-w-0 flex-1 truncate text-[15.5px] font-semibold">{site.name}</span>
        <Icon name="external" size={14} className="shrink-0 text-ink-3 transition-colors group-hover:text-signal" />
      </span>
      <span className="truncate font-mono text-[12px] text-ink-3">{hostOf(site.url)}</span>
      <span className="mt-2 line-clamp-3 flex-1 text-[13.5px] leading-snug text-ink-2">{site.description}</span>
      <span className="mt-3 flex flex-wrap gap-1.5">
        {[site.kind, site.access].filter(Boolean).map((tag) => (
          <span key={tag} className="rounded-[2px] border border-line-strong px-1.5 text-[11.5px] text-ink-3">
            {tag}
          </span>
        ))}
      </span>
    </a>
  )
}

/** External OSINT sites and services that are not integrated in the hub, as a grid of small cards. */
export default function ExternalPage({ siteId }) {
  // #/external/SITE opens the page at that site, #/external at the top
  useEffect(() => {
    const el = siteId && document.getElementById(`site-${siteId}`)
    if (el) el.scrollIntoView({ block: 'center' })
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

      <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {EXTERNAL.map((s) => (
          <SiteCard key={s.id} site={s} group={GROUP[s.group]} selected={s.id === siteId} />
        ))}
      </div>
    </div>
  )
}
