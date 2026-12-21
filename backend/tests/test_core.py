"""Core tests with fake CLI tools (no network, no external library)."""
import asyncio
from pathlib import Path

import pytest

from app import phoneutil
from app.config import Settings, load_settings
from app.manager import ScanManager
from app.models import Scan
from app.report import filename, render_job, render_scan
from app.store import Store
from app.tools import REGISTRY
from app.tools.blackbird import parse_found_line
from app.tools.email_basic import parse_gravatar_profile
from app.tools.exiftool import build_highlights, extract_gps
from app.tools.filehash import analyze, detect_signature, entropy, png_trailing
from app.tools.whois_rdap import parse_domain, parse_whois_text
from app.validators import clean_filename, normalize_target, safe_extension


def make_manager(tmp_path: Path, **kw) -> ScanManager:
    settings = Settings(
        app_name="Test",
        data_dir=tmp_path / "data",
        tmp_dir=tmp_path / "tmp",
        max_concurrent_jobs=kw.get("jobs", 4),
        tool_timeout=kw.get("timeout", 30),
        max_scans=kw.get("max_scans", 100),
        default_phone_region="IT",
        log_level="INFO",
    )
    return ScanManager(settings, Store(settings.data_dir))


async def wait_done(scan: Scan, timeout: float = 20):
    async def loop():
        while scan.status == "running":
            await asyncio.sleep(0.05)

    await asyncio.wait_for(loop(), timeout)


def make_upload(tmp_path: Path, name: str, data: bytes) -> Path:
    """Like the API does: a dedicated folder per file, which the manager deletes when the scan ends."""
    folder = tmp_path / "uploads" / name.replace(".", "_")
    folder.mkdir(parents=True)
    path = folder / ("upload." + name.rsplit(".", 1)[-1])
    path.write_bytes(data)
    return path


# ------------------------------------------------------------------ validazione
@pytest.mark.parametrize(
    "type_,raw,expected",
    [
        ("username", "@mario.rossi", "mario.rossi"),
        ("username", "https://www.instagram.com/mario.rossi/?hl=it", "mario.rossi"),
        ("username", "instagram.com/Mario_Rossi", "Mario_Rossi"),
        ("email", " Mario.Rossi@Esempio.IT ", "mario.rossi@esempio.it"),
        ("domain", "https://WWW.Esempio.it/path?q=1", "www.esempio.it"),
        ("domain", "bücher.de", "xn--bcher-kva.de"),
        ("phone", "+39 333 123-4567", "+393331234567"),
        ("phone", "0039 333 1234567", "+393331234567"),
    ],
)
def test_normalize_ok(type_, raw, expected):
    assert normalize_target(type_, raw) == expected


@pytest.mark.parametrize(
    "type_,raw",
    [
        ("username", "-rf"),
        ("username", "a b"),
        ("username", "x;ls"),
        ("email", "no-at-sign"),
        ("email", "-x@evil.com"),
        ("domain", "not a domain"),
        ("domain", "localhost"),
        ("ip", "8.8.8.8"),  # the IP address category was removed
        ("phone", "abc"),
        ("phone", "12"),
        ("phone", "333 123 4567"),  # no prefix and no default country
        ("username", ""),
        ("file", "x"),
    ],
)
def test_normalize_rejects(type_, raw):
    with pytest.raises(ValueError):
        normalize_target(type_, raw)


def test_phone_default_region():
    pytest.importorskip("phonenumbers")
    assert normalize_target("phone", "333 123 4567", region="IT") == "+393331234567"
    assert normalize_target("phone", "+44 20 7946 0018", region="IT") == "+442079460018"
    with pytest.raises(ValueError):
        normalize_target("phone", "1", region="IT")


def test_phoneutil_with_library():
    pytest.importorskip("phonenumbers")
    assert phoneutil.split_country("+393331234567") == ("39", "3331234567")
    assert phoneutil.split_country("+33679368229") == ("33", "679368229")
    rows = {label: value for _, label, value in phoneutil.offline_details("+393331234567")}
    assert rows["International format"] == "+39 333 123 4567"
    assert rows["Line type"] == "Mobile"


def test_filename_helpers():
    assert clean_filename("../../etc/passwd") == "passwd"
    assert clean_filename("C:\\Users\\x\\foto.JPG") == "foto.JPG"
    assert clean_filename("a\nb\x00.txt") == "ab.txt"
    assert clean_filename("") == "file" and clean_filename("...") == "file" and clean_filename(None) == "file"
    assert len(clean_filename("x" * 500)) == 120
    assert safe_extension("foto.JPG") == "jpg"
    assert safe_extension("archivio.tar.gz") == "gz"
    assert safe_extension("senza") == "" and safe_extension("x.e x") == "" and safe_extension("x.èé") == ""


def test_upload_limit_is_capped(monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "9999")
    assert load_settings().max_upload_mb == 500
    monkeypatch.setenv("MAX_UPLOAD_MB", "abc")
    assert load_settings().max_upload_mb == 100


# ------------------------------------------------------------------ username / email scans
def test_username_scan_end_to_end(tmp_path):
    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan("mario", "username", ["maigret", "blackbird"], {})
        q_scan = m.subscribe(scan.id)
        await wait_done(scan)
        events = []
        while not q_scan.empty():
            events.append(q_scan.get_nowait())
        return m, scan, events

    m, scan, events = asyncio.run(go())
    assert scan.status == "done"
    maigret, blackbird = scan.jobs
    assert maigret.status == "done"
    assert [f.label for f in maigret.findings] == ["GitHub", "Reddit"]
    assert maigret.findings[0].value == "uid: 31013580; fullname: Mario Rossi; image: https://avatars.example/x.png"
    assert maigret.findings[0].url == "https://github.com/mario"
    assert not any("40%" in l for l in maigret.logs)  # no progress bar in the logs

    assert blackbird.status == "done"
    # banner, negative lines, errors and duplicates do not become results
    assert [f.label for f in blackbird.findings] == ["GitHub", "Reddit", "Keybase"]
    assert blackbird.findings[2].url == "https://keybase.io/mario"
    assert blackbird.summary == "3 accounts found"
    assert "--no-nsfw" in blackbird.logs[0] and "--no-update" in blackbird.logs[0]

    assert {"job", "finding", "log", "scan", "end"} <= {e[0] for e in events}
    # persistence: a new manager reads the scan back
    m2 = make_manager(tmp_path)
    asyncio.run(m2.load())
    again = m2.get(scan.id)
    assert again and again.findings_count == 5 and again.status == "done"


def test_blackbird_email_and_options(tmp_path):
    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan("a@b.it", "email", ["blackbird"], {"blackbird": {"nsfw": "include", "update": "update"}})
        await wait_done(scan)
        return scan

    job = asyncio.run(go()).jobs[0]
    assert job.status == "done"
    assert "--email a@b.it" in job.logs[0]
    assert "--no-nsfw" not in job.logs[0] and "--no-update" not in job.logs[0]
    assert job.findings[0].url == "https://github.com/a@b.it"


