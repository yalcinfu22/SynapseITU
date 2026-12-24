# Data export · #140, background job of #253

A logged-in user of any role gets the data that SynapseITU holds about them as one zip file
(customer request of 2026-12-11). The export runs as a background job: the user is told when the
file is ready and downloads it from the account page for 24 hours.

## Flow

1. "Export my data" on the account page. The user enters the password again, as for account
   deletion (FR-09).
2. `POST /data-exports` with `{"password": "…"}`. The server checks the password (Argon2id, off
   the event loop) and creates a job: **202** with the job, which the page shows as "in
   preparation". The page asks `GET /data-exports/latest` again every few seconds while the job
   is prepared.
3. The export worker (a background task of the API process, `app/data_export/worker.py`) claims
   the job and runs every exporter in **one read-only snapshot** (`Database.snapshot()`,
   REPEATABLE READ), so the files agree with each other: a change saved by another request
   during the export is in none of them.
4. The zip is kept in the job's row (`data_export_jobs.content`), and the notice "Your data
   export is ready" goes to the shared outbox in the same transaction (topic
   `data_export.finished`, category `data_exports`, link to the account page; also by e-mail
   when the user has e-mail copies on).
5. `GET /data-exports/{id}/file` gives the zip to its own user as
   `{"filename", "content_type", "content_base64"}` with `Cache-Control: no-store`. The browser's
   authenticated request helper reads JSON answers only, so the zip comes as base64; the page
   saves it as a file and keeps neither the password nor the file.

| Route | Answer | When |
|---|---|---|
| `POST /data-exports` | 202 | The job, `state` `preparing`. |
| | 401 `not_authenticated` | No login, or the account no longer exists. |
| | 403 `account_suspended` | A suspended account (the shared rule of every route). |
| | 422 `invalid_password` | Wrong password; field `password`. A missing password is `validation_failed`. |
| | 429 `export_rate_limited` | The user started an export in the last 24 hours, also one that failed. Checked before the password. |
| `GET /data-exports/latest` | 200 | The user's last job, or `null`. `expires_at`: until when a ready file can be downloaded. `next_export_at`: when the next export can start, 24 hours after the last one. |
| `GET /data-exports/{id}/file` | 200 | The zip. |
| | 404 `export_not_found` | Another user's job, or no such job. An anonymous request is 401. |
| | 409 `export_not_ready` | The job is in preparation, or it failed. |
| | 410 `export_expired` | 24 hours after the file was ready. |
| all | 503 `not_configured` | No database. |

No AI provider is called and no AI allowance is used.

## The job (#253)

`data_export_jobs` (migration `data_export_jobs`): `preparing` → `ready` → `expired`, or
`preparing` → `failed`.

