# Data export · #140, first phase

A logged-in user of any role downloads the data that SynapseITU holds about them as one zip file
(customer request of 2026-12-11). This first phase answers at once; the background job follows
when its dependencies exist (see the end of this page).

## Flow

1. "Export my data" on the account page. The user enters the password again, as for account
   deletion (FR-09).
2. `POST /data-exports` with `{"password": "…"}`. The server checks the password (Argon2id, off
   the event loop), then runs every exporter in **one read-only snapshot**
   (`Database.snapshot()`, REPEATABLE READ), so the files agree with each other: a change saved
   by another request during the export is in none of them.
3. The answer is `{"filename", "content_type", "content_base64"}` with `Cache-Control: no-store`.
   The browser's authenticated request helper reads JSON answers only, so the zip comes as
   base64; the page saves it as a file and keeps neither the password nor the file.

| Answer | When |
|---|---|
| 200 | The zip. |
| 401 `not_authenticated` | No login, or the account no longer exists. |
| 403 `account_suspended` | A suspended account (the shared rule of every route). |
| 422 `invalid_password` | Wrong password; field `password`. A missing password is `validation_failed`. |
| 429 `export_rate_limited` | An export of the same user is running, or the user's password was accepted for an export less than a minute ago. Checked before the password. |
| 503 `export_unavailable` | An exporter failed. Never a partial zip; details stay in the log. |
| 503 `export_too_large` | The data is over 20 MiB. The export stops if the rows or PDF would exceed the shared limit. No zip. |
| 503 `not_configured` | No database. |

No AI provider is called and no AI allowance is used.

**Limits of one request** (review of #183). The zip is built in memory and sent as base64, so
the service bounds it: one export at a time for each user, and a one-minute pause that starts
when the password is accepted, so an export that failed or was too large cannot be repeated at
once either (a wrong password does not start it). The size is bounded while the data is read,
not only at the end (second review of #183): the exporters read rows with `read_rows` from
`app/data_export/budget.py`, which streams them from the database and counts the UTF-8 bytes of
each row against one budget of 20 MiB for the whole export (`MAX_CONTENT_BYTES`). The export
stops at the first row or file past the budget, and the files are checked again after each exporter and
at the end (the JSON answer is then about 27 MiB at most). The text rows of a large account stay
far below this. The running state lives in the memory of the backend process: with
several backend processes, each one has its own. The second phase replaces the size limit with
the background job and the 24-hour rule.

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

**Private CV files.** Only verified students receive CV files. A student without a CV gets
the rest of the archive as usual. For a current CV, the exporter reads the original PDF
from the verified private volume. It includes
the stored summary only when ready under the current consent revision. It does not generate
a new summary or include storage keys. A student who uploaded under an older revision still
receives the original PDF. The bilingual archive README explains that a summary
created under older consent terms may still be stored and is omitted. Exporting data
does not delete that summary or renew consent.

The recorded PDF size counts toward the shared 20 MiB limit before the file is opened.
The read checks that size and runs off the event loop. If a CV exists but the private
runtime is disabled, the file is missing or its size has changed, the request returns
503 `export_unavailable` without a partial archive.

**Never in the zip:** password hashes, tokens and other secrets; another user's e-mail, name, id
or post text (their posts appear only by thread title and link, as on the pages); an owner does
not get the applicants' data; reports *about* the user (they would reveal the reporter); admin
audit entries; embeddings. The PostgreSQL test seeds a second student and an owner with known
e-mails, names and text and checks that none of them is in the zip.

**Not exported yet** (named in the README): credits and AI
allowance (WBS-11.1, #172), notifications and preferences (WBS-12.1, #174), AI runs, chatbot
conversations (WBS-10.3, exporter tracked in #253) and hidden opportunities (#139: Furkan's #145).

## Adding an exporter

A module adds a class with `async def export(self, user: CurrentUser) -> list[ExportFile]` that
reads only its own tables through the shared `Database` session with `read_rows` (no own
transaction: the service opens the snapshot, and `read_rows` counts the rows against the size
budget), builds files with `json_file`, `csv_file` or `list_files` from
`app/data_export/archive.py`, returns `[]` when the user has no data, and is added to the list in
`app/main.py`. Remove the area from `PENDING_AREAS` and add a PostgreSQL test with a seeded user
and a second user whose data must not appear.

## Second phase (follow-up issue)

The acceptance criteria of #140 that need the shared outbox (#174) and private file storage:
a background job with the NFR-18 retry rule, the "in preparation" state, the notification with a
link when the file is ready, the 24-hour expiry ("expired" link), one export per user per 24 hours,
and removing export files with the account. The requirement ID, and the
consent and privacy text that names the export, go into the requirements documents.
