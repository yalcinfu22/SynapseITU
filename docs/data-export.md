# Data export · #140, first phase

A logged-in user of any role downloads the data that SynapseITU holds about them as one zip file
(customer request of 2026-12-11). This first phase answers at once; the background job follows
when its dependencies exist (see the end of this page).

## Flow

1. "Export my data" on the account page. The user enters the password again, as for account
   deletion (FR-09).
2. `POST /data-exports` with `{"password": "…"}`. The server checks the password (Argon2id, off
   the event loop), then runs every exporter in **one transaction**, so the files agree with
   each other.
3. The answer is `{"filename", "content_type", "content_base64"}` with `Cache-Control: no-store`.
   The browser's authenticated request helper reads JSON answers only, so the zip comes as
   base64; the page saves it as a file and keeps neither the password nor the file.

| Answer | When |
|---|---|
| 200 | The zip. |
| 401 `not_authenticated` | No login, or the account no longer exists. |
| 403 `account_suspended` | A suspended account (the shared rule of every route). |
| 422 `invalid_password` | Wrong password; field `password`. A missing password is `validation_failed`. |
| 503 `export_unavailable` | An exporter failed. Never a partial zip; details stay in the log. |
| 503 `not_configured` | No database. |

No AI provider is called and no AI allowance is used.

## Content of the zip

`README.txt` in Turkish and English: the time, each file with its meaning, the areas not exported
yet and what is never in the file. Lists come as JSON (every detail, nested values such as the
status history) and CSV (a table with a byte order mark, so spreadsheets read Turkish letters).
Field names are words, dates are ISO 8601, titles replace internal ids.

| File | Exporter (module) | Content |
|---|---|---|
| `account.json` | `data_export/account.py` (until WBS-1.1 gives its own) | Name, e-mail, role, institution, e-mail verification time |
| `profile.json` | `data_export/account.py` (until WBS-3.1 gives its own) | Education, skills, projects, interests, preferences |
| `applications.*`, `application_history.csv` | `applications/export.py` (WBS-6.1) | A student's applications and each status change, with who made it (you / opportunity owner) |
| `interest_requests.*` | `applications/export.py` (WBS-6.1) | Requests sent and received; the other person only by role |
| `opportunities.*` | `opportunities/export.py` (WBS-5.1) | An owner's opportunities with their requirements |
| `board_posts.*`, `board_votes.*`, `board_memberships.*`, `reports.*` | `boards/export.py` (WBS-9.1) | Own posts, votes, memberships and the reports the user made |

**Never in the zip:** password hashes, tokens and other secrets; another user's e-mail, name, id
or post text (their posts appear only by thread title and link, as on the pages); an owner does
not get the applicants' data; reports *about* the user (they would reveal the reporter); admin
audit entries; embeddings. The PostgreSQL test seeds a second student and an owner with known
e-mails, names and text and checks that none of them is in the zip.

**Not exported yet** (named in the README): CV file and summary (WBS-3.1/4.2), credits and AI
allowance (WBS-11.1, #172), notifications and preferences (WBS-12.1, #174), AI runs, chatbot
conversations (held only in memory today) and hidden opportunities (#139: Furkan's #145).

## Adding an exporter

A module adds a class with `async def export(self, user: CurrentUser) -> list[ExportFile]` that
reads only its own tables through the shared `Database` session (no own transaction: the service
opens one), builds files with `json_file`, `csv_file` or `list_files` from
`app/data_export/archive.py`, returns `[]` when the user has no data, and is added to the list in
`app/main.py`. Remove the area from `PENDING_AREAS` and add a PostgreSQL test with a seeded user
and a second user whose data must not appear.

## Second phase (follow-up issue)

The acceptance criteria of #140 that need the shared outbox (#174) and private file storage:
a background job with the NFR-18 retry rule, the "in preparation" state, the notification with a
link when the file is ready, the 24-hour expiry ("expired" link), one export per user per 24 hours,
the original CV PDF, and removing export files with the account. The requirement ID, and the
consent and privacy text that names the export, go into the requirements documents.
