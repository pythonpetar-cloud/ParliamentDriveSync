import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backup import backup
from database import Document, PendingChange, Setting, open_db
from notify import send_pending
from sync import Syncer


class FakePortal:
    def __init__(self):
        self.items = [self.item(10, "Budget")]
        self.docs = {10: [self.doc(100, "Report")]}
        self.broken = set()

    @staticmethod
    def item(id, title):
        return {"id": id, "naziv": title, "postojeDokumentiZaTacku": True}

    @staticmethod
    def doc(id, name, modified=1, size=5):
        return {"id": id, "name": name, "format": "pdf",
                "modificationDate": modified, "version": modified,
                "filePath": f"{id}.pdf", "majorVer": 0, "minorVer": 1,
                "versionSize": size}

    def list_assemblies(self, count):
        return [{"id": 1, "naziv": "Session I"}]

    def list_items(self, assembly_id):
        return self.items

    def list_documents(self, item_id):
        return self.docs.get(item_id, [])

    def download(self, document_id, path):
        if document_id in self.broken:
            raise RuntimeError("401")
        Path(path).write_text("x")


class FakeDrive:
    def __init__(self):
        self.nodes = {}  # id -> [name, parent]
        self.replaced = []

    def _add(self, name, parent):
        id = f"d{len(self.nodes) + len(self.replaced) + 1000}"
        while id in self.nodes:
            id += "x"
        self.nodes[id] = [name, parent]
        return id

    def exists(self, id):
        return id in self.nodes

    def create_folder(self, name, parent_id=None):
        return self._add(name, parent_id)

    def rename(self, id, name):
        self.nodes[id][0] = name

    def upload(self, path, name, parent_id):
        assert parent_id in self.nodes
        return self._add(name, parent_id)

    def replace(self, id, path, name):
        self.nodes[id][0] = name
        self.replaced.append(id)

    def paths(self):
        def path(id):
            name, parent = self.nodes[id]
            return f"{path(parent)}/{name}" if parent else name
        return sorted(path(id) for id in self.nodes)


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.portal, self.drive = FakePortal(), FakeDrive()
        self.db = open_db("sqlite://")
        self.addCleanup(self.db.close)

    def sync(self, check=False, queue=False):
        s = Syncer(self.portal, self.db, None if check else self.drive,
                   queue_changes=queue).run(3)
        return s.new_items, s.new_documents, s.updated_documents, len(s.errors)

    def test_first_run_then_nothing_new(self):
        self.assertEqual(self.sync(), (1, 1, 0, 0))
        tree = ["sednica", "sednica/Session I", "sednica/Session I/1. Budget",
                "sednica/Session I/1. Budget/Report.pdf",
                "sednica/Session I/1. Budget/title.txt"]
        self.assertEqual(self.drive.paths(), tree)
        self.assertEqual(self.sync(), (0, 0, 0, 0))
        self.assertEqual(self.drive.paths(), tree)

    def test_check_changes_nothing(self):
        self.assertEqual(self.sync(check=True), (1, 1, 0, 0))
        self.assertEqual(self.drive.nodes, {})
        self.assertEqual(self.sync(), (1, 1, 0, 0))

    def test_new_item_inserted_first_renumbers_folders(self):
        self.sync()
        self.portal.items.insert(0, self.portal.item(11, "Urgent"))
        self.portal.docs[11] = [self.portal.doc(101, "Plan")]
        self.assertEqual(self.sync(), (1, 1, 0, 0))
        self.assertIn("sednica/Session I/1. Urgent/Plan.pdf", self.drive.paths())
        self.assertIn("sednica/Session I/2. Budget/Report.pdf", self.drive.paths())
        self.assertNotIn("sednica/Session I/1. Budget", self.drive.paths())

    def test_new_and_changed_documents_in_known_item(self):
        self.sync()
        self.portal.docs[10] = [self.portal.doc(100, "Report", size=6),
                                self.portal.doc(102, "Annex")]
        self.assertEqual(self.sync(), (0, 1, 1, 0))
        self.assertEqual(len(self.drive.replaced), 1)
        self.assertEqual(self.sync(), (0, 0, 0, 0))

    def test_download_bumping_the_modified_date_is_not_a_change(self):
        self.sync()
        self.portal.docs[10] = [self.portal.doc(100, "Report", modified=2)]
        self.assertEqual(self.sync(), (0, 0, 0, 0))

    def test_failed_document_is_retried(self):
        self.portal.broken.add(100)
        self.assertEqual(self.sync(), (1, 0, 0, 1))
        self.assertIsNone(self.db.get(Document, (10, 100)))
        self.portal.broken.clear()
        self.assertEqual(self.sync(), (0, 1, 0, 0))

    def test_deleted_drive_folders_are_recreated_for_new_documents(self):
        self.sync()
        self.drive.nodes.clear()
        self.portal.docs[10].append(self.portal.doc(102, "Annex"))
        self.assertEqual(self.sync(), (0, 1, 0, 0))
        self.assertIn("sednica/Session I/1. Budget/Annex.pdf", self.drive.paths())

    def test_changes_are_emailed_once_and_kept_if_sending_fails(self):
        class Mailer:
            sent, broken = [], True

            def send(self, subject, body):
                if self.broken:
                    raise OSError("down")
                self.sent.append((subject, body))

        mailer = Mailer()
        self.sync(queue=True)
        with self.assertRaises(OSError):
            send_pending(self.db, mailer)
        self.assertEqual(self.db.query(PendingChange).count(), 2)

        mailer.broken = False
        self.portal.docs[10] = [self.portal.doc(100, "Report", size=6)]
        self.sync(queue=True)
        self.assertEqual(send_pending(self.db, mailer), 3)
        subject, body = mailer.sent[0]
        self.assertIn("nove tačke: 1, novi dokumenti: 1, izmenjeni dokumenti: 1", subject)
        self.assertIn("[NOVA TAČKA] 1. Budget", body)
        self.assertIn("izmenjeno: Report.pdf", body)
        print(subject, body, sep="\n")

        self.sync(queue=True)
        self.assertEqual(send_pending(self.db, mailer), 0)
        self.assertEqual(len(mailer.sent), 1)

    def test_nothing_is_queued_when_email_is_off_or_checking(self):
        self.sync(check=True, queue=True)
        self.sync()
        self.assertEqual(self.db.query(PendingChange).count(), 0)


    def test_backup_creates_then_updates_and_recreates_if_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sync.db"
            db = open_db(f"sqlite:///{path}")
            self.addCleanup(db.close)
            Syncer(self.portal, db, self.drive).run(3)

            counts, upload = [], self.drive.upload
            def counting_upload(p, name, parent_id):
                with closing(sqlite3.connect(p)) as copy:
                    counts.append(copy.execute("select count(*) from documents").fetchone()[0])
                return upload(p, name, parent_id)
            self.drive.upload = counting_upload

            self.assertEqual(backup(db, self.drive, path), "created")
            self.assertEqual(counts, [1])  # the copy holds the real data
            self.assertEqual(backup(db, self.drive, path), "updated")
            self.assertEqual(len(self.drive.replaced), 1)

            for key in ("backup_file_id", "backup_folder_id"):  # deleted on Drive
                del self.drive.nodes[db.get(Setting, key).value]
            self.assertEqual(backup(db, self.drive, path), "created")
            self.assertIn("ParliamentDriveSync backup/sync.db", self.drive.paths())


if __name__ == "__main__":
    unittest.main()
