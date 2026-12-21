import base64
import json
from pathlib import Path

from ghunt.errors import GHuntInvalidSession


class GHuntCreds:
    def __init__(self, creds_path=""):
        self.creds_path = creds_path or str(Path.home() / ".malfrats/ghunt/creds.m")
        self.master_token = ""

    def load_creds(self, silent=False):
        if not Path(self.creds_path).is_file():
            raise GHuntInvalidSession("No stored session found.")
        try:
            data = json.loads(base64.b64decode(Path(self.creds_path).read_text()).decode())
            self.master_token = data["android"]["master_token"]
        except Exception:
            raise GHuntInvalidSession("Stored session is corrupted.")
        if not silent:
            print("[+] Stored session loaded !")
