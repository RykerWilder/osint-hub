"""Runs a SpiderFoot scan and prints what it finds while the scan goes on.

Usage: spiderfoot_scan.py --target <value> --kind username|email|phone|domain
                          --modules sfp_a,sfp_b --types TYPE_A,TYPE_B [--threads N]

SpiderFoot keeps everything in a SQLite database. This script:

  1. creates the database in $SPIDERFOOT_DATA (the job folder, deleted when the job ends) and stores
     in it the options in $SPIDERFOOT_CONFIG (JSON: {"sfp_module:option": "value", "_global": "value"}),
     API keys included: they never show up on the command line or in the log;
  2. starts `sf.py` with the chosen modules, its log on stderr;
  3. reads the new results from the database every second and prints, for the event types asked for:

       SFEVENT {"type": "...", "data": "...", "module": "...", "source": "..."}

  4. at the end prints  SFDONE {"status": "FINISHED", "errors": ["sfp_x: message", ...]}

Reading the database (instead of SpiderFoot's own output on stdout) gives the event codes, the
source of each event and whole lines even when SpiderFoot's log is written at the same time.

It must be run with the Python in which SpiderFoot is installed ($SPIDERFOOT_HOME, /opt/spiderfoot).
"""
import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time

SF_HOME = os.environ.get("SPIDERFOOT_HOME", "/opt/spiderfoot")
DATA_MAX = 1500  # characters of an event: a line stays well under the size the pipe writes in one go
POLL = 1.0
# Only these RAW_RIR_DATA events are useful here (names read from Gravatar, GitHub, Keybase)
RAW_PREFIXES = ("Possible full name:",)


def emit(tag, obj):
    sys.stdout.write(tag + " " + json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def seed_database(path, config):
    sys.path.insert(0, SF_HOME)
    from spiderfoot import SpiderFootDb

    dbh = SpiderFootDb({"__database": path}, init=True)
    if config:
        dbh.configSet({str(k): str(v) for k, v in config.items()})
    dbh.close()


class Reader:
    """Reads the results of the (only) scan in the database, from where it stopped the last time."""

    def __init__(self, path, types):
        self.path = path
        self.types = set(types)
        self.last = 0
        self.seen = set()

    def _connect(self):
        return sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=5)

    def poll(self):
        try:
            con = self._connect()
        except sqlite3.Error:
            return
        try:
            rows = con.execute(
                "SELECT r.rowid, r.type, r.data, r.module, s.data FROM tbl_scan_results r "
                "LEFT JOIN tbl_scan_results s ON s.hash = r.source_event_hash AND s.scan_instance_id = r.scan_instance_id "
                "WHERE r.rowid > ? ORDER BY r.rowid",
                (self.last,),
            ).fetchall()
        except sqlite3.Error:
            return  # busy or not created yet: next round
        finally:
            con.close()
        for rowid, etype, data, module, source in rows:
            self.last = max(self.last, rowid)
            if etype not in self.types or data is None:
                continue
            data = str(data)
            if etype == "RAW_RIR_DATA" and not data.startswith(RAW_PREFIXES):
                continue
            key = (etype, data)
            if key in self.seen:
                continue
            self.seen.add(key)
            emit("SFEVENT", {
                "type": etype,
                "data": data[:DATA_MAX],
                "module": module,
                "source": (str(source)[:200] if source is not None else None),
            })

    def finish(self):
        status, errors = None, []
        try:
            con = self._connect()
            try:
                row = con.execute("SELECT status FROM tbl_scan_instance ORDER BY created DESC LIMIT 1").fetchone()
                status = row[0] if row else None
                for component, message in con.execute(
                    "SELECT component, message FROM tbl_scan_log WHERE type = 'ERROR' ORDER BY generated LIMIT 50"
                ):
                    errors.append(f"{component}: {str(message)[:300]}")
            finally:
                con.close()
        except sqlite3.Error:
            pass
        emit("SFDONE", {"status": status, "errors": errors})


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", required=True)
    p.add_argument("--kind", required=True, choices=("username", "email", "phone", "domain", "name"))
    p.add_argument("--modules", required=True)
    p.add_argument("--types", required=True)
    p.add_argument("--threads", type=int, default=3)
    a = p.parse_args()

    data_dir = os.environ.get("SPIDERFOOT_DATA") or os.getcwd()
    os.makedirs(data_dir, exist_ok=True)
    db_path = os.path.join(data_dir, "spiderfoot.db")
    try:
        config = json.loads(os.environ.get("SPIDERFOOT_CONFIG") or "{}")
    except ValueError:
        config = {}
    seed_database(db_path, config)

    # SpiderFoot recognises usernames and names only between double quotes ("john.doe"): without them
    # a username with a dot would be read as a domain.
    target = f'"{a.target}"' if a.kind in ("username", "name") else a.target
    argv = [
        sys.executable, "-W", "ignore", os.path.join(SF_HOME, "sf.py"),
        "-s", target, "-m", a.modules, "-o", "json", "-max-threads", str(max(1, a.threads)),
    ]
    proc = subprocess.Popen(argv, cwd=SF_HOME, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    reader = Reader(db_path, a.types.split(","))
    try:
        while proc.poll() is None:
            time.sleep(POLL)
            reader.poll()
        reader.poll()
        reader.finish()
    finally:
        if proc.poll() is None:
            proc.terminate()
    return proc.returncode or 0


if __name__ == "__main__":
    sys.exit(main())