@pytest.mark.parametrize(
    "line,expected",
    [
        ("[+] [GitHub] https://github.com/mario", ("GitHub", "https://github.com/mario")),
        ("✔️ [Keybase] https://keybase.io/mario", ("Keybase", "https://keybase.io/mario")),
        ("[+] https://www.example.org/u/mario", ("example.org", "https://www.example.org/u/mario")),
        ("Found: https://mastodon.social/@mario", ("mastodon.social", "https://mastodon.social/@mario")),
        ("[-] [Twitter] https://twitter.com/mario not found", None),
        ("[!] [Facebook] error: timeout https://facebook.com/x", None),
        ("Visit https://github.com/p1ngul1n0/blackbird for updates", None),
        ("[+] found 3 results", None),  # no URL
        ("Searching 600 sites", None),
    ],
)
def test_blackbird_line_parser(line, expected):
    assert parse_found_line(line) == expected


def test_holehe_filters_legend_and_progress(tmp_path):
    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan("a@b.it", "email", ["holehe"], {"holehe": {"recovery": "skip"}})
        await wait_done(scan)
        return scan

    scan = asyncio.run(go())
    job = scan.jobs[0]
    assert [f.label for f in job.findings] == ["twitter.com", "github.com"]
    assert job.summary == "2 services with an account, 120 checked, 1 blocked by rate limit"
    assert any("-NP" in l for l in job.logs[:1])  # default option: no password recovery
    assert not any("%|" in l for l in job.logs)


def test_theharvester_reads_json(tmp_path):
    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan("esempio.it", "domain", ["theharvester"], {})
        await wait_done(scan)
        return scan

    job = asyncio.run(go()).jobs[0]
    assert job.status == "done"
    by_group = {}
    for f in job.findings:
        by_group.setdefault(f.group, []).append(f)
    assert [f.label for f in by_group["Email"]] == ["info@esempio.it", "press@esempio.it"]
    host = next(f for f in by_group["Host"] if f.label == "www.esempio.it")
    assert host.value == "93.184.216.34"
    assert by_group["Interesting URLs"][0].url == "https://esempio.it/admin"
    assert job.summary.startswith("7 results")


# ------------------------------------------------------------------ phone
def test_ignorant_end_to_end(tmp_path, monkeypatch):
    # The prefix comes from python-phonenumbers (not installed in this test environment).
    monkeypatch.setattr(phoneutil, "split_country", lambda target: ("39", target[3:]))

    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan("+393331234567", "phone", ["ignorant"], {})
        await wait_done(scan)
        return scan

    job = asyncio.run(go()).jobs[0]
    assert job.status == "done", job.error
    assert [f.label for f in job.findings] == ["amazon.com", "snapchat.com"]
    assert job.findings[0].url == "https://amazon.com"
    assert job.findings[0].value == "registration found (login)"
    assert job.summary == "2 services with an account, 3 checked, 1 blocked by rate limit, 1 with errors"
    assert any("39 3331234567" in l for l in job.logs[:1])


def test_phoneinfoga_parses_scanners(tmp_path):
    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan("+393331234567", "phone", ["phoneinfoga"], {})
        await wait_done(scan)
        return scan

    job = asyncio.run(go()).jobs[0]
    assert job.status == "done", job.error
    local = {f.label: f.value for f in job.findings if f.group == "Local"}
    assert local == {
        "Raw local": "3331234567",
        "Local": "333 123 4567",
        "E164": "+393331234567",
        "International": "393331234567",
        "Country": "IT",
    }
    dorks = [f for f in job.findings if f.group == "Google searches"]
    assert [f.label for f in dorks] == ["Social networks", "Social networks", "Reputation and spam"]
    assert dorks[0].value == 'site:facebook.com intext:"+393331234567"'
    assert dorks[0].url.startswith("https://www.google.com/search?q=")
    assert not any(f.label.lower().startswith(("running", "scanner")) for f in job.findings)
    assert job.summary == "9 results from PhoneInfoga, 3 web searches ready to open"


# ------------------------------------------------------------------ errors, cancellation, timeout
def test_tool_error_and_cancel(tmp_path):
    async def go():
        m = make_manager(tmp_path)
        bad = await m.create_scan("boom", "username", ["blackbird"], {})
        await wait_done(bad)
        slow = await m.create_scan("slow", "username", ["blackbird", "maigret"], {})
        await asyncio.sleep(0.6)
        await m.cancel_scan(slow)
        await wait_done(slow)
        return bad, slow

    bad, slow = asyncio.run(go())
    assert bad.jobs[0].status == "error"
    assert "code 2" in bad.jobs[0].error
    assert slow.status == "cancelled"
    assert {j.status for j in slow.jobs} <= {"cancelled", "done"}
    assert slow.jobs[0].status == "cancelled"


def test_timeout_keeps_partial_results(tmp_path):
    async def go():
        m = make_manager(tmp_path, timeout=2)
        scan = await m.create_scan("slow", "username", ["blackbird"], {})
        await wait_done(scan)
        return scan

    job = asyncio.run(go()).jobs[0]
    assert job.status == "timeout"
    assert [f.label for f in job.findings] == ["GitHub"]
    assert "partial" in job.summary


def test_unknown_option_rejected(tmp_path):
    async def go():
        m = make_manager(tmp_path)
        await m.create_scan("mario", "username", ["blackbird"], {"blackbird": {"nsfw": "1; rm -rf /"}})

    with pytest.raises(ValueError):
        asyncio.run(go())


def test_delete_and_prune(tmp_path):
    async def go():
        m = make_manager(tmp_path, max_scans=5)
        first = await m.create_scan("u0", "username", ["blackbird"], {})
        await wait_done(first)
        for i in range(1, 7):
            s = await m.create_scan(f"u{i}", "username", ["blackbird"], {})
            await wait_done(s)
        await m.delete_scan(s)
        return m, first, s

    m, first, last = asyncio.run(go())
    assert m.get(first.id) is None  # the oldest one was removed by the limit
    assert m.get(last.id) is None
    assert len(m.scans) <= 5
    assert not (tmp_path / "data" / "scans" / f"{last.id}.json").exists()


# ------------------------------------------------------------------ file
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64 + b"\xff\xd9"


def test_file_scan_extracts_metadata_and_removes_upload(tmp_path):
    path = make_upload(tmp_path, "foto.jpg", JPEG + b"DATI-NASCOSTI")

    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan("foto.jpg", "file", ["exiftool", "filehash"], {}, input_path=path)
        await wait_done(scan)
        return scan

    scan = asyncio.run(go())
    exif, fh = scan.jobs
    assert exif.status == "done", exif.error
    top = {f.label: f for f in exif.findings if f.group == "Highlights"}
    assert top["File name"].value == "foto.jpg"
    assert top["Device"].value == "Apple iPhone 13"
    assert top["GPS position"].value == "41.890251, 12.492373"
    assert top["GPS position"].url == "https://www.openstreetmap.org/?mlat=41.890251&mlon=12.492373#map=17/41.890251/12.492373"
    assert top["File type"].value == "JPEG · image/jpeg"
    assert top["Serial number"].value == "F2LXXXX"
    assert top["Embedded thumbnail"].value == "yes (4,381 bytes)"
    labels = {(f.group, f.label) for f in exif.findings}
    assert ("XMP-dc", "Subject") in labels
    assert not any(l in {"SourceFile", "FileName", "Directory", "ExifToolVersion", "FileAccessDate"} for _, l in labels)
    assert next(f for f in exif.findings if f.label == "Subject").value == "roma, viaggio"
    assert exif.summary == "18 tags, with GPS position"
    assert any("fake warning" in l for l in exif.logs)

    assert fh.status == "done"
    rows = {f.label: f.value for f in fh.findings}
    assert len(rows["SHA-256"]) == 64 and len(rows["MD5"]) == 32
    assert rows["Format detected from signature"] == "JPEG"
    assert "13 bytes" in rows["Data after the end of the image"]
    assert fh.summary == "1 anomaly to check"
    # the uploaded file does not stay on disk
    assert not path.exists() and not path.parent.exists()


