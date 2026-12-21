# osint-hub: OSINT tools in a single interface

A web app that puts multiple OSINT tools in one place.

- **Backend**: Python 3.14, Starlette + uvicorn, streamed results (SSE)
- **Frontend**: React 19 + Tailwind CSS 4 (Vite), IBM Plex fonts, minimal animations in plain CSS, respects the system "reduce motion" setting
- **Everything in Docker**: one command starts frontend and backend, nothing to install on your computer

## Quick start

```bash
docker compose up -d --build
```

Then open **http://localhost:8080**. The first build takes a few minutes (it downloads and installs the tools); later builds are almost instant.

To stop everything: `docker compose down` (the history stays in the `osint-data` volume; to delete it too: `docker compose down -v`).

## Layout

A sidebar on the left lists the categories: **Accounts**, **Email**, **Phone**, **Domain**, **File** and **Repository**. Each category has its own page with a search field and the tools for that kind of data, shown as cards you can switch on and off (with their options right under the card). The tools land in a category on their own, from what each one accepts, so a new tool shows up in the right place without touching the interface. If you type something that belongs to another category (an email under Accounts, for example), the page offers to move it there. A file dropped anywhere opens the File category. The address keeps the page (`#/c/email`, `#/scan/ID`), so reloading loses nothing. On narrow screens the sidebar becomes a bar on top.

**External sites** (`#/external`, in the sidebar and on the home page) lists OSINT sites and services that are not integrated in the hub, such as **FaceCheck.ID** (face search) and **Maltego** (link analysis), as small cards, two or three per row: what it works on, a short description, whether it is a website or a program and whether it is free. A click on the card opens the site in a new tab. Nothing is sent to them from the hub. The search box of the sidebar finds them by name too. To add one, add an entry to `frontend/src/lib/external.js`.

## Analyses: connect the results

The home page has a **New analysis** button. An analysis has a name and groups results picked from the history: whole searches, or only some of their tools. To add **single results** (for example only the Telegram and GitHub profiles found by Maigret), open the search, tick them and use **Add to analysis** at the bottom: into an existing analysis or a new one. Adding more results of the same search later keeps the ones already there; on the analysis page every result can be removed one by one. You can add or remove results at any time, rename it, write notes and export it.

The analysis correlates the data by itself, offline, on the results already collected:

- **Entities**: emails, phone numbers, usernames, names, domains and IPs recognised in every result.
- **Links found**, from strongest to weakest:
  - *Strong*: a value searched directly also shows up in another search (e.g. the email found by theHarvester is the email you searched), or an email belongs to a domain you searched.
  - *Likely*: the same value in the results of two searches, or an account on the same platform found from different data (Instagram linked to the email, to the phone and to the username).
  - *Possible*: the part before the @ of an email is a username you searched.
- **Platforms**: a table with the platforms where an account was found, one column per search.
- **Score** (0-100) of every entity and account: how much it ties the searches together (in how many searches it appears, whether it is a searched value found elsewhere, the links that involve it, how many results mention it), with a confidence: high from 70, medium from 40, low below.

The page has one tab per view:

- **Overview**: key figures, a summary in plain words, the key findings (strong and likely links), the **leads to follow** (values not searched yet, best score first), what was found by type and the accounts of each searched value.
- **Graph**: the entity graph. Three layouts (*Network*, force-directed; *Radial*, the searched values in the middle and accounts and entities in rings turned towards the searches they come from; *Columns*, by kind and type). Every node shows its type with a colour and an icon, its size follows the score; edges show the strength of the link (strong, likely, possible, plain source). The legend switches types on and off; you can draw the top 25/50/100 nodes or all of them, filter by score or keep only what is in common, find a node by name, focus on the neighbourhood of a node (1 or 2 steps), see the **shortest path** between two nodes (*Path to...* or Shift+click), go full screen and download the current view as **PNG** or **SVG**. The panel on the right shows the selected node: score, searches, tools, every connection with its reason, and the buttons to search it, open it or copy it.
- **Entities**: sortable table with score, confidence, searches and mentions, filters by type, confidence and "in common"; a row opens the results where the value was seen.
- **Accounts**: matrix of platforms and searched values.
- **Links**, **Searches** (review and remove single results) and **Notes**.

Next to every entity, **Search** opens the right category with the value already filled in, so you can follow a lead and then add the new search to the analysis; the graph button shows it in the graph.

**Export**, from the button at the top of the page:

| Format | What it holds |
|---|---|
| **PDF** | Report: summary, key findings, scope, entity graph, links, accounts, leads, entities, notes, method |
| **HTML** | The same report as one self-contained page (no scripts, no external files); "Open the printable report" opens it in a tab, ready to print or save as PDF |
| **Markdown** / **Text** | The report for wikis and tickets / the plain .txt report |
| **Excel** (.xlsx) | One sheet per table: summary, searches, entities, links, accounts, every result, nodes and edges |
| **CSV** (.zip) | The same tables, one CSV each; nodes.csv and edges.csv import straight into Gephi |
| **JSON** | Everything: analysis, correlation, graph and the copies of the results |
| **GraphML** | The entity graph with all attributes, for Gephi, yEd, Cytoscape or Maltego |
| **STIX 2.1** | Bundle of observables (email, domain, IP, accounts, people) and their relationships, with a report and the notes, for OpenCTI, MISP and other threat-intelligence platforms |

Spreadsheet cells that would start a formula are neutralised, and every export is built offline from the data already in the analysis.

The analysis keeps its own copy of the results: deleting a search from the history, or the history removing old searches, does not change it. Analyses are saved in the same `osint-data` volume, in `/data/analyses/`.

## Included tools

Each tool does something different. Where two tools overlap (Maigret and Blackbird, Holehe and Blackbird) you can switch off the one you do not need.

| Data | Tool | What it does |
|---|---|---|
| Username | **Maigret** | Searches the username on thousands of sites and extracts data from the profiles it finds |
| Username, Email | **Blackbird** | Searches a username or email on 600+ platforms (WhatsMyName list) |
| Username | **Instaloader** | Reads the public Instagram profile (name, bio, link, followers, user ID) and the metadata of its latest posts: captions, dates, likes, tagged and mentioned accounts, hashtags and places |
| Username | **Toutatis** | Reads an Instagram account (user ID, counters, public email and phone of business accounts) and the masked email and phone tied to it, as shown by password recovery |
| Email | **Holehe** | Checks on 100+ sites whether the email is registered |
| Email | **Email: MX & Gravatar** | The domain's mail servers and a linked Gravatar profile |
| Phone | **Ignorant** | Checks whether the number is registered on Amazon, Instagram, Snapchat and other services |
| Phone | **PhoneInfoga** | Country, formats, carrier and targeted web searches; includes the offline number analysis |
| Domain | **theHarvester** | Emails, subdomains, hosts and IPs from public sources (including public certificates) |
| Domain | **Photon** | Crawls the website of the domain: emails, links to social profiles, documents and files, JavaScript files and endpoints, pages with parameters, external links and strings that look like API keys |
| Domain | **DNS records** | A, AAAA, MX, NS, TXT, SOA, CAA, SPF, DMARC |
| Domain | **WHOIS / RDAP** | Registrar, dates, nameservers, public contacts |
| File | **ExifTool** | All metadata: EXIF, GPS, XMP, IPTC, MakerNotes, PDF, Office, audio, video |
| File | **Hashes & signature** | MD5, SHA-1, SHA-256, real format (from the magic bytes) and data hidden at the end of the file |
| Repository | **TruffleHog** | Secrets and credentials (API keys, tokens, passwords, private keys) in the whole history of a Git repository, or of all the public repositories of a GitHub organization or user; verified (still working) secrets first |
| Repository | **Gitleaks** | Secrets and credentials in the whole history of a Git repository (every branch), or of the public repositories of a GitHub organization or user, matched with ~200 rules for known services plus a generic rule; it does not check whether they still work |
| Username, Email, Phone, Domain | **SpiderFoot** | Runs its modules about people and follows the leads they find: accounts, names, emails, usernames, places, PGP keys and, with API keys, breaches and leak sites. Its DNS and network modules are left out |

Tools that are not installed show up as "not installed" and do not block the others.

### Notes on individual tools

