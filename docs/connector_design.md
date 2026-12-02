# Connector design: Google Drive

This is the design for a Google Drive connector that keeps the search index in step with a shared
Drive folder. The same sync logic already runs for the local `data/` folder (see "What runs today").

## Goal

HR keeps its policies in a shared Drive folder `Acme HR` with two subfolders:

| Drive folder | allowed_roles |
|---|---|
| `Acme HR/Policies` | employee, manager, hr |
| `Acme HR/HR only` | hr |

Every new, changed, moved or deleted file must reach the index within one sync interval.

## Access

- A Google Cloud service account with the read-only scope `https://www.googleapis.com/auth/drive.readonly`.
- The two folders are shared with the service account's email as Viewer. It can see nothing else.
- The key file path is in `.env` (`GOOGLE_SERVICE_ACCOUNT_FILE`) and is never committed.

## Sync schedule

| Job | When | What |
|---|---|---|
| Incremental sync | every 30 minutes (Celery beat) | only files that changed since the last sync |
| Full reconciliation | every night at 02:00 | lists every file and removes index entries whose file is gone |
| Manual sync | `POST /ingest` | the same incremental sync, on demand |

Only one sync runs at a time (one Celery worker with `--pool=solo`, or a Redis lock in production).

## last_synced_at logic

The connector stores two values in the registry: a Drive **changes page token** and
`last_synced_at` (when the last successful sync started, in UTC).

1. First run: read the token with `changes.getStartPageToken`, then list every file in the two
   folders and index them all.
2. Every later run: call `changes.list(pageToken=token)` and page through the changes until Drive
   returns `newStartPageToken`. Each change is one file:
   - **removed or trashed**, or moved out of the two folders: delete its chunks
     (`delete where source = gdrive:<file id>`).
   - **changed**: compare Drive's `md5Checksum` (for Google Docs, the `modifiedTime`) with the
     registry. If it is the same, only refresh `last_synced_at`. If it differs, download the file
     (Google Docs are exported as DOCX), run `load_document`, delete the old chunks and add the new
     ones.
3. Each chunk gets the usual metadata: `source` = `gdrive:<file id>/<file name>`, `page_or_section`,
   `created` = Drive `createdTime`, `last_synced_at` = start time of this sync, `allowed_roles` from
   the folder (table above).
4. Save the new page token and `last_synced_at` **only after every change was applied**. If the sync
   fails halfway, the next run starts again from the old token, and nothing is skipped. Applying a
   change twice is harmless, because a file's chunks are always deleted before they are added.

If the change feed is ever lost (token expired), the nightly full reconciliation rebuilds the
picture: it lists all files with `files.list(q="'<folder id>' in parents and trashed = false")`,
indexes files that are new or changed, and removes chunks of files that no longer exist.

## Freshness checks

- A source is **stale** when `now - last_synced_at` is more than 2 sync intervals (1 hour). The
  `/health` endpoint reports the time of the last successful sync and turns `degraded` when it is stale.
- Answers show the document's `last_synced_at`, so a user can see how fresh the source is.

## Errors and limits

- Drive answers `429` or `5xx`: retry with exponential back-off (1, 2, 4, 8 seconds, then fail the run).
- A file that cannot be read (for example a password-protected PDF) is logged and skipped. The rest
  of the sync continues.
- Files larger than 50 MB are skipped and logged.

## What runs today

The local folder connector in `ingestion/ingest.py` follows the same rules with sha256 instead of
the Drive checksum: new and changed files are indexed, unchanged files only get a new
`last_synced_at`, and deleted files lose their chunks. Celery beat runs it every 60 minutes
(`SYNC_EVERY_MINUTES` in `.env`):

```
celery -A ingestion.celery_app beat --loglevel=info
```