def test_file_scan_without_upload_and_unreadable(tmp_path):
    path = make_upload(tmp_path, "x.bad", b"\x00\x01\x02")

    async def go():
        m = make_manager(tmp_path)
        missing = await m.create_scan("a.jpg", "file", ["exiftool", "filehash"], {})
        await wait_done(missing)
        bad = await m.create_scan("x.bad", "file", ["exiftool"], {}, input_path=path)
        await wait_done(bad)
        return missing, bad

    missing, bad = asyncio.run(go())
    assert [j.status for j in missing.jobs] == ["error", "error"]
    assert "not found" in missing.jobs[0].error
    assert bad.jobs[0].status == "done"
    assert bad.jobs[0].summary == "Read error: Unknown file type"


def test_file_deleted_when_scan_is_deleted_or_cancelled(tmp_path):
    p1 = make_upload(tmp_path, "uno.jpg", JPEG)
    p2 = make_upload(tmp_path, "due.jpg", JPEG)

    async def go():
        m = make_manager(tmp_path)
        s1 = await m.create_scan("uno.jpg", "file", ["filehash"], {}, input_path=p1)
        await m.delete_scan(s1)
        s2 = await m.create_scan("due.jpg", "file", ["exiftool", "filehash"], {}, input_path=p2)
        await m.cancel_scan(s2)
        await wait_done(s2)
        return s2

    asyncio.run(go())
    assert not p1.parent.exists() and not p2.parent.exists()


def test_startup_clears_stale_uploads(tmp_path):
    stale = tmp_path / "tmp" / "uploads" / "avanzo"
    stale.mkdir(parents=True)
    (stale / "upload.jpg").write_bytes(b"x")
    asyncio.run(make_manager(tmp_path).load())
    assert not stale.exists()


def test_filehash_analysis():
    png = (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\x0dIHDR" + b"\x00" * 13 + b"\x00\x00\x00\x00"
        + b"\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    assert detect_signature(png)[0] == "PNG"
    assert detect_signature(b"\x00\x00\x00\x18ftypheic")[0].startswith("MP4 / MOV")
    assert detect_signature(b"hello") is None
    assert entropy(b"") == 0 and entropy(b"aaaa") == 0 and abs(entropy(bytes(range(256))) - 8) < 1e-9


def test_filehash_flags_extension_mismatch_and_png_trailer(tmp_path):
    png = (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\x0dIHDR" + b"\x00" * 13 + b"\x00\x00\x00\x00"
        + b"\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    clean = tmp_path / "a.png"
    clean.write_bytes(png)
    assert png_trailing(clean, clean.stat().st_size) == 0
    labels = [r[0] for r in analyze(clean, "a.png")]
    assert not any(l.startswith(("Warning", "Data after")) for l in labels)

    dirty = tmp_path / "b.bin"
    dirty.write_bytes(png + b"HIDDEN")
    assert png_trailing(dirty, dirty.stat().st_size) == 6
    rows = {r[0]: r[1] for r in analyze(dirty, "foto.jpg")}
    assert ".jpg" in rows["Warning: extension mismatch"] and "PNG" in rows["Warning: extension mismatch"]
    assert "6 bytes" in rows["Data after the end of the image"]
    # an empty or text file raises no errors
    empty = tmp_path / "e.txt"
    empty.write_bytes(b"")
    assert any(r[0] == "SHA-256" for r in analyze(empty, "e.txt"))


def test_exiftool_helpers():
    tags = {"Composite:GPSLatitude": "+41.5", "Composite:GPSLongitude": "-12.25", "IFD0:Make": "Canon"}
    assert extract_gps(tags) == (41.5, -12.25)
    assert extract_gps({"Composite:GPSLatitude": "41.5 S", "Composite:GPSLongitude": "12.2 W"}) == (-41.5, -12.2)
    assert extract_gps({"Composite:GPSPosition": "+10.1, +20.2"}) == (10.1, 20.2)
    assert extract_gps({"Composite:GPSLatitude": "+0", "Composite:GPSLongitude": "+0"}) is None
    assert extract_gps({"Composite:GPSLatitude": "+95", "Composite:GPSLongitude": "+10"}) is None
    assert extract_gps({}) is None
    labels = [h[0] for h in build_highlights(tags)]
    assert labels[0] == "GPS position" and "Device" in labels


# ------------------------------------------------------------------ report
def test_report_text(tmp_path):
    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan("mario", "username", ["maigret", "blackbird"], {})
        await wait_done(scan)
        return scan

    scan = asyncio.run(go())
    txt = render_scan(scan, "Test")
    assert "Test - OSINT report" in txt
    assert "Target    : mario" in txt
    assert "https://github.com/mario" in txt
    assert "Results   : 5" in txt
    one = render_job(scan, scan.jobs[1], "Test", include_logs=True)
    assert "Blackbird" in one and "Maigret" not in one and "Log:" in one
    assert filename("Test", scan, scan.jobs[0]).startswith("test-username-mario-maigret-")


def test_file_report_uses_original_name(tmp_path):
    path = make_upload(tmp_path, "relazione finale.pdf", b"%PDF-1.4\n")

    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan("relazione finale.pdf", "file", ["filehash"], {}, input_path=path)
        await wait_done(scan)
        return scan

    scan = asyncio.run(go())
    txt = render_scan(scan, "Test")
    assert "Type      : File" in txt and "Target    : relazione finale.pdf" in txt and "SHA-256" in txt
    assert filename("Test", scan).startswith("test-file-relazione-finale.pdf-")


def test_registry_shape():
    ids = list(REGISTRY)
    assert ids[:6] == ["maigret", "blackbird", "holehe", "email_basic", "ignorant", "phoneinfoga"]
    assert "sherlock" not in REGISTRY and "subdomains" not in REGISTRY and "phone" not in REGISTRY
    for tool in REGISTRY.values():
        pub = tool.public()
        assert pub["accepts"] and pub["description"]
    for t in ("username", "email", "domain", "phone", "file", "repo"):
        assert any(t in tool.accepts for tool in REGISTRY.values())
    # no obvious duplicate: a single tool for every "username only" purpose
    # (Instaloader and Toutatis take a username too, but they read Instagram in depth instead of searching many sites)
    assert [t.id for t in REGISTRY.values() if t.accepts == ("username",)] == ["maigret", "instaloader", "toutatis"]


# ------------------------------------------------------------------ built-in tool parsers
def test_parse_rdap_domain():
    data = {
        "ldhName": "ESEMPIO.IT",
        "status": ["client transfer prohibited"],
        "events": [
            {"eventAction": "registration", "eventDate": "2001-05-04T10:00:00Z"},
            {"eventAction": "expiration", "eventDate": "2027-05-04T10:00:00Z"},
            {"eventAction": "last update of RDAP database", "eventDate": "2026-11-12T00:00:00Z"},
        ],
        "nameservers": [{"ldhName": "NS1.EXAMPLE.NET"}],
        "secureDNS": {"delegationSigned": True},
        "entities": [
            {
                "roles": ["registrar"],
                "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "Registrar Srl"], ["email", {}, "text", "abuse@reg.it"]]],
                "entities": [{"roles": ["abuse"], "vcardArray": ["vcard", [["fn", {}, "text", "Abuse Team"]]]}],
            }
        ],
    }
    rows = {(label, group): value for label, value, group in parse_domain(data)}
    assert rows[("Domain", "Domain")] == "esempio.it"
    assert rows[("Registered", "Dates")] == "2001-05-04"
    assert ("Last changed", "Dates") not in rows
    assert ("ns1.example.net", "Nameserver") in rows
    assert rows[("DNSSEC", "Domain")] == "enabled"
    assert rows[("Registrar", "Contacts")] == "Registrar Srl (abuse@reg.it)"
    assert rows[("Abuse contact", "Contacts")] == "Abuse Team"


def test_parse_whois_text():
    text = "% comment\nDomain: esempio.it\nStatus: ok\nStatus: ok\n\nCreated: 2001-01-01\n>>> end\n"
    assert parse_whois_text(text) == [("Domain", "esempio.it"), ("Status", "ok"), ("Created", "2001-01-01")]


def test_parse_gravatar():
    data = {"entry": [{"displayName": "Mario", "accounts": [{"name": "GitHub", "url": "https://github.com/mario"}], "urls": [{"title": "Blog", "value": "https://m.it"}]}]}
    got = parse_gravatar_profile(data)
    assert ("Display name", "Mario", None) in got
    assert ("GitHub", None, "https://github.com/mario") in got
    assert parse_gravatar_profile({}) == []


# ------------------------------------------------------------------ TruffleHog (repository secrets)
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://github.com/Acme/Site", "https://github.com/Acme/Site"),
        ("github.com/acme/site.git", "https://github.com/acme/site"),
        ("https://www.github.com/acme/site/tree/main/src", "https://github.com/acme/site"),
        ("git@github.com:acme/site.git", "https://github.com/acme/site"),
        ("github.com/acme", "https://github.com/acme"),
        ("http://git.example.org/group/sub/repo.git", "https://git.example.org/group/sub/repo"),
    ],
)
def test_normalize_repo(raw, expected):
    assert normalize_target("repo", raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["file:///etc", "ssh://github.com/a/b", "https://user:pw@github.com/a/b", "https://localhost/a/b", "gitlab.com/onlyowner", "https://github.com/", "github.com/-rf/x"],
)
def test_normalize_repo_rejects(raw):
    with pytest.raises(ValueError):
        normalize_target("repo", raw)


