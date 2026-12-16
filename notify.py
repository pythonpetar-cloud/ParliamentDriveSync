"""Email a summary of uploaded changes, e.g. to a Google Group."""
import os
import smtplib
from collections import Counter
from email.message import EmailMessage

from database import PendingChange

NEW_ITEM, NEW_DOCUMENT, UPDATED_DOCUMENT = "item", "new", "updated"


class Mailer:
    def __init__(self, user: str, password: str, to: str):
        self.user = user
        self.password = password.replace(" ", "")  # Google shows it in groups of 4
        self.to = to

    @classmethod
    def from_env(cls) -> "Mailer | None":
        values = [os.environ.get(k) for k in ("SMTP_USER", "SMTP_APP_PASSWORD", "NOTIFY_TO")]
        if not any(values):
            return None
        if not all(values):
            raise RuntimeError(
                "Set all of SMTP_USER, SMTP_APP_PASSWORD and NOTIFY_TO in .env, or none")
        return cls(*values)

    def send(self, subject: str, body: str):
        message = EmailMessage()
        message["From"] = self.user
        message["To"] = self.to
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
            smtp.login(self.user, self.password)
            smtp.send_message(message)


def compose(changes: list[PendingChange]) -> tuple[str, str]:
    """Subject and body, in Serbian, grouped by assembly and agenda item."""
    counts = Counter(c.kind for c in changes)
    labels = [(NEW_ITEM, "nove tačke"), (NEW_DOCUMENT, "novi dokumenti"),
              (UPDATED_DOCUMENT, "izmenjeni dokumenti")]
    totals = ", ".join(f"{label}: {counts[kind]}" for kind, label in labels if counts[kind])

    groups = {}
    for c in changes:
        groups.setdefault(c.assembly, {}).setdefault(c.folder_id, []).append(c)

    lines = ["Promene u folderu Sednice Skupštine Grada", totals]
    for assembly, items in groups.items():
        lines += ["", "", assembly]
        for folder_id, group in items.items():
            is_new = any(c.kind == NEW_ITEM for c in group)
            lines += ["", f"{'[NOVA TAČKA] ' if is_new else ''}{group[-1].item}"]
            for c in group:
                if c.kind != NEW_ITEM:
                    label = "novo" if c.kind == NEW_DOCUMENT else "izmenjeno"
                    lines.append(f"  - {label}: {c.filename}")
            lines.append(f"  https://drive.google.com/drive/folders/{folder_id}")
    return f"Sednice Skupštine Grada – {totals}", "\n".join(lines) + "\n"


def send_pending(db, mailer) -> int:
    """Send everything queued. The queue is cleared only once the email is sent."""
    changes = db.query(PendingChange).order_by(PendingChange.id).all()
    if changes:
        mailer.send(*compose(changes))
        for change in changes:
            db.delete(change)
        db.commit()
    return len(changes)
