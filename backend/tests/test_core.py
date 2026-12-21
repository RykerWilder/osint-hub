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
from app.tools.ip_lookup import parse_ipwho, parse_rdap_ip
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
        ("ip", "[2001:4860:4860::8888]", "2001:4860:4860::8888"),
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
        ("ip", "10.0.0.1"),
        ("ip", "127.0.0.1"),
        ("ip", "999.1.1.1"),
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
    assert ids[:7] == ["maigret", "blackbird", "holehe", "email_basic", "ghunt", "ignorant", "phoneinfoga"]
    assert "sherlock" not in REGISTRY and "subdomains" not in REGISTRY and "phone" not in REGISTRY
    for tool in REGISTRY.values():
        pub = tool.public()
        assert pub["accepts"] and pub["description"]
    for t in ("username", "email", "domain", "ip", "phone", "file", "repo"):
        assert any(t in tool.accepts for tool in REGISTRY.values())
    # no obvious duplicate: a single tool for every "username only" purpose
    # (Instaloader takes a username too, but it reads one platform in depth instead of searching many)
    assert [t.id for t in REGISTRY.values() if t.accepts == ("username",)] == ["maigret", "instaloader"]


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


def test_parse_ip_data():
    geo = {
        "city": "Milano", "region": "Lombardia", "country": "Italia",
        "latitude": 45.46, "longitude": 9.19,
        "connection": {"asn": 3269, "org": "Telecom Italia", "isp": "TIM", "domain": "tim.it"},
        "timezone": {"id": "Europe/Rome"},
    }
    rows = {label: (value, url) for label, value, url, _ in parse_ipwho(geo)}
    assert rows["Approximate location"][0] == "Milano, Lombardia, Italia"
    assert rows["ASN"][0] == "AS3269"
    assert "openstreetmap.org" in rows["Coordinates"][1]
    rdap = {"name": "TIM-NET", "startAddress": "1.0.0.0", "endAddress": "1.0.0.255", "cidr0_cidrs": [{"v4prefix": "1.0.0.0", "length": 24}], "country": "IT"}
    got = {l: v for l, v, _ in parse_rdap_ip(rdap)}
    assert got["CIDR"] == "1.0.0.0/24" and got["Range"] == "1.0.0.0 - 1.0.0.255"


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


# ------------------------------------------------------------------ GHunt (Google account)
def _ghunt_creds(token="aas_et/good"):
    import base64
    import json

    data = {"cookies": {"SID": "x"}, "osids": {"cloudconsole": "x"}, "android": {"master_token": token, "authorization_tokens": {}}}
    return base64.b64encode(json.dumps(data).encode()).decode()


def run_ghunt(tmp_path, target, options=None, monkeypatch=None, creds=None, home=None):
    if monkeypatch is not None:
        if creds:
            monkeypatch.setenv("GHUNT_CREDS", creds)
        else:
            monkeypatch.delenv("GHUNT_CREDS", raising=False)
        monkeypatch.setenv("GHUNT_HOME", str(home or tmp_path / "no-ghunt-home"))

    async def go():
        m = make_manager(tmp_path)
        scan = await m.create_scan(target, "email", ["ghunt"], {"ghunt": options or {}})
        await wait_done(scan)
        return scan

    return asyncio.run(go()).jobs[0]


