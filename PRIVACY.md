# Privacy policy

ParliamentDriveSync is a small personal tool by Petar Holik. It copies public
documents of the Novi Sad City Assembly from esednica.novisad.rs to the
owner's Google Drive and emails a short summary of what is new.

## Google data the app uses

- It asks only for the `drive.file` permission: it can see and change only the
  folders and files it created itself in the Google Drive of the account that
  signed in. It cannot see any other Drive files.
- It does not read Gmail, contacts, calendar or any other Google data.

## What is stored

- A small database on the owner's own server, listing which agenda items and
  documents were already copied and their Drive folder and file ids.
- The Google sign-in token, kept on that server so the sync can run on its own.

Nothing is sold, shared with anyone else, or used for advertising or
analytics.

## Email

Summaries are sent from the owner's Gmail account to a Google Group the owner
manages. The app does not store the members' addresses.

## Removing access

You can remove the app's access at any time at
https://myaccount.google.com/permissions. Deleting the folders it created
removes the copied documents.

## Contact

Open an issue at https://github.com/pythonpetar-cloud/ParliamentDriveSync/issues

Last updated: 20 December 2026
