// External OSINT sites and services that are not integrated in the hub: they run on their own site
// or as a desktop program, so the hub only links them. They show up on the #/external page and in
// the tool search of the sidebar. To add one, add an entry to EXTERNAL (and a group if none fits).
//   id:      short name, used in the address (#/external/ID)
//   name:    the name shown
//   url:     the address of the site
//   group:   one of the ids of EXTERNAL_GROUPS
//   kind:    what it is: website, desktop program...
//   access:  free, account, paid...
//   what:    what it does, in plain words
//   when:    when it is worth using it
//   notes:   limits and things to know
export const EXTERNAL_GROUPS = [
  {
    id: 'faces',
    label: 'Faces and images',
    icon: 'user',
    blurb: 'Start from a photo of a person and find where else the same face or picture appears online.',
  },
  {
    id: 'graph',
    label: 'Link analysis',
    icon: 'network',
    blurb: 'Put people, accounts, domains and addresses on a graph and query data sources from it.',
  },
]

export const EXTERNAL = [
  {
    id: 'facecheck',
    name: 'FaceCheck.ID',
    url: 'https://facecheck.id/',
    group: 'faces',
    kind: 'Website',
    access: 'Free preview, paid credits',
    what: 'Face search engine: upload a photo of a person and it finds pictures of the same face on social networks, news sites, blogs, videos and sites that list scammers or wanted people.',
    when: 'When you have a photo of the person (a profile picture found with the other tools, a picture from a dating profile) and want to know who it really is, or whether the photo is stolen from someone else.',
    notes: 'Use a clear photo with only one face. The free search shows the matches with the links hidden: opening them costs credits. Matches are similar faces, not proof: check every result by hand. Uploading the face of a private person may be restricted by privacy law where you work.',
  },
  {
    id: 'maltego',
    name: 'Maltego',
    url: 'https://www.maltego.com/',
    group: 'graph',
    kind: 'Desktop program (Windows, macOS, Linux)',
    access: 'Free Community Edition, paid plans',
    what: 'Graph tool for investigations: every person, email, domain, phone number or account is a node, and "transforms" query public sources and data providers to add the nodes tied to it.',
    when: 'For large investigations, when the analysis of the hub is not enough and you want to bring in commercial data sources or share the graph with others. The exports of an analysis (GraphML, CSV for nodes and edges) can be used as a starting point.',
    notes: 'The free Community Edition needs an account and is for non-commercial use, with limited results per transform and fewer data sources. Most providers in its Transform Hub need their own subscription or API key.',
  },
]

export const EXTERNAL_IDS = EXTERNAL.map((s) => s.id)