def test_trufflehog_helpers():
    from app.tools.trufflehog import file_link, mask_secret

    assert mask_secret("AKIAEXAMPLEKEY0001") == "AKIA…01 (18 characters)"
    assert mask_secret("short") == "sh… (5 characters)"
    assert "multi-line" in mask_secret("-----BEGIN KEY-----\nabc\n-----END KEY-----")
    assert file_link("https://github.com/a/b.git", "abc", "x/y z.py", 4) == "https://github.com/a/b/blob/abc/x/y%20z.py#L4"
    assert file_link("https://gitlab.com/g/s/r", "abc", "f", None) == "https://gitlab.com/g/s/r/-/blob/abc/f"
    assert file_link("https://git.example.org/a/b", "abc", "f", 1) is None


def run_trufflehog(tmp_path, target, options=None):
    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan(target, "repo", ["trufflehog"], {"trufflehog": options or {}})
        await wait_done(scan)
        return scan

    return asyncio.run(go()).jobs[0]


def test_trufflehog_repo_scan(tmp_path):
    job = run_trufflehog(tmp_path, "https://github.com/acme/site")
    assert job.status == "done", job.error
    assert job.summary == "3 secrets: 1 verified, 1 not checkable, 1 unverified"
    # verified first, duplicates dropped
    assert [f.group for f in job.findings] == ["Verified secrets", "Verification failed", "Unverified secrets"]
    aws = job.findings[0]
    assert aws.label == "AWS · settings.py"
    assert "secret: AKIA…NG (38 characters)" in aws.value and "id: AKIAEXAMPLEKEY0001" in aws.value
    assert "author: dev@acme.example" in aws.value and "account: 123456789012" in aws.value
    assert "secret_hint" not in aws.value and "secret hint" not in aws.value
    assert aws.url == "https://github.com/acme/site/blob/0123456789abcdef/deploy/settings.py#L12"
    assert "verification error: rate limited" in job.findings[1].value
    # the raw secrets never reach the log
    logs = "\n".join(job.logs)
    assert "wJalrXUtnFEMIK7MDENG" not in logs and "xoxb-unverified" not in logs
    assert "[+] AWS (verified) in deploy/settings.py:12" in logs
    assert "[info] finished scanning" in logs
    args = next(l for l in job.logs if l.startswith("ARGS="))
    assert '"git", "https://github.com/acme/site"' in args and "--no-update" in args and "--json" in args


def test_trufflehog_org_verified_only_and_full_secrets(tmp_path):
    job = run_trufflehog(tmp_path, "https://github.com/acme", {"results": "verified", "secrets": "full"})
    assert job.status == "done", job.error
    assert [f.label for f in job.findings] == ["AWS · settings.py"]
    assert "secret: AKIAEXAMPLEKEY0001wJalrXUtnFEMIK7MDENG" in job.findings[0].value
    args = next(l for l in job.logs if l.startswith("ARGS="))
    assert '"github", "--org=acme"' in args and "--results=verified" in args


def test_trufflehog_offline_and_errors(tmp_path):
    job = run_trufflehog(tmp_path, "https://github.com/acme/site", {"verify": "no", "results": "verified"})
    args = next(l for l in job.logs if l.startswith("ARGS="))
    assert "--no-verification" in args and "--results" not in args
    assert len(job.findings) == 3  # "verified only" makes no sense without verification

    job = run_trufflehog(tmp_path / "b", "https://github.com/acme/missing")
    assert job.status == "error" and "repository not found" in job.error


# ------------------------------------------------------------------ Gitleaks (repository secrets)
def run_gitleaks(tmp_path, monkeypatch, target, options=None, repos=None):
    """Runs Gitleaks with a fake clone (no network) and, for organizations, a fake GitHub API."""
    from app.tools import gitleaks

    async def fake_clone(ctx, url, dest):
        ctx.log(f"$ git clone {url}")
        if url.endswith("/missing"):
            return "repository not found or private"
        dest.mkdir()
        (dest / "URL").write_text(url)
        return None

    async def fake_api(url, **kw):
        fake_api.calls.append((url, kw.get("headers", {})))
        if "/users/nobody/" in url:
            return 404, {"message": "Not Found"}
        return 200, repos or []

    fake_api.calls = []
    monkeypatch.setattr(gitleaks, "clone_repo", fake_clone)
    monkeypatch.setattr(gitleaks, "http_get_json", fake_api)

    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan(target, "repo", ["gitleaks"], {"gitleaks": options or {}})
        await wait_done(scan)
        return scan

    return asyncio.run(go()).jobs[0], fake_api.calls