- **One export per user per 24 hours.** A job of the last 24 hours stops a new start, also a
  failed one (#253): a failing export is not built again and again. The start locks the
  user's row, so two starts at the same moment give one job, also with several backend
  processes.
- **Lease and retries (NFR-18).** A claim takes one job with `FOR UPDATE SKIP LOCKED`, counts an
  attempt and holds the job for 10 minutes, the rule of the outbox. A worker that stops in the
  middle gives the job back when the lease ends; a result that comes after the lease ended is
  dropped. A failed attempt is tried again after 30 seconds, then after 2 minutes; after the
  third attempt the job is `failed` and the user gets the notice "Your data export could not be
  prepared". A too large export fails at once. Never a partial zip; the log names only the type
  of an error.
- **Private file.** The zip stays in the job's row, never in a public directory or URL. Only its
  user can read it, through the download route. This keeps one rule with several backend
  processes and needs no shared volume.
- **Expiry.** Each pass of the worker removes the files that were ready 24 hours ago (the job
  stays, as `expired`); the download also answers 410 before the cleanup has run. One time
  decides each read and each finish: `expires_at` is exactly 24 hours after `finished_at`, and
  a file at its expiry is expired, never an error.
- **Account deletion.** The jobs belong to the user (`ON DELETE CASCADE`), so deleting the
  account removes its jobs and files. A job that is built during the deletion cannot keep its
  file: its row is gone, so the result is dropped.

**Size limit.** The exporters read rows with `read_rows` from `app/data_export/budget.py`, which
streams them from the database and counts the UTF-8 bytes of each row against one budget of
50 MiB for the whole export (`MAX_CONTENT_BYTES`). The export stops at the first row or file past
the budget, and the files are checked again after each exporter and at the end.

## Content of the zip

`README.txt` in Turkish and English: the time, each file with its meaning, the areas not exported
yet and what is never in the file. Lists come as JSON (every detail, nested values such as the
status history) and CSV (a table with a byte order mark, so spreadsheets read Turkish letters).
Field names are words, dates are ISO 8601, titles replace internal ids.

**CSV and spreadsheets** (review of #183). A text cell that starts with `=`, `+`, `-`, `@`, a
tab or a line break (also after leading spaces) gets an apostrophe in front, so a spreadsheet
shows it as text and never runs it as a formula (CSV injection, OWASP). Numbers stay unchanged.
JSON keeps every text as it is stored. The README says this in both languages.

| File | Exporter (module) | Content |
|---|---|---|
| `account.json` | `data_export/account.py` (until WBS-1.1 gives its own) | Name, e-mail, role, institution, e-mail verification time |
| `profile.json` | `data_export/account.py` (until WBS-3.1 gives its own) | Education, skills, languages, projects, interests, preferences |
| `cv.pdf`, `cv_summary.json` | `profiles/export.py` (WBS-3.1 and WBS-4.2, #253) | Original uploaded PDF and current summary when available |
| `applications.*`, `application_history.csv` | `applications/export.py` (WBS-6.1) | A student's applications and each status change, with who made it (you / opportunity owner) |
| `interest_requests.*` | `applications/export.py` (WBS-6.1) | Requests sent and received; the other person only by role |
| `opportunities.*` | `opportunities/export.py` (WBS-5.1) | An owner's opportunities with their requirements |
| `board_posts.*`, `board_votes.*`, `board_memberships.*`, `reports.*` | `boards/export.py` (WBS-9.1) | Own posts, votes, memberships and the reports the user made |
| `hidden_opportunities.*` | `eligibility/export.py` (WBS-7.1, #139) | The opportunities a student hid: title, institution and time. A closed one stays; a deleted one is gone with its mark |

**Private CV files.** Only verified students receive CV files. A student without a CV gets
the rest of the archive as usual. For a current CV, the exporter reads the original PDF
from the verified private volume. It includes
the stored summary only when ready under the current consent revision. It does not generate
a new summary or include storage keys. A student who uploaded under an older revision still
receives the original PDF. The bilingual archive README explains that a summary
created under older consent terms may still be stored and is omitted. Exporting data
does not delete that summary or renew consent.

The recorded PDF size counts toward the shared 50 MiB limit before the file is opened.
The read checks that size and runs off the event loop. If a CV exists but the private
runtime is disabled, the file is missing or its size has changed, the attempt fails without a
partial archive, and the job is tried again (see the job below).

**Never in the zip:** password hashes, tokens and other secrets; another user's e-mail, name, id
or post text (their posts appear only by thread title and link, as on the pages); an owner does
not get the applicants' data; reports *about* the user (they would reveal the reporter); admin
audit entries; embeddings. The PostgreSQL test seeds a second student and an owner with known
e-mails, names and text and checks that none of them is in the zip.

**Not exported yet** (named in the README): credits and AI
allowance (WBS-11.1, #172), notifications and preferences (WBS-12.1, #174), AI runs and chatbot
conversations (WBS-10.3, exporter tracked in #253).

## Adding an exporter

A module adds a class with `async def export(self, user: CurrentUser) -> list[ExportFile]` that
reads only its own tables through the shared `Database` session with `read_rows` (no own
transaction: the service opens the snapshot, and `read_rows` counts the rows against the size
budget), builds files with `json_file`, `csv_file` or `list_files` from
`app/data_export/archive.py`, returns `[]` when the user has no data, and is added to the list in
`app/main.py`. Remove the area from `PENDING_AREAS` and add a PostgreSQL test with a seeded user
and a second user whose data must not appear.

## Still open in #253

- Part 2: an exporter for each remaining area (credits and AI allowance, notifications and their
  preferences, AI runs, chatbot conversations, hidden opportunities), each by its module owner.
- Part 3: the requirement ID of the export in the Requirements Specification, and the consent and
  privacy text that names it.
