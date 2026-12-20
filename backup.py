"""Copy sync.db to Google Drive, so a lost server doesn't mean re-uploading everything.

Run once a day from cron. The copy lives in the Drive folder
"ParliamentDriveSync backup" and is overwritten each time; Drive keeps the
older versions for about 30 days (File > Version history).
"""
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from database import DB_PATH, Setting, open_db

FOLDER_NAME = "ParliamentDriveSync backup"
FILE_NAME = "sync.db"


def snapshot(db_path: Path, out_path: Path):
    """A consistent copy, even if a sync is writing to the database right now."""
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    dst = sqlite3.connect(out_path)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()


def backup(db, drive, db_path: Path = DB_PATH) -> str:
    """Upload a snapshot of db_path; returns "created" or "updated"."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / FILE_NAME
        snapshot(db_path, copy)

        file = db.get(Setting, "backup_file_id")
        if file and drive.exists(file.value):
            drive.replace(file.value, str(copy), FILE_NAME)
            return "updated"

        folder = db.get(Setting, "backup_folder_id")
        if not (folder and drive.exists(folder.value)):
            folder = db.merge(Setting(key="backup_folder_id",
                                      value=drive.create_folder(FOLDER_NAME)))
            db.commit()
        file_id = drive.upload(str(copy), FILE_NAME, folder.value)
        db.merge(Setting(key="backup_file_id", value=file_id))
        db.commit()
        return "created"


def main() -> int:
    from drive import Drive
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    try:
        result = backup(open_db(), Drive())
    except Exception as e:
        print(f"{stamp} ERROR backing up sync.db: {e}")
        return 1
    print(f"{stamp} Backup {result} on Drive")
    return 0


if __name__ == "__main__":
    sys.exit(main())