def test_gitleaks_parse_report():
    from app.tools.gitleaks import parse_report

    items = [
        {"RuleID": "aws-access-token", "Secret": "AKIAEXAMPLEKEY000001", "File": "a/b.py", "StartLine": 3, "Commit": "c2" * 8, "Author": "Dev", "Email": "d@x.io", "Date": "2024-05-01T10:00:00Z", "Message": "fix\nbody"},
        {"RuleID": "aws-access-token", "Secret": "AKIAEXAMPLEKEY000001", "File": "a/b.py", "StartLine": 1, "Commit": "c1" * 8},
        {"RuleID": "generic-api-key", "Secret": "zzz", "File": "x"},
        {"nothing": 1},
    ]
    got = parse_report(items, repo_url="https://github.com/a/b", full=False)
    assert len(got) == 2
    aws = got[0]
    assert aws["label"] == "aws-access-token · b.py"
    assert aws["value"].startswith("secret: AKIA…01 (20 characters); file: a/b.py:3; commit: c2c2c2c2c2 (in 2 commits)")
    assert "author: Dev <d@x.io>" in aws["value"] and "date: 2024-05-01" in aws["value"] and "commit message: fix" in aws["value"]
    assert aws["url"] == "https://github.com/a/b/blob/" + "c2" * 8 + "/a/b.py#L3"
    assert [r["rule"] for r in parse_report(items, repo_url="https://github.com/a/b", full=True, generic=False)] == ["aws-access-token"]
    assert parse_report({"not": "a list"}, repo_url="x", full=False) == []


def test_gitleaks_repo_scan(tmp_path, monkeypatch):
    job, _ = run_gitleaks(tmp_path, monkeypatch, "https://github.com/acme/site")
    assert job.status == "done", job.error
    assert job.summary == "2 secrets in 2 files · aws-access-token 1, generic-api-key 1"
    assert [f.group for f in job.findings] == ["Secrets", "Secrets"]
    aws = job.findings[0]
    assert aws.label == "aws-access-token · settings.py"
    assert "secret: AKIA…01 (20 characters)" in aws.value and "(in 2 commits)" in aws.value
    assert aws.url == "https://github.com/acme/site/blob/bbbbbbbbbbbbbbbb/deploy/settings.py#L12"
    logs = "\n".join(job.logs)
    assert "AKIAEXAMPLEKEY000001" not in logs and "s3cr3tvalue" not in logs
    args = next(l for l in job.logs if l.startswith("ARGS="))
    assert '"git"' in args and "--ignore-gitleaks-allow" in args and '"--exit-code", "0"' in args and '"json"' in args
    # the clone and the report are deleted right after the scan
    assert not list((tmp_path / "tmp").rglob("repo-*")) and not list((tmp_path / "tmp").rglob("report-*.json"))


def test_gitleaks_options_and_errors(tmp_path, monkeypatch):
    job, _ = run_gitleaks(tmp_path, monkeypatch, "https://github.com/acme/site", {"generic": "no", "secrets": "full"})
    assert [f.label for f in job.findings] == ["aws-access-token · settings.py"]
    assert "secret: AKIAEXAMPLEKEY000001" in job.findings[0].value

    job, _ = run_gitleaks(tmp_path / "b", monkeypatch, "https://github.com/acme/clean")
    assert job.status == "done" and job.summary == "No secrets found" and not job.findings

    job, _ = run_gitleaks(tmp_path / "c", monkeypatch, "https://github.com/acme/missing")
    assert job.status == "error" and "acme/missing could not be downloaded: repository not found or private" in job.error

    job, _ = run_gitleaks(tmp_path / "d", monkeypatch, "https://gitlab.com/acme/broken")
    assert job.status == "error" and "could not scan acme/broken" in job.error


def test_gitleaks_organization(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "tok123")
    repos = [
        {"html_url": "https://github.com/acme/site", "size": 10},
        {"html_url": "https://github.com/acme/forked", "size": 10, "fork": True},
        {"html_url": "https://github.com/acme/empty", "size": 0},
        {"html_url": "https://github.com/acme/missing", "size": 5},
        {"html_url": "https://github.com/acme/clean", "size": 5},
    ]
    job, calls = run_gitleaks(tmp_path, monkeypatch, "https://github.com/acme", {"repos": "10"}, repos=repos)
    assert job.status == "done", job.error
    assert job.summary == "2 secrets in 1 of 3 repositories (1 not scanned) · aws-access-token 1, generic-api-key 1"
    assert {f.group for f in job.findings} == {"acme/site"}
    assert "/users/acme/repos?" in calls[0][0] and calls[0][1]["Authorization"] == "Bearer tok123"
    logs = "\n".join(job.logs)
    assert "3 public repositories to scan (2 forks or empty skipped)" in logs and "Not scanned: acme/missing" in logs
    assert "tok123" not in logs

    job, _ = run_gitleaks(tmp_path / "b", monkeypatch, "https://github.com/acme", {"forks": "yes", "repos": "10"}, repos=repos[:2])
    assert {f.group for f in job.findings} == {"acme/site", "acme/forked"}

    job, _ = run_gitleaks(tmp_path / "c", monkeypatch, "https://github.com/nobody")
    assert job.status == "error" and "No GitHub organization or user named \"nobody\"" in job.error


# ------------------------------------------------------------------ Instaloader (Instagram)
def run_instaloader(tmp_path, target, options=None, monkeypatch=None, session=None):
    if monkeypatch is not None:
        if session:
            monkeypatch.setenv("INSTAGRAM_SESSIONID", session)
        else:
            monkeypatch.delenv("INSTAGRAM_SESSIONID", raising=False)

    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan(target, "username", ["instaloader"], {"instaloader": options or {}})
        await wait_done(scan)
        return scan

    return asyncio.run(go()).jobs[0]


def test_instaloader_profile_and_posts(tmp_path, monkeypatch):
    job = run_instaloader(tmp_path, "@Acme.Shop", monkeypatch=monkeypatch)
    assert job.status == "done", job.error
    assert job.summary == "@acme.shop: 12.345 followers, 3 posts read, from 2024-05-01 to 2024-05-03"
    by = {}
    for f in job.findings:
        by.setdefault(f.group, []).append(f)
    hl = {f.label: f for f in by["Highlights"]}
    assert hl["Full name"].value == "Acme Shop" and hl["Followers"].value == "12.345"
    assert hl["Account"].value == "verified, business" and hl["Category"].value == "Shopping & retail"
    assert hl["Link in bio"].url == "https://acme.example/shop"
    assert "info@acme.example" in hl["Biography"].value
    account = by["Profiles"][0]
    assert account.label == "Instagram" and account.url == "https://www.instagram.com/acme.shop/"
    assert "username: acme.shop" in account.value

    posts = by["Posts"]
    assert [p.url for p in posts] == [f"https://www.instagram.com/p/{c}/" for c in ("CpostA3", "CpostB2", "CpostC1")]
    assert posts[0].label == "2024-05-03 10:30 UTC · photo"
    assert "pinned" in posts[0].value and "tagged: @giulia.b, @mario.rossi" in posts[0].value
    assert "900 views" in posts[1].value
    assert "image description: Photo by Acme" in posts[2].value  # no caption: the description stands in
    assert "place" not in posts[0].value  # places need a session

    people = [(f.label, f.value) for f in by["Tagged and mentioned accounts"]]
    assert people[0] == ("@mario.rossi", "username: mario.rossi; tagged in 2 posts; mentioned in 1 post")
    assert ("@acme.studio", "username: acme.studio; mentioned in the bio") in people
    assert all(label != "@acme.shop" for label, _ in people)  # the owner is not a contact of itself
    tags = {f.label: f.value for f in by["Hashtags"]}
    assert tags["#handmade"] == "in 2 posts" and tags["#milano"] == "in 1 post"
    assert "Places" not in by
    logs = "\n".join(job.logs)
    assert "[+] Profile @acme.shop: 12.345 followers, 3 posts" in logs and '"type"' not in logs
    assert job.logs[0].endswith("acme.shop 12")


