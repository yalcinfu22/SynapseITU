# Admin core delivery candidate

Extracted from 388832f onto the unmounted A1 authentication source candidate. Contains users, settings and audit API, repositories and unit tests only. Optional moderation and remaining-operations router imports and composition branches are deliberately omitted; their implementation remains in the original review stack. This is not a replacement for their delivery. The adapter uses SQLAlchemy's AsyncSession directly; no second database engine. Draft admin SQL remains unnumbered. Do not mount or activate until auth, shared database/runtime dependencies, migration ownership and real PostgreSQL checks are agreed. Original database integration tests remain at 388832f. Locked CI and split compatibility validation pending.

## PostgreSQL review evidence

The reviewed, unnumbered schema is [admin-settings-audit.up.sql](database-design/drafts/admin-settings-audit.up.sql), with [rollback](database-design/drafts/admin-settings-audit.down.sql). Migration numbering and activation remain pending coordination after 010.

The opt-in [atomic settings regression](../tests/backend/integration/test_admin_settings_storage.py) applies baseline 001 and the draft schema to a disposable loopback PostgreSQL database with pgvector. It checks committed settings and audit rows through an independent connection, then forces an audit INSERT constraint failure and checks that the setting and audit count remain unchanged. Run from backend with `SYNAPSEITU_TEST_POSTGRES=1 uv run --locked python -m pytest ../tests/backend/integration/test_admin_settings_storage.py -q`. Real PostgreSQL execution of this new test is pending; router mounting remains out of scope.
