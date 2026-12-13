# MC-14 monitoring candidate

For Furkan's deployment/measurement review. Does not change NFR-21 or the merged Test Specification. The existing requirement remains 99.5% healthy production checks over seven days at five-minute intervals (2,016 checks; at most 10 failures). No deployed service or seven-day run has been verified. Nominal start December 14, 2026, with exact submission cutoff and environment to be confirmed.

Use Python 3.13 and a single monitor process per output directory, on a reliable independent host with synchronized clock. The script accepts the agreed service health URL and a release identifier, records a fixed UTC window, rejects redirects and wrong-service responses, and counts missing slots rather than shrinking the denominator. HTTP is only available with --rehearsal and never qualifies for release evidence. No credentials in the URL. Example with a placeholder, not an actual host:

```sh
python scripts/monitoring/uptime_monitor.py --url https://approved-demo.example/health --service backend --start 2026-12-14T00:00:00+03:00 --release APPROVED_COMMIT_SHA --output /path/to/private/evidence
```

Run only after the team confirms the host, endpoint(s), TLS trust, start and cutoff, release identity, monitoring responsibility and applicable TA approval. If both services must be monitored, use separate output directories and have the owner agree how to combine the slots. Resume with identical arguments only after the previous process stops. No concurrent-writer protection; do not run two instances into one directory. Keep the CSV, window metadata and summary, record deployment changes/outages separately, and do not mix releases or retrospectively backfill health successes. Review the entire elapsed window before reporting a result. The script does not independently verify deployment identity, clocks or log integrity; target_met is just a threshold/HTTPS-mode calculation, not sign-off. An incomplete/earlier HTTP baseline cannot replace a release measurement without explicit approved exception. No persistent scheduler or service has been installed.

Validation: five local unittest groups passed against the exact script blob (timestamp and URL validation, scheduling boundary, summary 10/11 failures and incomplete/rehearsal outcomes, real loopback HTTP success/wrong-service/error/redirect). Long-duration execution, crash recovery under concurrent writers, real HTTPS and deployment operation remain untested. AI assistance: ChatGPT GPT-6.2; human review time and token count unknown.