def test_instaloader_session_places_and_profile_only(tmp_path, monkeypatch):
    job = run_instaloader(tmp_path, "acme.shop", {"posts": "50"}, monkeypatch, session="123%3Agood")
    assert job.status == "done", job.error
    places = [f for f in job.findings if f.group == "Places"]
    assert [(f.label, f.value) for f in places] == [("Milano, Italy", "2 posts; coordinates: 45.4642, 9.19")]
    assert places[0].url.startswith("https://www.openstreetmap.org/?mlat=45.4642&mlon=9.19")
    assert "[i] Logged in as @spy.account" in job.logs
    assert "123%3Agood" not in "\n".join(job.logs)

    job = run_instaloader(tmp_path / "b", "acme.shop", {"posts": "0"}, monkeypatch, session="expired")
    assert job.status == "done" and job.summary == "@acme.shop: 12.345 followers"
    assert not any(f.group == "Posts" for f in job.findings)
    assert any("session not used" in l for l in job.logs)


def test_instaloader_private_limited_and_missing(tmp_path, monkeypatch):
    job = run_instaloader(tmp_path, "secret.user", monkeypatch=monkeypatch)
    assert job.status == "done" and job.summary == "@secret.user: 12.345 followers, 0 posts read, private"
    assert any("Private profile" in l for l in job.logs)

    job = run_instaloader(tmp_path / "b", "busy.user", monkeypatch=monkeypatch)
    assert job.status == "done" and job.summary.endswith("1 post read, from 2024-05-03 to 2024-05-03, stopped early")
    assert [f.label for f in job.findings if f.group == "Posts"] == ["2024-05-03 10:30 UTC · photo"]

    job = run_instaloader(tmp_path / "c", "ghost", monkeypatch=monkeypatch)
    assert job.status == "done" and job.summary == "No Instagram profile with this username" and not job.findings

    job = run_instaloader(tmp_path / "d", "needlogin", monkeypatch=monkeypatch)
    assert job.status == "error" and "INSTAGRAM_SESSIONID" in job.error

    job = run_instaloader(tmp_path / "e", "mario-rossi", monkeypatch=monkeypatch)
    assert job.status == "done" and job.summary == "Not a valid Instagram username"
    assert not any(l.startswith("$ ") for l in job.logs)  # nothing was run


# ------------------------------------------------------------------ Toutatis (Instagram contacts)
def run_toutatis(tmp_path, target, monkeypatch, session=None):
    if session:
        monkeypatch.setenv("INSTAGRAM_SESSIONID", session)
    else:
        monkeypatch.delenv("INSTAGRAM_SESSIONID", raising=False)

    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan(target, "username", ["toutatis"], {})
        await wait_done(scan)
        return scan

    return asyncio.run(go()).jobs[0]


def test_toutatis_account_and_contacts(tmp_path, monkeypatch):
    job = run_toutatis(tmp_path, "@Acme.Shop", monkeypatch, session="123%3Agood")
    assert job.status == "done", job.error
    assert job.summary == "@acme.shop: 12.345 followers, public email and phone, masked email and phone"
    by = {}
    for f in job.findings:
        by.setdefault(f.group, []).append(f)
    hl = {f.label: f for f in by["Highlights"]}
    assert hl["User ID"].value == "4242" and hl["Followers"].value == "12.345"
    assert hl["Account"].value == "verified, business" and hl["Other"].value == "WhatsApp linked"
    assert hl["Link in bio"].url == "https://acme.example/shop"
    contacts = {f.label: f.value for f in by["Contacts"]}
    assert contacts["Public email"] == "info@acme.example"
    assert contacts["Public phone"] == "+39 333 123 4567 (IT)"
    assert contacts["Address"] == "Milano"
    assert contacts["Masked email"] == "i**o@a**e.example" and contacts["Masked phone"] == "+39 *** ****67"
    account = by["Profiles"][0]
    assert account.label == "Instagram" and account.url == "https://www.instagram.com/acme.shop/"
    assert account.value == "username: acme.shop; full name: Acme Shop; user id: 4242; email: info@acme.example"
    logs = "\n".join(job.logs)
    assert "[+] Account @acme.shop: 12.345 followers, user ID 4242" in logs and '"type"' not in logs
    assert "123%3Agood" not in logs
    assert job.logs[0].endswith("toutatis-check acme.shop")


def test_toutatis_without_session_and_failures(tmp_path, monkeypatch):
    # No session: only the masked contacts, with a hint about INSTAGRAM_SESSIONID.
    job = run_toutatis(tmp_path, "acme.shop", monkeypatch)
    assert job.status == "done" and job.summary == "account data not read (session), masked email and phone"
    assert {f.group for f in job.findings} == {"Contacts"}
    assert any("Without INSTAGRAM_SESSIONID" in l for l in job.logs)

    job = run_toutatis(tmp_path / "b", "acme.shop", monkeypatch, session="expired")
    assert job.status == "done" and job.summary.startswith("account data not read")
    assert any("did not accept INSTAGRAM_SESSIONID" in l for l in job.logs)

    job = run_toutatis(tmp_path / "c", "quiet.user", monkeypatch, session="123%3Agood")
    assert job.status == "done" and job.summary == "@quiet.user: 10 followers"
    assert {f.label: f.value for f in job.findings}["Account"] == "private"

    job = run_toutatis(tmp_path / "d", "busy.user", monkeypatch, session="123%3Agood")
    assert job.status == "done" and job.summary == "account data not read (session), masked email and phone"
    assert any("limiting the requests" in l for l in job.logs)

    job = run_toutatis(tmp_path / "e", "ghost", monkeypatch, session="123%3Agood")
    assert job.status == "done" and job.summary == "No Instagram profile with this username" and not job.findings

    job = run_toutatis(tmp_path / "f", "quiet.user", monkeypatch)
    assert job.status == "done" and job.summary == "No masked contacts shown; set INSTAGRAM_SESSIONID for the account data"

    # No session and an "ok" answer without masked contacts: not an error, and the log says what came back.
    job = run_toutatis(tmp_path / "h", "open.user", monkeypatch)
    assert job.status == "done", job.error
    assert job.summary == "No masked contacts shown; set INSTAGRAM_SESSIONID for the account data"
    assert "[-] No masked email or phone: no masked email or phone in the answer (status: ok; fields: email_sent, lookup_source, status)" in job.logs
    assert not any("exited with an error" in l for l in job.logs)

    job = run_toutatis(tmp_path / "i", "open.user", monkeypatch, session="expired")
    assert job.status == "done" and job.summary == "No masked contacts shown; INSTAGRAM_SESSIONID was not accepted"

    # Masked contacts nested inside "user" are found too.
    job = run_toutatis(tmp_path / "j", "deep.user", monkeypatch)
    assert job.status == "done" and job.summary == "account data not read (session), masked email"
    assert {f.label: f.value for f in job.findings} == {"Masked email": "d**p@g***l.com"}

    job = run_toutatis(tmp_path / "g", "mario-rossi", monkeypatch)
    assert job.status == "done" and job.summary == "Not a valid Instagram username"
    assert not any(l.startswith("$ ") for l in job.logs)  # nothing was run


# ------------------------------------------------------------------ Photon
def run_photon(tmp_path, target, options=None):
    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan(target, "domain", ["photon"], {"photon": options or {}})
        await wait_done(scan)
        return scan

    return asyncio.run(go()).jobs[0]


