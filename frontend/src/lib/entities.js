import { TYPE_ICON } from './types.js'

// Entity types of an analysis: label, icon and colour. The colour is never alone: the graph also
// draws the type icon inside every node and the label next to it.
export const ENTITY_ICON = { ...TYPE_ICON, name: 'idcard', ip: 'network', platform: 'user' }
export const ENTITY_LABEL = { email: 'Email', phone: 'Phone', username: 'Username', name: 'Name', domain: 'Domain', ip: 'IP', platform: 'Account', file: 'File', repo: 'Repository' }
export const ENTITY_TYPES = ['email', 'phone', 'username', 'name', 'domain', 'ip']
// Categorical palette checked for the dark surface (lightness band, chroma, contrast >= 3:1)
export const ENTITY_COLOR = {
  email: '#338ced',
  phone: '#e76624',
  username: '#00a888',
  name: '#e24d8b',
  domain: '#9887ef',
  ip: '#d28e05',
  platform: '#7b9395',
  file: '#7b9395',
  repo: '#7b9395',
}
export const SEARCHABLE = new Set(['email', 'phone', 'username', 'domain'])

export const STRENGTH = {
  strong: { label: 'Strong', cls: 'text-signal border-signal/60' },
  medium: { label: 'Likely', cls: 'text-amber border-amber/60' },
  weak: { label: 'Possible', cls: 'text-ink-2 border-line-strong' },
  ref: { label: 'Source', cls: 'text-ink-3 border-line' },
}
export const CONFIDENCE = {
  high: { label: 'High', cls: 'text-signal' },
  medium: { label: 'Medium', cls: 'text-amber' },
  low: { label: 'Low', cls: 'text-ink-3' },
}
export const RELATION = {
  account: 'Account on',
  found_in: 'Found in the results',
  email_domain: 'Email of the domain',
  email_username: 'Same name before the @',
}
