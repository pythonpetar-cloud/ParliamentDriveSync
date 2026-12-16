# Parliament Drive Sync

Checks the newest assembly on the Novi Sad portal (esednica.novisad.rs) and
copies new agenda items and documents to a Google Drive folder:

    sednica/<assembly>/<number>. <agenda item>/title.txt + documents

`sync.db` (SQLite) remembers what was already uploaded, so each run only copies
new or changed documents. If the portal replaces a document, the same Drive file
is updated. If the agenda is reordered, the folders are renumbered. Nothing is
ever deleted from Drive.

## Setup

1. Install (Python 3.10+, macOS or Linux):

       python3 -m venv .venv
       .venv/bin/pip install -r requirements.txt

2. Copy `.env.example` to `.env` and fill in the portal username and password.

3. Create Google credentials at https://console.cloud.google.com:
   - create a project and enable the **Google Drive API**
   - set up the OAuth consent screen (Google Auth Platform) as **External**
   - under Audience, **publish** the app; in "Testing" mode the sign-in expires
     after 7 days
   - create an OAuth client of type **Desktop app**, download its JSON and save
     it here as `credentials.json`

4. Run `.venv/bin/python sync.py`. The first run opens a browser to sign in to
   Google. The app can only access files it created itself.

The app creates the `sednica` folder in My Drive. You can move or rename it
afterwards. It cannot upload into a folder that you created by hand.

## Usage

    .venv/bin/python sync.py --check         # only show what is new
    .venv/bin/python sync.py                 # sync the newest assembly
    .venv/bin/python sync.py --assemblies 3  # the 3 newest ones
    .venv/bin/python sync.py --all           # every assembly (slow)

To run it every day at 8:00, add this with `crontab -e`:

    0 8 * * * cd /path/to/ParliamentDriveSync && .venv/bin/python sync.py >> sync.log 2>&1

The computer must be awake at that time.

## Email notifications (optional)

After a run that uploaded something, one email lists the changes. Add to `.env`:

    SMTP_USER=sender@gmail.com
    SMTP_APP_PASSWORD=the 16-letter app password
    NOTIFY_TO=group@googlegroups.com

Create the app password at https://myaccount.google.com/apppasswords (needs
2-Step Verification). The sender must be allowed to post in the group. Try it with
`.venv/bin/python sync.py --test-email`. If sending fails, the changes are
included in the next email.

## Good to know

- Failed downloads are listed as errors and retried on the next run.
- A document you delete from Drive is not uploaded again unless it changes on
  the portal.
- Keep `sync.db`. Without it, the next run uploads everything again into a new
  folder.

## Tests

    .venv/bin/python -m unittest discover tests
