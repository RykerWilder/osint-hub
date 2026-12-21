// Text of the tool wiki, one entry per tool id (the ids of the backend registry).
// A tool without an entry still shows up in the wiki, with the short description sent by the backend.
//   what:  what the tool does, in plain words
//   finds: what shows up in the results
//   when:  when it is worth running it
//   notes: limits and things to know
export const WIKI = {
  maigret: {
    what: 'Looks for accounts with the same username on thousands of sites (social networks, forums, shops, developer platforms) and, where a profile is found, reads the public data shown on it.',
    finds: 'The list of profiles found, each with its link, and the details read from the page: full name, location, bio, other linked usernames or websites.',
    when: 'The first step with a username: it shows where the person is active and often gives new names, emails or links to follow.',
    notes: 'Some sites return false positives (a page that exists for any name). Open the link before relying on a result. A full search can take a few minutes.',
  },
  blackbird: {
    what: 'Checks a username or an email address on more than 600 platforms, using the community-maintained WhatsMyName list of sites and rules.',
    finds: 'The accounts found, each with the name of the site and the link to the profile.',
    when: 'Together with Maigret, to confirm its results with a different list of sites, and with an email address, which Maigret does not accept.',
    notes: 'It only says whether an account exists: it reads no profile data.',
  },
  instaloader: {
    what: 'Reads a public Instagram profile and the metadata of its latest posts. Nothing is downloaded: no photos or videos are saved, only the text data.',
    finds: 'Name, bio, link in bio, followers, following and posts count, whether the profile is private or verified, the profile picture link. From the posts: captions, dates, likes and comments, the accounts tagged or mentioned most often, the hashtags and the places.',
    when: 'When a username belongs to an Instagram account: the tagged and mentioned accounts show the closest contacts, the places and dates show habits and movements.',
    notes: 'A private profile shows only its public header. Every post is one request to Instagram, so reading many posts without a logged-in session quickly hits its rate limit. Places are visible only with a session.',
  },
  toutatis: {
    what: 'Reads an Instagram account and the contacts tied to it. With an Instagram session it reads the account data seen by the app; without one it asks Instagram for the masked email and phone shown on its password recovery page. Nothing is sent to the target.',
    finds: 'User ID, full name, followers, following and posts count, category, whether the account is private, verified, business or linked to WhatsApp, the link in bio and the profile picture. For business accounts the public email, phone and address. Always, when Instagram shows them, the masked email and phone (e.g. i**o@a**e.example, +39 *** ****67).',
    when: 'With a username that belongs to an Instagram account, to find a way to contact or identify the person: the masked email and phone confirm or rule out an address or a number found with the other tools.',
    notes: 'The account data needs INSTAGRAM_SESSIONID in the .env file, the same session used by Instaloader (best a secondary account). Instagram limits these requests quickly: if it happens, try again later. The masked contacts show only a few characters: they confirm a guess, they do not reveal the full value. Instagram does not show them for every account and may hide them from requests without a session.',
  },
  spiderfoot: {
    what: 'Runs the modules of SpiderFoot about people on a username, an email address, a phone number or a domain, and follows the leads by itself: an email leads to its Gravatar profile, the username in it to the GitHub and Keybase accounts, and so on. Its modules about DNS, ports and network reputation are left out.',
    finds: 'Accounts and social profiles, full names, other emails and usernames, places, PGP keys, code repositories, Wikipedia edits and crypto addresses. With an email: whether it is a disposable address and the WikiLeaks documents that mention it. With a phone number: carrier and country. With a domain: the emails of the people who work there (email-format.com, Skymem, PGP keyservers, code on grep.app). With API keys, also the breaches and the leak sites (Have I Been Pwned, Intelligence X), the reputation of an email (EmailRep) and more emails of a domain (Hunter, Snov.io).',
    when: 'After the faster tools, to connect what they found: SpiderFoot passes every new email or username to the other modules, so it finds links one step further. With an organization domain, to get the people behind it rather than its servers.',
    notes: 'Without keys only its free modules run, and some of them depend on services that can be slow or stop answering: two runs can differ. Keys go in SPIDERFOOT_API_KEYS in the .env file (see .env.example). The account search uses the same site list as Blackbird: switch it off in the options if Blackbird is on. A scan with many leads can take several minutes.',
  },
  holehe: {
    what: 'Checks on more than 100 websites whether an email address is registered, using their sign-up and login pages.',
    finds: 'The sites where the address has an account and, when a site reveals it, extra details such as part of the recovery phone number or email.',
    when: 'With any email address, to learn which services the person uses.',
    notes: 'The password-recovery checks are off by default, because they may send a reset email to the owner of the address. Some sites limit repeated checks: those are counted as blocked by rate limit, not as "not registered".',
  },
  email_basic: {
    what: 'Checks the mail servers of the domain of the address and looks for a Gravatar profile tied to it.',
    finds: 'The MX records of the domain (so whether the address can receive mail and which provider hosts it) and, if one exists, the Gravatar profile with picture, name and linked accounts.',
    when: 'A quick first check of an email address: it tells whether the domain is real and often links the address to a name and a photo.',
    notes: 'A working mail server does not prove that the single mailbox exists.',
  },
  ignorant: {
    what: 'Checks whether a phone number is registered on Amazon, Instagram, Snapchat and other services, without notifying the owner.',
    finds: 'The services where the number has an account.',
    when: 'With a phone number, to learn which apps the person uses, then to search those apps for the account.',
    notes: 'The services can limit repeated checks: a rate-limited check is not a "not registered".',
  },
  phoneinfoga: {
    what: 'Analyses a phone number: whether it is valid, the country, the national and international formats and, when known, the carrier and the line type.',
    finds: 'The number details and a set of ready-made web searches (Google dorks) for the number in its different formats: social networks, directories, reputation sites, documents.',
    when: 'With any phone number, to check it and to start looking for where it appears online.',
    notes: 'The web searches are links to open by hand: the tool does not run them.',
  },
  theharvester: {
    what: 'Collects from public sources (search engines, certificate logs, DNS databases) the information tied to a domain.',
    finds: 'Email addresses, subdomains, host names and IP addresses of the domain.',
    when: 'With an organization domain, to map its exposed surface and the people who work there.',
    notes: 'The results depend on the public sources that answer at that moment: two runs can differ.',
  },
  photon: {
    what: 'Visits the website of a domain like a browser would: it starts from the home page, robots.txt and sitemap.xml, follows the links of the same site up to the chosen depth and reads the JavaScript files, collecting what the pages expose.',
    finds: 'Email addresses written in the pages, links to social profiles (Instagram, LinkedIn, GitHub, X and others), strings that look like API keys or tokens, IP addresses and hashes, pages with parameters (?id=), addresses found in the JavaScript code, documents and files, the entries of robots.txt, the links to other sites and every page found.',
    when: 'With the domain of a person or an organization, after theHarvester: theHarvester asks public sources, Photon reads the site itself, so it finds the contacts and the profiles the site shows and the files it links.',
    notes: 'It makes real requests to the site, from the server\u2019s address: the owner can see them in the logs. Depth 2 is a good start; depth 3 can take long on a big site. The possible keys have many false positives and are masked by default, like card numbers. Pages that need a login or that are built only by JavaScript are not read.',
  },
  dns: {
    what: 'Reads the DNS records of a domain and its email security policies.',
    finds: 'A, AAAA, MX, NS, TXT, SOA and CAA records, the SPF and DMARC policies.',
    when: 'To see where a domain points (servers, mail provider, DNS provider) and whether its mail can be spoofed.',
    notes: 'It shows the records as they are now, not their history.',
  },
  whois: {
    what: 'Reads the registration data of a domain through RDAP (the modern WHOIS), and falls back to WHOIS where RDAP is missing.',
    finds: 'Registrar, registration, update and expiry dates, nameservers, status and the public contacts of the owner.',
    when: 'To learn how old a domain is, who registered it and with which provider.',
    notes: 'Most owner contacts are hidden by privacy services or by the GDPR.',
  },
  exiftool: {
    what: 'Extracts every metadata field from a file: photos, videos, audio, PDFs and Office documents.',
    finds: 'The most useful details first (GPS position with a link to the map, camera or phone model, dates, author, software used), then every other field: EXIF, XMP, IPTC, MakerNotes, PDF and Office properties.',
    when: 'With any file received or downloaded, to learn where, when, with what and by whom it was made.',
    notes: 'Social networks and messaging apps strip most metadata: the original file gives the most. The file is deleted after the analysis.',
  },
  filehash: {
    what: 'Computes the fingerprints of a file and checks what the file really is.',
    finds: 'MD5, SHA-1 and SHA-256 hashes, the real format read from the content (not from the extension) and any data hidden after the end of the file.',
    when: 'To identify a file uniquely, search its hash on other services, and spot a file disguised with a wrong extension or with something appended.',
    notes: 'The file is deleted after the analysis.',
  },
  trufflehog: {
    what: 'Looks for credentials and secrets (API keys, tokens, passwords, private keys) in the whole history of a Git repository, or in all the public repositories of a GitHub organization or user.',
    finds: 'Each secret with its type, the file, the commit and a link to the line. With verification on, it says whether the secret still works: verified, failed verification, or unverified.',
    when: 'With the repositories of a person or an organization, to find exposed credentials, and to tell live ones from dead ones.',
    notes: 'Verification tries each secret against its service with read-only calls. Secret values are masked by default; "shown in full" also saves them in the history and in the reports.',
  },
  gitleaks: {
    what: 'Looks for credentials and secrets in the whole history of a Git repository, or of the public repositories of a GitHub organization or user, with about 200 rules for known services plus a generic rule.',
    finds: 'Each secret with the rule that matched, the file, the commit, the author and a link to the line.',
    when: 'Together with TruffleHog: the two use different rules, so each finds secrets the other misses.',
    notes: 'It does not check whether a secret still works. The generic rule gives more results and more false positives. The repository\u2019s own ignore rules are not applied, so the owner cannot hide secrets from the scan. Set GITHUB_TOKEN in the .env file to scan many repositories of an organization without hitting GitHub\u2019s limit.',
  },
}
