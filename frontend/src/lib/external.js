// External OSINT sites and services that are not integrated in the hub: they run on their own site
// or as a desktop program, so the hub only links them. They show up as cards on the #/external page and in
// the tool search of the sidebar. To add one, add an entry to EXTERNAL (and a group if none fits).
//   id:      short name, used in the address (#/external/ID)
//   name:    the name shown
//   url:     the address of the site
//   group:   one of the ids of EXTERNAL_GROUPS (shown on top of the card)
//   kind:    what it is: website, desktop program...
//   access:  free, account, paid...
//   description: what it does and what it is for, in one or two short sentences
export const EXTERNAL_GROUPS = [
  {
    id: 'faces',
    label: 'Faces and images',
    icon: 'user',
  },
  {
    id: 'graph',
    label: 'Link analysis',
    icon: 'network',
  },
]

export const EXTERNAL = [
  {
    id: 'facecheck',
    name: 'FaceCheck.ID',
    url: 'https://facecheck.id/',
    group: 'faces',
    kind: 'Website',
    access: 'Free preview',
    description: 'Face search: upload a photo of a person and find the same face on social networks, news sites and scam lists.',
  },
  {
    id: 'maltego',
    name: 'Maltego',
    url: 'https://www.maltego.com/',
    group: 'graph',
    kind: 'Desktop program',
    access: 'Free edition',
    description: 'Graph tool for investigations: people, emails, domains and accounts as nodes, expanded with data sources.',
  },
]

export const EXTERNAL_IDS = EXTERNAL.map((s) => s.id)
