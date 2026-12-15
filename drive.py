"""Minimal Google Drive client: sign in, create folders, upload files."""
import os
import sys
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

# Only gives access to files this app created, not the rest of your Drive.
SCOPES = ["https://www.googleapis.com/auth/drive.file"]
FOLDER_MIME = "application/vnd.google-apps.folder"
HERE = Path(__file__).resolve().parent
CREDENTIALS_PATH = HERE / "credentials.json"
TOKEN_PATH = HERE / "token.json"
RETRIES = 4


def get_credentials() -> Credentials:
    creds = None
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
        if creds.valid:
            return creds
        if creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError:
                creds = None  # revoked or expired: sign in again
    if creds is None or not creds.valid:
        if not CREDENTIALS_PATH.exists():
            raise RuntimeError("credentials.json is missing, see README.md")
        if not sys.stdin.isatty():
            raise RuntimeError(
                "Google sign-in needed: run 'python sync.py' once in a terminal")
        flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_PATH), SCOPES)
        creds = flow.run_local_server(port=0)

    fd = os.open(TOKEN_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(creds.to_json())
    return creds


class Drive:
    def __init__(self):
        self.files = build("drive", "v3", credentials=get_credentials()).files()

    def exists(self, file_id: str) -> bool:
        """False if the file was deleted or is in the bin."""
        try:
            meta = self.files.get(fileId=file_id, fields="trashed").execute(
                num_retries=RETRIES)
        except HttpError as e:
            if e.resp.status == 404:
                return False
            raise
        return not meta["trashed"]

    def create_folder(self, name: str, parent_id: str | None = None) -> str:
        body = {"name": name, "mimeType": FOLDER_MIME}
        if parent_id:
            body["parents"] = [parent_id]
        return self.files.create(body=body, fields="id").execute(
            num_retries=RETRIES)["id"]

    def rename(self, file_id: str, name: str):
        self.files.update(fileId=file_id, body={"name": name}).execute(
            num_retries=RETRIES)

    def upload(self, path: str, name: str, parent_id: str) -> str:
        return self.files.create(
            body={"name": name, "parents": [parent_id]},
            media_body=self._media(path), fields="id",
        ).execute(num_retries=RETRIES)["id"]

    def replace(self, file_id: str, path: str, name: str):
        """Upload new contents to an existing file; Drive keeps the old revision."""
        self.files.update(
            fileId=file_id, body={"name": name}, media_body=self._media(path),
        ).execute(num_retries=RETRIES)

    @staticmethod
    def _media(path: str) -> MediaFileUpload:
        # Resumable uploads reject empty files.
        return MediaFileUpload(path, resumable=os.path.getsize(path) > 0)
