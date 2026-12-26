# gmail-sync

A Google Apps Script that runs once a day in the Gmail account the letters are
sent from. It finds emails you sent with "Daily Love Letter" in the subject and
posts them to the site's `/api/ingest`, which adds any it doesn't already have.

It can read Gmail but not send, change or delete anything, and no Google
credentials are stored on the site.

## Setup

1. Go to https://script.google.com/create, signed in to the right account.
2. In Project Settings (the gear), turn on "Show appsscript.json manifest file
   in editor". Under Script Properties, add `INGEST_TOKEN` with the same value
   as the `INGEST_TOKEN` variable on the site.
3. In the Editor, replace the contents of `Code.gs` with `Code.js` and the
   contents of `appsscript.json` with the file of the same name. Save.
4. Choose `install` in the function dropdown and click Run. Google warns that
   the app isn't verified, because it's your own private script: choose
   Advanced, then "Go to ...", then Allow.

The log should end with `Checked N emails, added N letters`. The script then
runs daily at about 5am. Google emails you if a run fails.

## Syncing again from the start

Delete the `SYNCED_TO` script property, change `FIRST_SYNC_FROM` if needed, and
run `sync`. Letters the site already has are updated, not repeated.
Google stops a run after 6 minutes, which is enough for about 450 emails. If
there are more, run `sync` again and it continues from there.