def test_ghunt_full_account(tmp_path, monkeypatch):
    job = run_ghunt(tmp_path, "Jane.Doe@gmail.com", {"events": "10"}, monkeypatch, creds=_ghunt_creds())
    assert job.status == "done", job.error
    assert job.summary == "Google account found, Play Games profile, Maps contributions, public calendar (3 events)"
    by = {}
    for f in job.findings:
        by.setdefault(f.group, []).append(f)
    acc = {f.label: f for f in by["Google account"]}
    assert acc["Gaia ID"].value == "108123456789012345678"
    assert acc["Profile picture"].value == "custom" and acc["Profile picture"].url.startswith("https://lh3.")
    assert acc["Last profile edit"].value == "2024-03-09 14:05 UTC"
    assert acc["Account type"].value == "personal"
    assert acc["Active Google services"].value == "Youtube, Gmail"
    assert [f.value for f in by["Google account"] if f.label == "User type"] == ["GOOGLE_USER: The user is a Google user.", "UNKNOWN_TYPE"]
    profiles = {f.label: f for f in by["Profiles"]}
    assert profiles["Google"].value == "email: jane.doe@gmail.com; gaia id: 108123456789012345678"
    assert profiles["Google Play Games"].value == "username: JaneDoe"
    assert profiles["Google Maps"].url == "https://www.google.com/maps/contrib/108123456789012345678/reviews"

    games = {f.label: f.value for f in by["Play Games"]}
    assert games["Player"] == "username: JaneDoe; player ID: g1234567890"
    assert games["Level"] == "42" and games["Achievements"] == "310"
    assert games["Last game played"] == "Chess Online (2024-06-01 20:00 UTC)"
    assert by["Google Maps"][0].value == "Reviews: 12, Ratings: 30, Photos: 4"  # zero counters are left out

    cal = {f.label: f for f in by["Google Calendar"]}
    assert cal["Public calendar"].url == "https://calendar.google.com/calendar/ical/jane.doe@gmail.com/public/basic.ics"
    assert cal["Time zone"].value == "Europe/Rome" and cal["Events"].value == "3"
    assert [f.value for f in by["Google Calendar"] if f.label == "Name used in events"] == ["name: Jane D.", "name: Jane Doe"]
    events = by["Calendar events"]
    assert [e.label for e in events] == ["2024-05-03 09:00 UTC · Team offsite", "2024-05-02 09:00 UTC · Dentist", "2024-05-01 09:00 UTC · Gym"]
    assert events[0].value == "duration: 8 h"
    assert events[1].value == "duration: 1 h; place: Via Roma 1, Milano"

    logs = "\n".join(job.logs)
    assert "[+] Google account found: Gaia ID 108123456789012345678" in logs
    assert '"type"' not in logs and "aas_et" not in logs  # neither JSON nor the session in the log
    assert job.logs[0].endswith("jane.doe@gmail.com 10")


def test_ghunt_partial_accounts_and_missing(tmp_path, monkeypatch):
    creds = _ghunt_creds()
    job = run_ghunt(tmp_path, "plain@gmail.com", {"events": "0"}, monkeypatch, creds=creds)
    assert job.status == "done" and job.summary == "Google account found"
    assert {f.label: f.value for f in job.findings}["Profile picture"] == "default (none set)"
    assert any("Google blocked the Maps request" in l for l in job.logs)

    job = run_ghunt(tmp_path / "b", "broken@gmail.com", monkeypatch=monkeypatch, creds=creds)
    assert job.status == "done" and job.summary == "Google account found, 1 section not readable"
    assert any("Play Games could not be read: Play Games answered 500" in l for l in job.logs)

    job = run_ghunt(tmp_path / "c", "contact@example.com", monkeypatch=monkeypatch, creds=creds)
    assert job.status == "done" and job.summary == "Not a public Google account" and not job.findings

    job = run_ghunt(tmp_path / "d", "nobody@gmail.com", monkeypatch=monkeypatch, creds=creds)
    assert job.status == "done" and job.summary == "No Google account with this address" and not job.findings


def test_ghunt_sessions(tmp_path, monkeypatch):
    # No session anywhere: a clear error that explains how to log in.
    job = run_ghunt(tmp_path, "jane.doe@gmail.com", monkeypatch=monkeypatch)
    assert job.status == "error" and "ghunt-login" in job.error

    job = run_ghunt(tmp_path / "b", "jane.doe@gmail.com", monkeypatch=monkeypatch, creds=_ghunt_creds("aas_et/expired"))
    assert job.status == "error" and "expired or was revoked" in job.error

    job = run_ghunt(tmp_path / "c", "jane.doe@gmail.com", monkeypatch=monkeypatch, creds="not base64 at all")
    assert job.status == "error" and "not readable" in job.error

    # The session saved by ghunt-login in the data volume (GHUNT_HOME) is used when GHUNT_CREDS is empty.
    home = tmp_path / "ghunt-home"
    (home / ".malfrats" / "ghunt").mkdir(parents=True)
    (home / ".malfrats" / "ghunt" / "creds.m").write_text(_ghunt_creds())
    job = run_ghunt(tmp_path / "d", "plain@gmail.com", monkeypatch=monkeypatch, home=home)
    assert job.status == "done", job.error
    assert "[i] Google session loaded" in job.logs
