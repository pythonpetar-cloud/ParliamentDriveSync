"""Check the parliament portal and copy anything new to Google Drive."""
import argparse
import fcntl
import os
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from api_scraper import ParliamentApi, sanitize_filename
from database import AgendaItem, Assembly, Document, PendingChange, Setting, open_db
from notify import NEW_DOCUMENT, NEW_ITEM, UPDATED_DOCUMENT, Mailer, send_pending
from page import Publisher, publish_if_changed

HERE = Path(__file__).resolve().parent


@dataclass
class Summary:
    new_items: int = 0
    new_documents: int = 0
    updated_documents: int = 0
    errors: list[str] = field(default_factory=list)


def item_folder_name(number: int, title: str) -> str:
    return f"{number}. {sanitize_filename(title, max_bytes=200)}"


def fingerprint(doc: dict) -> str:
    # Not modificationDate or version: the portal changes both on every download.
    return (f"{doc.get('filePath')}:{doc.get('majorVer')}.{doc.get('minorVer')}"
            f":{doc.get('versionSize')}")


class Syncer:
    """With drive=None nothing is uploaded or recorded, only reported."""

    def __init__(self, portal, db, drive=None, root_name="sednica",
                 queue_changes=False):
        self.portal = portal
        self.db = db
        self.drive = drive
        self.root_name = root_name
        self.queue_changes = queue_changes
        self.summary = Summary()
        self._verified = set()  # folders confirmed to exist during this run

    def run(self, assembly_count: int | None) -> Summary:
        for assembly in self.portal.list_assemblies(assembly_count):
            print(f"\n{assembly['naziv']}")
            try:
                self._sync_assembly(assembly)
            except Exception as e:
                self._error(assembly["naziv"], e)
        return self.summary

    def _error(self, what: str, e: Exception):
        self.db.rollback()
        print(f"  ERROR {what}: {e}")
        self.summary.errors.append(f"{what}: {e}")

    # ---- Portal -> database / Drive ------------------------------------

    def _sync_assembly(self, data: dict):
        assembly = self.db.get(Assembly, data["id"])
        if assembly is None:
            assembly = Assembly(id=data["id"], name=data["naziv"])
            if self.drive:
                self.db.add(assembly)
                self.db.commit()

        items = self.portal.list_items(data["id"])
        print(f"  {len(items)} agenda items on the portal")
        for number, item in enumerate(items, start=1):
            try:
                self._sync_item(assembly, number, item)
            except Exception as e:
                self._error(f"item {number}", e)

    def _sync_item(self, assembly: Assembly, number: int, data: dict):
        title = data["naziv"]
        item = self.db.get(AgendaItem, data["id"])
        if item is None or (self.drive and item.title_file_id is None):
            print(f"  NEW ITEM {number}. {title[:80]}")
            self.summary.new_items += 1
            if self.drive:
                if item is None:
                    item = AgendaItem(id=data["id"], assembly_id=assembly.id,
                                      number=number, title=title)
                    self.db.add(item)
                    self.db.commit()
                self._item_folder(assembly, item)
                self._queue(NEW_ITEM, assembly, item)
                self.db.commit()
        if self.drive and (item.number, item.title) != (number, title):
            self._rename_item(assembly, item, number, title)

        if not data.get("postojeDokumentiZaTacku"):
            return
        for doc in self.portal.list_documents(data["id"]):
            try:
                self._sync_document(assembly, item, data["id"], doc)
            except Exception as e:
                self._error(f"item {number}, document '{doc.get('name')}'", e)

    def _sync_document(self, assembly, item, item_id: int, doc: dict):
        known = self.db.get(Document, (item_id, doc["id"]))
        if known and known.fingerprint == fingerprint(doc):
            return
        filename = f"{sanitize_filename(doc['name'])}.{doc['format']}"
        print(f"    {'UPDATED' if known else 'NEW'} {filename}", flush=True)

        if self.drive:
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "document")
                self.portal.download(doc["id"], path)
                if known and self.drive.exists(known.drive_file_id):
                    self.drive.replace(known.drive_file_id, path, filename)
                    file_id = known.drive_file_id
                else:
                    file_id = self.drive.upload(
                        path, filename, self._item_folder(assembly, item))
            # Recorded only after the upload succeeded, so failures are
            # retried on the next run.
            self.db.merge(Document(
                agenda_item_id=item_id, id=doc["id"], filename=filename,
                fingerprint=fingerprint(doc), drive_file_id=file_id))
            self._queue(UPDATED_DOCUMENT if known else NEW_DOCUMENT,
                        assembly, item, filename)
            self.db.commit()

        if known:
            self.summary.updated_documents += 1
        else:
            self.summary.new_documents += 1

    def _queue(self, kind: str, assembly, item, filename: str | None = None):
        if self.queue_changes:
            self.db.add(PendingChange(
                kind=kind, assembly=assembly.name, item=f"{item.number}. {item.title}",
                folder_id=item.drive_folder_id, filename=filename))

    # ---- Drive folders -------------------------------------------------

    def _usable(self, folder_id: str | None) -> bool:
        if folder_id and folder_id not in self._verified and self.drive.exists(folder_id):
            self._verified.add(folder_id)
        return folder_id in self._verified

    def _root_folder(self) -> str:
        setting = self.db.get(Setting, "root_folder_id")
        if setting is None or not self._usable(setting.value):
            folder_id = self.drive.create_folder(self.root_name)
            setting = self.db.merge(Setting(key="root_folder_id", value=folder_id))
            self.db.commit()
            self._verified.add(folder_id)
        return setting.value

    def _assembly_folder(self, assembly: Assembly) -> str:
        if not self._usable(assembly.drive_folder_id):
            assembly.drive_folder_id = self.drive.create_folder(
                sanitize_filename(assembly.name, max_bytes=150), self._root_folder())
            self.db.commit()
            self._verified.add(assembly.drive_folder_id)
        return assembly.drive_folder_id

    def _item_folder(self, assembly: Assembly, item: AgendaItem) -> str:
        if not self._usable(item.drive_folder_id):
            folder_id = self.drive.create_folder(
                item_folder_name(item.number, item.title),
                self._assembly_folder(assembly))
            item.drive_folder_id = folder_id
            item.title_file_id = None
            self.db.commit()
            self._verified.add(folder_id)
        if item.title_file_id is None:
            # Folder names are shortened, so keep the full title in a file.
            item.title_file_id = self._write_title(item.title, item.drive_folder_id)
            self.db.commit()
        return item.drive_folder_id

    def _write_title(self, title: str, folder_id: str, file_id: str | None = None) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "title.txt")
            Path(path).write_text(title, encoding="utf-8")
            if file_id and self.drive.exists(file_id):
                self.drive.replace(file_id, path, "title.txt")
                return file_id
            return self.drive.upload(path, "title.txt", folder_id)

    def _rename_item(self, assembly, item: AgendaItem, number: int, title: str):
        """The agenda was reordered or reworded: keep the Drive folder in step."""
        folder_id = self._item_folder(assembly, item)
        self.drive.rename(folder_id, item_folder_name(number, title))
        if item.title != title:
            item.title_file_id = self._write_title(title, folder_id, item.title_file_id)
        item.number, item.title = number, title
        self.db.commit()


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="only report what is new; upload and record nothing")
    parser.add_argument("--test-email", action="store_true",
                        help="only send a test email to NOTIFY_TO")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--assemblies", type=positive_int, default=1, metavar="N",
                       help="how many of the newest assemblies to check (default: 1)")
    group.add_argument("--all", action="store_true", help="check every assembly")
    args = parser.parse_args()

    load_dotenv(HERE / ".env")
    try:
        mailer = Mailer.from_env()
        if args.test_email:
            if mailer is None:
                raise RuntimeError("email is not configured in .env, see README.md")
            mailer.send("Sednice Skupštine Grada – probna poruka",
                        "Ovo je probna poruka. Obaveštenja o novim dokumentima rade.\n")
            print(f"Test email sent to {mailer.to}")
            return 0
    except Exception as e:
        print(f"Email failed: {e}", file=sys.stderr)
        return 1

    try:
        publisher = Publisher.from_env()
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1

    username, password = os.environ.get("NAME"), os.environ.get("PASSWORD")
    if not username or not password:
        print("Set NAME and PASSWORD in .env, see README.md", file=sys.stderr)
        return 1

    with open(HERE / "sync.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another sync is already running.", file=sys.stderr)
            return 1

        print(f"=== {datetime.now():%Y-%m-%d %H:%M} ===")
        try:
            drive = None
            if not args.check:
                from drive import Drive
                drive = Drive()
            portal = ParliamentApi(username, password)
            portal.login()
            with open_db() as db:
                summary = Syncer(
                    portal, db, drive,
                    os.environ.get("DRIVE_FOLDER_NAME") or "sednica",
                    queue_changes=mailer is not None,
                ).run(None if args.all else args.assemblies)
                if mailer and not args.check:
                    try:
                        sent = send_pending(db, mailer)
                        if sent:
                            print(f"\nEmailed {sent} changes to {mailer.to}")
                    except Exception as e:  # stays queued for the next run
                        db.rollback()
                        print(f"\n  ERROR sending email: {e}")
                        summary.errors.append(f"email: {e}")
                if publisher and not args.check:
                    try:
                        if publish_if_changed(db, publisher):
                            print("\nPublished the web page to Vercel")
                    except Exception as e:  # retried on the next run
                        db.rollback()
                        print(f"\n  ERROR publishing the web page: {e}")
                        summary.errors.append(f"page: {e}")
        except Exception as e:
            print(f"Sync failed: {e}", file=sys.stderr)
            return 1

    print(f"\n{summary.new_items} new items, {summary.new_documents} new documents, "
          f"{summary.updated_documents} updated documents, {len(summary.errors)} errors")
    return 1 if summary.errors else 0


if __name__ == "__main__":
    sys.exit(main())