- **Blackbird** is installed from source. It does not ship the WhatsMyName site list: it downloads it on the first search (a few seconds) and reuses it afterwards. The list lives inside the container, so it is downloaded again after a rebuild.
- **PhoneInfoga** works out of the box with its local scanner. For carrier and line type you need a free key from [numverify.com](https://numverify.com): put it in `NUMVERIFY_API_KEY` in the `.env` file. The Docker build downloads the right binary for your CPU (Intel/AMD or ARM, including Apple Silicon).
- **Ignorant** queries the services where the number asks for a registration. If a service limits the requests a warning appears: change network (IP) or try again later.
- **Instaloader** reads Instagram only: nothing is downloaded, it collects the metadata of the profile and of its latest posts (12 by default, up to 200 in the options; "Profile only" makes a single request). From the posts it lists the accounts tagged or mentioned most often, the hashtags and the places, with a link to the map. Without a session it sees what a logged-out visitor sees, and Instagram blocks anonymous requests quickly (error 429 or "log in"): the posts read before the block are kept. For more reliable results, the **places** of the posts and the private profiles that the account follows, set `INSTAGRAM_SESSIONID` in the `.env` file: it is the value of the `sessionid` cookie of an Instagram account logged in on the browser (developer tools → Storage/Application → Cookies → instagram.com). Use a secondary account, because Instagram may limit or block accounts that make many automated requests, and keep the value secret: it works like a password. A username that cannot exist on Instagram (with a dash, or longer than 30 characters) is skipped, and a missing profile is shown as "No Instagram profile", not as an error.
- **Toutatis** reads Instagram in two ways. With `INSTAGRAM_SESSIONID` (the same session as Instaloader) it reads the account data seen by Instagram's app: user ID, counters, category, whether WhatsApp is linked and, for business accounts, the **public email, phone and address**. Without a session, or if Instagram does not accept it, it still asks Instagram for the **masked email and phone** tied to the account (e.g. `i**o@a**e.example`, `+39 *** ****67`): they are the ones Instagram shows on the password recovery page, so they help to confirm or rule out an email or a number found elsewhere. Instagram does not show them for every account, and may hide them from requests without a session: in that case the result says "No masked contacts shown" and the log shows what Instagram answered. No reset email or SMS is sent to the target. Instagram limits these requests quickly: if it happens, try again later or from another network.
- **Photon** visits the website of the domain (https, or http if https does not answer): it starts from the home page and from the addresses listed in `robots.txt` and `sitemap.xml`, then follows the links of the same site up to the depth chosen in the options (2 by default: the pages linked from the home page; every level can multiply the pages to visit) and reads the JavaScript files it found. Results come in groups, the most useful first: **Emails** and **Social profiles** (share buttons are left out), **Possible keys** (high-entropy strings that may be API keys or tokens, with false positives; masked by default like TruffleHog's secrets), other data written in the pages (IP addresses, hashes, card numbers, masked), pages with parameters, JavaScript endpoints, files, robots.txt, external links and finally every page found. Photon makes real requests to the site, from the server's IP address, like a browser would. It is installed from source with two one-line fixes to its code (see the Dockerfile): without them, on recent Python versions it would skip the emails and the keys of every page. A large site at depth 3 can take long: raise `TOOL_TIMEOUT` if needed.
- **SpiderFoot** is installed from source, in its own environment. Of its 200+ modules only those about people run, chosen by the kind of data: for a **username** GitHub, Keybase and Wikipedia edits; for an **email** Gravatar, PGP keyservers, the disposable-address check and WikiLeaks; for a **phone** carrier and country; for a **domain** the emails of its people (email-format.com, Skymem, PGP keyservers, code on grep.app). The account search on 600+ sites (WhatsMyName, the same list as Blackbird) is added for usernames and emails: switch it off in the options if Blackbird is on. The modules feed each other, so an email found by one is passed to the others: that is what SpiderFoot adds to the other tools. Modules with an API key run only when their key is in `SPIDERFOOT_API_KEYS` (format in `.env.example`): **Have I Been Pwned** and **Intelligence X** for breaches and leak sites, **EmailRep**, **Hunter**, **Snov.io**, and **Numverify** (the `NUMVERIFY_API_KEY` of PhoneInfoga is reused). Results come in groups, **Leaks and breaches** first; leaked passwords, if a module ever returns them, are always masked. SpiderFoot's database lives in the job folder and is deleted at the end, together with the keys stored in it; the keys never appear in the log. On the first scan it downloads the list of Internet domains from publicsuffix.org (kept for 3 days).
- **Holehe** has "Password recovery" off by default, so it does not send reset emails to the target.
- **TruffleHog** accepts a repository address (`github.com/owner/repo`, `git@github.com:owner/repo.git`, GitLab, Bitbucket or any public Git server) or `github.com/name` for all the public repositories of an organization or user. Every commit of every branch is scanned. Results come in three groups: **Verified secrets** (TruffleHog tried them against their service and they work: shown first, in red), **Verification failed** (the check could not be completed) and **Unverified secrets**. Verification makes read-only calls to the services with the secret found; switch it off in the options for an offline scan. Secret values are **masked** by default (`AKIA…3F (40 characters)`), in the results, in the log and in the reports: choose "Shown in full" only if you need them, because they are then saved in the history. Large organizations can take long: raise `TOOL_TIMEOUT` if needed, and set `GITHUB_TOKEN` to avoid GitHub's rate limit.
- **Gitleaks** accepts the same addresses as TruffleHog and complements it: TruffleHog tries the secrets it finds against their services, Gitleaks matches a wider set of patterns (including a **generic rule** for values that look like keys next to words such as `token` or `password`) without contacting anyone. Each repository is downloaded (all branches, no files written out) in a temporary folder deleted at the end; the repository's own `.gitleaks.toml` and `gitleaks:allow` comments are ignored, so its owner cannot hide secrets from the scan. A secret that appears in several commits is listed once, with the most recent commit and the number of commits. With `github.com/name` it scans the most recently updated public repositories (10, 30 or 100 in the options, forks skipped by default), one result group per repository; set `GITHUB_TOKEN` for large accounts. "Known services only" in the options drops the generic rule and its false positives. Secret values are **masked** by default, like TruffleHog's. Private repositories cannot be scanned.

## Settings (optional)

Copy `.env.example` to `.env` and change the values:

| Variable | Default | Meaning |
|---|---|---|
| `APP_NAME` | `osint-hub` | Name shown in the interface and in reports |
| `WEB_PORT` | `8080` | Interface port |
| `BIND_ADDRESS` | `127.0.0.1` | `127.0.0.1` = this computer only, `0.0.0.0` = local network |
| `MAX_CONCURRENT_JOBS` | `4` | Tools that can run together |
| `TOOL_TIMEOUT` | `900` | Maximum seconds per tool (partial results are kept) |
| `MAX_SCANS` | `100` | Searches kept in the history |
| `DEFAULT_PHONE_REGION` | `IT` | Country used for numbers without an international prefix (e.g. `US`, `GB`) |
| `MAX_UPLOAD_MB` | `100` | Maximum size of an uploaded file (maximum 500) |
| `NUMVERIFY_API_KEY` | empty | Numverify key for PhoneInfoga (carrier and line type) |
| `GITHUB_TOKEN` | empty | GitHub token for TruffleHog and Gitleaks: needed only for large organizations (no scope required for public repositories) |
| `INSTAGRAM_SESSIONID` | empty | `sessionid` cookie of an Instagram account for Instaloader (more posts before the rate limit, places of the posts, private profiles the account follows) and Toutatis (account data, public email and phone) |
| `SPIDERFOOT_API_KEYS` | empty | API keys for SpiderFoot's paid or registered modules, as `name=KEY` separated by commas (e.g. `haveibeenpwned=KEY,intelx=free.intelx.io:KEY`): see `.env.example` |

After a change: `docker compose up -d --build`.

> **Do not expose the interface to the Internet.** It has no login: by default it only listens on `127.0.0.1`. If you need remote access, put it behind a VPN or a reverse proxy with authentication.

### API keys for theHarvester (optional)

Many theHarvester sources (Shodan, Hunter, SecurityTrails, VirusTotal...) only work with a key. Create an `api-keys.yaml` file (format described in the [theHarvester wiki](https://github.com/laramies/theHarvester/wiki)), then uncomment this line in `docker-compose.yml`:

```yaml
- ./api-keys.yaml:/home/app/.theHarvester/api-keys.yaml:ro
```

## .txt reports

- **Download report .txt** (sidebar of a search): all tools in one file.
- **Download .txt** at the top of each tool's results: that tool only.
- Through the API, adding `?logs=1` also includes the full log.

## How it is built

```
docker-compose.yml        starts backend and frontend
backend/
  app/main.py             REST API + live events (SSE) + file upload + report and export downloads
  app/manager.py          asynchronous tool execution, cancellation, persistence
  app/runner.py           launching external programs (no shell) and reading their output
  app/validators.py       validation of the entered data (phone numbers too, E.164 format)
  app/correlate.py        analyses: entities, links and accounts found across the searches
  app/graph.py            analyses: entity graph, scores and the layout of the printed graph
  app/export.py           analyses: PDF, HTML, Markdown, Excel, CSV, JSON, GraphML and STIX exports
  app/tools/              one file per tool
  wrappers/               small launcher scripts for Blackbird, Ignorant, Instaloader, Toutatis, Photon and SpiderFoot
  tests/                  tests with fake tools
frontend/
  src/                    React + Tailwind (App, components, event logic)
  nginx.conf              serves the interface and forwards /api to the backend
```

Security notes: the entered data is validated and passed to programs as arguments (never through a shell); uploaded files are read with a size limit, analysed in a temporary folder and deleted when the work is done (even if the search is cancelled or deleted); the backend container runs without privileges.