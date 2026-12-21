// Icon of every data type
export const TYPE_ICON = {
  username: 'user',
  email: 'mail',
  phone: 'phone',
  domain: 'globe',
  ip: 'network',
  file: 'file',
  repo: 'key',
}

export const DEFAULT_TYPES = [
  { id: 'username', label: 'Username', placeholder: 'e.g. john.doe' },
  { id: 'email', label: 'Email', placeholder: 'name@example.com' },
  { id: 'phone', label: 'Phone', placeholder: '+1 202 555 0143' },
  { id: 'domain', label: 'Domain', placeholder: 'example.com' },
  { id: 'ip', label: 'IP', placeholder: '8.8.8.8' },
  { id: 'file', label: 'File', placeholder: 'Drop a file here' },
  { id: 'repo', label: 'Repository', placeholder: 'github.com/owner/repo' },
]

// Guess the type from the typed text (the user can always change it by hand).
// "file" is never guessed: it is chosen by hand or by dropping a file on the page.
export function detectType(raw) {
  const s = (raw || '').trim()
  if (!s) return null
  // Git repositories: an SSH clone address, a .git URL or a page on a code hosting site
  if (/^git@[^\s:]+:\S+$/.test(s) || /^(https?:\/\/)?[^\s/]+\/\S+\.git\/?$/i.test(s)) return 'repo'
  if (/^(https?:\/\/)?(www\.)?(github\.com|gitlab\.com|bitbucket\.org|codeberg\.org)\/[\w.-]+/i.test(s)) return 'repo'
  // A link to an Instagram profile is a username (the server keeps only the name)
  if (/^(https?:\/\/)?(www\.|m\.)?instagram\.com\/@?[\w.]{1,30}\/?([?#].*)?$/i.test(s) && !/instagram\.com\/(p|reel|reels|explore|stories)\//i.test(s)) return 'username'
  if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s)) return 'email'
  if (/^\d{1,3}(\.\d{1,3}){3}$/.test(s)) return 'ip'
  if (s.split(':').length > 2 && /^[0-9a-f:]+$/i.test(s)) return 'ip'
  if (/^\+?[\d\s().-]{6,}$/.test(s) && s.replace(/\D/g, '').length >= 6) return 'phone'
  if (/^(https?:\/\/)?([a-z0-9-]+\.)+[a-z]{2,}(\/\S*)?$/i.test(s)) return 'domain'
  return 'username'
}

// Sidebar categories: one per data type, in this order. Each category page holds the tools that
// accept its type (taken from the backend's `accepts`), so a new tool shows up in the right place by itself.
export const CATEGORIES = [
  { id: 'username', label: 'Accounts', blurb: 'Find the accounts tied to a username across thousands of sites, and read its Instagram profile and the contacts tied to it.' },
  { id: 'email', label: 'Email', blurb: 'Find where an email address is registered and what is public about it.' },
  { id: 'phone', label: 'Phone', blurb: 'Country, carrier and the services where a phone number is registered.' },
  { id: 'domain', label: 'Domain', blurb: 'Subdomains, DNS records, registration data, and what the website exposes: emails, social profiles, files and keys.' },
  { id: 'ip', label: 'IP address', blurb: 'Approximate location, network owner and reverse DNS of an IP address.' },
  { id: 'file', label: 'File', blurb: 'Metadata, hashes and the real format of a file. The file is deleted after the analysis.' },
  { id: 'repo', label: 'Repository', blurb: 'Secrets and credentials exposed in a Git repository, or in all the public repositories of a GitHub organization or user.' },
]
export const CATEGORY_IDS = CATEGORIES.map((c) => c.id)
export const DEFAULT_CATEGORY = CATEGORIES[0].id
