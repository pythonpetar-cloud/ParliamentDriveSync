"""Read-only client for the esednica.novisad.rs REST API."""
import re
from random import uniform
from time import sleep

import requests

BASE_URL = "https://esednica.novisad.rs"
PUBLIC = f"{BASE_URL}/wo/ep/public"

# Document categories nested inside item detail responses.
DOCUMENT_ARRAY_KEYS = [
    "dokumenta",
    "dokumentaPriloga",
    "dokumentaMisljenja",
    "dokumentaAmandmana",
    "dokumentaDopisa",
    "dokumentaOtpravka",
]

NETWORK_ERRORS = (
    requests.ConnectionError,
    requests.Timeout,
    requests.exceptions.ChunkedEncodingError,
)


def with_retries(func, retries=3, delay=3):
    for attempt in range(1, retries + 1):
        try:
            return func()
        except NETWORK_ERRORS as e:
            print(f"    Network error (attempt {attempt}/{retries}): {e}")
            if attempt == retries:
                raise
            sleep(delay)


def sanitize_filename(name: str, max_bytes: int = 200) -> str:
    name = re.sub(r'[\\/*?:"<>|]', "", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name.encode("utf-8")[:max_bytes].decode("utf-8", errors="ignore").strip()


class ParliamentApi:
    def __init__(self, username: str, password: str):
        self.username = username
        self.password = password
        self.session = requests.Session()

    def login(self):
        resp = with_retries(lambda: self.session.post(
            f"{BASE_URL}/wo/auth",
            json={"username": self.username, "password": self.password},
            timeout=15,
        ))
        resp.raise_for_status()
        self.session.headers["x-auth-token"] = resp.json()["token"]

    def _get_json(self, path: str, **params):
        sleep(uniform(0.1, 0.3))  # be polite, don't hammer the portal
        resp = with_retries(
            lambda: self.session.get(PUBLIC + path, params=params, timeout=20))
        resp.raise_for_status()
        return resp.json()

    def list_assemblies(self, count: int | None = None) -> list[dict]:
        """The newest `count` assemblies, or all of them if count is None."""
        found, page, page_size = [], 1, 25
        while True:
            results = self._get_json(
                "/sednica/search", page=page, limit=page_size,
                sorting="datumPlaniranogPocetka:desc").get("results", [])
            # U_PRIPREMI ("in preparation") entries are placeholders.
            found += [r for r in results if r.get("statusSednice") != "U_PRIPREMI"]
            if count is not None and len(found) >= count:
                return found[:count]
            if len(results) < page_size:
                return found
            page += 1

    def list_items(self, assembly_id: int) -> list[dict]:
        return self._get_json(f"/tackaDnevnogReda/sednica/{assembly_id}/search/sr_RS")

    def list_documents(self, item_id: int) -> list[dict]:
        detail = self._get_json(f"/tacka/{item_id}")
        docs = {}  # by id: one document can be listed in two categories
        for key in DOCUMENT_ARRAY_KEYS:
            for doc in detail.get(key) or []:
                docs[doc["id"]] = doc
        return list(docs.values())

    def download(self, document_id: int, path: str):
        def attempt():
            with self.session.get(f"{PUBLIC}/dokumenti/{document_id}/download",
                                  timeout=(10, 120), stream=True) as resp:
                resp.raise_for_status()
                with open(path, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=256 * 1024):
                        f.write(chunk)
        with_retries(attempt)