def test_photon_parse_helpers():
    from app.tools.photon import is_social, parse_intel, parse_keys, site_root

    intel = parse_intel([
        "https://a.it:EMAIL:Mario@A.it",
        "https://a.it/x:EMAIL:mario@a.it",
        "http://a.it:8080/p:IPV4:1.2.3.4",
        "IPV6:::1",
        "https://www.instagram.com/mario",
        "rubbish",
    ])
    assert {(e["kind"], e["value"]) for e in intel} == {("EMAIL", "mario@a.it"), ("IPV4", "1.2.3.4"), ("IPV6", "::1"), ("SOCIAL", "https://www.instagram.com/mario")}
    email = next(e for e in intel if e["kind"] == "EMAIL")
    assert email["pages"] == ["https://a.it", "https://a.it/x"]
    assert next(e for e in intel if e["kind"] == "IPV4")["pages"] == ["http://a.it:8080/p"]
    assert parse_keys(["https://a.it/app.js: abc", "https://a.it: abc", "solo"]) == [
        {"value": "abc", "pages": ["https://a.it", "https://a.it/app.js"]},
        {"value": "solo", "pages": []},
    ]
    assert is_social("https://www.linkedin.com/company/acme") and is_social("https://m.facebook.com/acme")
    assert not is_social("https://www.facebook.com/sharer/sharer.php?u=x") and not is_social("https://twitter.com/")
    assert not is_social("https://notgithub.com/acme")
    assert site_root({"internal": ["http://a.it", "http://a.it/x"]}, "a.it") == "http://a.it/"
    assert site_root({}, "a.it") == "https://a.it/"


def test_photon_crawl(tmp_path):
    job = run_photon(tmp_path, "esempio.it")
    assert job.status == "done", job.error
    groups = {}
    for f in job.findings:
        groups.setdefault(f.group, []).append(f)
    assert list(groups) == [
        "Emails", "Social profiles", "Possible keys", "Other data in the pages", "Links in the text",
        "Pages with parameters", "JavaScript endpoints", "Files", "JavaScript files", "robots.txt", "External links", "Pages",
    ]
    info = groups["Emails"][0]
    assert info.label == "info@esempio.it" and info.value == "on esempio.it and 1 more page" and info.url == "https://esempio.it"
    assert groups["Emails"][1].label == "vendite@esempio.it" and groups["Emails"][1].url == "https://esempio.it/contatti"
    assert [f.url for f in groups["Social profiles"]] == ["https://github.com/esempio", "https://www.instagram.com/esempio_shop"]
    key = groups["Possible keys"][0]
    assert key.label == "AIza…00 (35 characters)" and key.value == "on esempio.it/app.js and 1 more page"
    data = {f.label: f for f in groups["Other data in the pages"]}
    assert data["93.184.216.34"].value == "IPv4 address · on esempio.it:8443/x"
    assert "4111…11 (16 characters)" in data and data["4111…11 (16 characters)"].value.startswith("Card number")
    # a link written in the text that is already a page of the site is not repeated
    assert [f.label for f in groups["Links in the text"]] == ["https://cdn.partner.example/promo"]
    assert groups["Pages with parameters"][0].value == "parameters: id, lang"
    assert {f.label: f.url for f in groups["JavaScript endpoints"]} == {
        "/api/v1/ordini": "https://esempio.it/api/v1/ordini",
        "https://api.esempio.example/v2/users": "https://api.esempio.example/v2/users",
    }
    assert {f.label: f.url for f in groups["Files"]} == {"listino.pdf": "https://esempio.it/docs/listino.pdf", "logo.png": "https://esempio.it/img/logo.png"}
    # share buttons are neither profiles nor kept as external links; profiles are not repeated there
    assert [f.label for f in groups["External links"]] == ["partner.example", "facebook.com/sharer/sharer.php?u=https://esempio.it"]
    assert len(groups["Pages"]) == 4
    assert job.summary == "4 pages, 2 emails, 2 social profiles, 1 possible key, 2 files, 2 endpoints"
    logs = "\n".join(job.logs)
    args = next(l for l in job.logs if l.startswith("ARGS="))
    assert '"-u", "esempio.it"' in args and '"-l", "2"' in args and '"--keys"' in args and '"-e", "json"' in args
    assert "v1.3.2" not in logs and "-" * 50 not in logs  # banner and separators hidden
    assert "[i] 1 pages could not be read." in logs
    assert "AIzaSyD3xampleKey" not in "\n".join(f"{f.label} {f.value}" for f in job.findings)


def test_photon_options_http_and_errors(tmp_path):
    job = run_photon(tmp_path, "plain.esempio.it", {"level": "1", "keys": "no", "secrets": "full"})
    assert job.status == "done", job.error
    args = next(l for l in job.logs if l.startswith("ARGS="))
    assert '"-l", "1"' in args and "--keys" not in args
    assert not [f for f in job.findings if f.group == "Possible keys"]
    assert any(f.label == "4111111111111111" for f in job.findings)
    files = {f.label: f.url for f in job.findings if f.group == "Files"}
    assert files["listino.pdf"] == "http://plain.esempio.it/docs/listino.pdf"

    job = run_photon(tmp_path / "b", "empty.esempio.it")
    assert job.status == "done" and job.summary == "Nothing found on empty.esempio.it" and not job.findings

    job = run_photon(tmp_path / "c", "down.esempio.it")
    assert job.status == "error" and "could not reach the website of down.esempio.it" in job.error

    job = run_photon(tmp_path / "d", "crash.esempio.it")
    assert job.status == "error" and "stopped with an error (code 1)" in job.error

    with pytest.raises(ValueError):
        REGISTRY["photon"].clean_options({"level": "9"})


# ------------------------------------------------------------------ SpiderFoot
def run_spiderfoot(tmp_path, target, kind, options=None, monkeypatch=None, keys=None):
    if monkeypatch is not None:
        monkeypatch.setenv("SPIDERFOOT_API_KEYS", keys or "")
        monkeypatch.delenv("NUMVERIFY_API_KEY", raising=False)

    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan(target, kind, ["spiderfoot"], {"spiderfoot": options or {}})
        await wait_done(scan)
        return scan

    return asyncio.run(go()).jobs[0]


def test_spiderfoot_api_keys_and_modules():
    from app.tools.spiderfoot import module_list, parse_api_keys, spiderfoot_config

    keys = parse_api_keys(
        "haveibeenpwned=K1, snov=id1:sec2\nintelx=K3 dehashed=me@x.it:K2 unknown=K4 hunter= emailrep",
        numverify_key="NV",
    )
    assert keys == {
        "sfp_haveibeenpwned": {"api_key": "K1"},
        "sfp_snov": {"api_key_client_id": "id1", "api_key_client_secret": "sec2"},
        "sfp_intelx": {"api_key": "K3"},  # the host is optional
        "sfp_numverify": {"api_key": "NV"},  # PhoneInfoga's key
    }
    assert parse_api_keys("intelx=free.intelx.io:K3")["sfp_intelx"] == {"base_url": "free.intelx.io", "api_key": "K3"}
    assert parse_api_keys("numverify=MINE", numverify_key="NV")["sfp_numverify"] == {"api_key": "MINE"}
    assert parse_api_keys(None) == {} and parse_api_keys("") == {} and parse_api_keys("snov=onlyid") == {}

    assert module_list("username", True, {}) == ["sfp_accounts", "sfp_github", "sfp_keybase", "sfp_wikipediaedits"]
    assert "sfp_accounts" not in module_list("username", False, {})
    assert "sfp_accounts" not in module_list("domain", True, {})  # not for domains
    email = module_list("email", True, keys)
    assert email[-2:] == ["sfp_haveibeenpwned", "sfp_intelx"] and "sfp_numverify" not in email and "sfp_snov" not in email
    assert module_list("domain", True, keys)[-3:] == ["sfp_haveibeenpwned", "sfp_intelx", "sfp_snov"]
    assert module_list("phone", True, keys)[-3:] == ["sfp_haveibeenpwned", "sfp_intelx", "sfp_numverify"]
    # no DNS or infrastructure modules
    for kind in ("username", "email", "phone", "domain"):
        assert not any(m.startswith(("sfp_dns", "sfp_portscan", "sfp_tool_")) for m in module_list(kind, True, keys))

    cfg = spiderfoot_config(keys)
    assert cfg["sfp_snov:api_key_client_secret"] == "sec2" and cfg["sfp_wikileaks:daysback"] == "0"


def test_spiderfoot_build_finding():
    from app.tools.spiderfoot import build_finding

    def f(etype, data, module="sfp_x", source="mario", full=False):
        return build_finding({"type": etype, "data": data, "module": module, "source": source}, "mario", full=full)

    assert f("USERNAME", "Mario") is None  # the target itself
    assert f("IP_ADDRESS", "1.2.3.4") is None and f("RAW_RIR_DATA", "{json}") is None
    acc = f("ACCOUNT_EXTERNAL_OWNED", "Reddit (Category: social)\n<SFURL>https://www.reddit.com/user/mario</SFURL>", "sfp_accounts")
    assert acc == {"group": "Accounts", "label": "Reddit (Category: social)", "value": "reddit.com/user/mario · accounts", "url": "https://www.reddit.com/user/mario"}
    im = f("ACCOUNT_EXTERNAL_OWNED", "Skype (Instant Messenger)\nmario.rossi", "sfp_gravatar")
    assert im["label"] == "Skype (Instant Messenger)" and im["value"] == "mario.rossi · gravatar" and im["url"] is None
    assert f("RAW_RIR_DATA", "Possible full name: Mario Rossi", "sfp_github")["label"] == "Mario Rossi"
    breach = f("EMAILADDR_COMPROMISED", "mario@x.it [LinkedIn]", "sfp_haveibeenpwned")
    assert breach["group"] == "Leaks and breaches" and breach["label"] == "LinkedIn" and breach["value"].startswith("mario@x.it · ")
    pw = f("PASSWORD_COMPROMISED", "mario@x.it:hunter22 [Combo]", "sfp_dehashed")
    assert "hunter22" not in pw["label"] and pw["label"].startswith("mario@x.it: ") and "Combo" in pw["value"]
    key = f("PGP_KEY", "-----BEGIN PGP PUBLIC KEY BLOCK-----\nxyz", "sfp_pgp", source="mario@x.it")
    assert key["label"] == "PGP public key of mario@x.it" and key["url"].startswith("https://keyserver.ubuntu.com/")
    repo = f("PUBLIC_CODE_REPO", "Name: tool\nURL: https://github.com/mario/tool\nDescription: A tool", "sfp_github")
    assert repo == {"group": "Code repositories", "label": "tool", "value": "A tool · github", "url": "https://github.com/mario/tool"}
    geo = f("GEOINFO", "Milano", "sfp_keybase", source="mario_k")
    assert geo["group"] == "Places" and geo["value"] == "Location of mario_k · keybase"


def test_spiderfoot_username(tmp_path, monkeypatch):
    job = run_spiderfoot(tmp_path, "mario.rossi", "username", monkeypatch=monkeypatch)
    assert job.status == "done", job.error
    args = next(l for l in job.logs if l.startswith("ARGS="))
    assert '"--kind", "username"' in args and '"--target", "mario.rossi"' in args
    assert '"sfp_accounts,sfp_github,sfp_keybase,sfp_wikipediaedits"' in args
    groups = {}
    for f in job.findings:
        groups.setdefault(f.group, []).append(f)
    assert set(groups) == {"Accounts", "People", "Places", "Code repositories", "Wikipedia edits", "PGP keys"}
    assert not any(f.label == "mario.rossi" and f.group == "Usernames" for f in job.findings)
    assert groups["People"][0].label == "Mario Rossi"
    assert groups["PGP keys"][0].label == "PGP public key of mario@esempio.it"
    assert job.summary == "2 accounts, 1 name"
    logs = "\n".join(job.logs)
    assert "Failed to connect" not in logs and "[i] 2 requests got no answer" in logs
    assert "[!] sfp_keybase: Unexpected reply from Keybase: None" in logs
    assert "2026-12-21 12:00:03,000" not in logs and "Scan [AB12] completed." in logs  # timestamps removed
    assert "[+] ACCOUNT_EXTERNAL_OWNED (accounts): GitHub (Category: coding) https://github.com/mario.rossi" in logs
    assert '"_fetchtimeout": "10"' in next(l for l in job.logs if l.startswith("CONFIG="))
    assert "spiderfoot" in next(l for l in job.logs if l.startswith("DATA="))


def test_spiderfoot_email_keys_and_masking(tmp_path, monkeypatch):
    job = run_spiderfoot(tmp_path, "mario@esempio.it", "email", {"accounts": "skip"}, monkeypatch, keys="haveibeenpwned=SECRETKEY,intelx=K2")
    assert job.status == "done", job.error
    args = next(l for l in job.logs if l.startswith("ARGS="))
    assert "sfp_accounts" not in args and "sfp_haveibeenpwned,sfp_intelx" in args
    assert "SECRETKEY" not in args  # keys travel in the environment, not on the command line
    leaks = [f for f in job.findings if f.group == "Leaks and breaches"]
    assert [f.label for f in leaks][:1] == ["Adobe"] and len(leaks) == 3
    assert "Password123!" not in "\n".join(f"{f.label} {f.value}" for f in job.findings)
    assert "Password123!" not in "\n".join(l for l in job.logs if not l.startswith("CONFIG="))
    assert any(f.label == "mario" and f.group == "Usernames" for f in job.findings)
    assert any(f.group == "Emails" and f.value.startswith("Disposable") for f in job.findings)
    assert job.summary == "3 leaks, 1 email, 1 username"


def test_spiderfoot_phone_domain_and_errors(tmp_path, monkeypatch):
    job = run_spiderfoot(tmp_path, "+393331234567", "phone", monkeypatch=monkeypatch)
    assert job.status == "done", job.error
    assert {f.label for f in job.findings} == {"TIM", "Italy"} and job.summary == "1 phone detail"
    assert "sfp_accounts" not in next(l for l in job.logs if l.startswith("ARGS="))

    job = run_spiderfoot(tmp_path / "b", "esempio.it", "domain", monkeypatch=monkeypatch)
    assert job.status == "done" and job.summary == "Nothing found" and not job.findings

    job = run_spiderfoot(tmp_path / "c", "crash.esempio.it", "domain", monkeypatch=monkeypatch)
    assert job.status == "error" and "list of Internet domains" in job.error

    job = run_spiderfoot(tmp_path / "d", "broken.esempio.it", "domain", monkeypatch=monkeypatch)
    assert job.status == "error" and "stopped with an error (code 1)" in job.error
