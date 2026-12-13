"""MC-14 fixed-window health monitor; standard library only."""
import argparse
import csv
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener, Request

UTC = timezone.utc
INTERVAL = 300
COUNT = 2016
MAX_FAILURES = 10
GRACE = 15

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def timestamp(value):
    result = datetime.fromisoformat(value)
    if result.tzinfo is None or result.microsecond or result.second or result.minute % 5:
        raise ValueError('Use an offset-aware timestamp on a five-minute boundary.')
    return result.astimezone(UTC)


def validate_url(url, rehearsal):
    parts = urlsplit(url)
    if parts.scheme not in ({'https', 'http'} if rehearsal else {'https'}):
        raise ValueError('HTTPS required outside rehearsal mode.')
    if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError('Use a plain health URL without credentials, query or fragment.')


def check(url, service):
    try:
        with build_opener(NoRedirect()).open(Request(url, headers={'Accept': 'application/json'}), timeout=10) as response:
            data = json.loads(response.read(4096))
            return response.status == 200 and isinstance(data, dict) and data.get('status') == 'ok' and data.get('service') == service
    except (OSError, ValueError, TypeError):
        return False


def slot_state(now, planned):
    delay = (now - planned).total_seconds()
    return 'wait' if delay < 0 else 'missed' if delay > GRACE else 'check'


def summarize(rows, rehearsal):
    failed = sum(row['result'] != 'healthy' for row in rows)
    complete = len(rows) == COUNT
    return {'checks': len(rows), 'failed': failed, 'healthy_percent': round(100 * (len(rows) - failed) / COUNT, 4), 'complete': complete, 'target_met': complete and failed <= MAX_FAILURES and not rehearsal, 'deployment_identity_independently_verified': False, 'rehearsal': rehearsal}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True)
    parser.add_argument('--service', choices=['backend', 'frontend'], required=True)
    parser.add_argument('--start', required=True, help='ISO 8601 timestamp with offset, five-minute boundary')
    parser.add_argument('--release', required=True, help='Exact deployment commit or rehearsal identifier')
    parser.add_argument('--output', required=True, type=Path, help='New directory for metadata and CSV')
    parser.add_argument('--rehearsal', action='store_true', help='Allow HTTP; never qualifies as release evidence')
    args = parser.parse_args()
    try:
        start = timestamp(args.start)
        validate_url(args.url, args.rehearsal)
    except ValueError as exc:
        parser.error(str(exc))
    meta = {'url': args.url, 'service': args.service, 'release': args.release, 'start_utc': start.isoformat(), 'end_exclusive_utc': (start + timedelta(seconds=COUNT * INTERVAL)).isoformat(), 'interval_seconds': INTERVAL, 'expected_checks': COUNT, 'max_failures': MAX_FAILURES, 'grace_seconds': GRACE, 'rehearsal': args.rehearsal}
    args.output.mkdir(parents=True, exist_ok=True)
    meta_path = args.output / 'window.json'
    csv_path = args.output / 'checks.csv'
    fields = ['slot', 'scheduled_utc', 'observed_utc', 'result']
    if meta_path.exists():
        if json.loads(meta_path.read_text()) != meta:
            parser.error('Existing window has different settings; choose a different output directory.')
    else:
        if csv_path.exists():
            parser.error('CSV exists without window metadata; choose a different directory.')
        with meta_path.open('x') as f:
            json.dump(meta, f, indent=2)
    rows = []
    if csv_path.exists():
        with csv_path.open(newline='') as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != fields:
                parser.error('Unexpected CSV header.')
            rows = list(reader)
        if len(rows) > COUNT or any(r['slot'] != str(i) or r['scheduled_utc'] != (start + timedelta(seconds=i * INTERVAL)).isoformat() or r['result'] not in {'healthy', 'unhealthy', 'missed'} for i, r in enumerate(rows)):
            parser.error('Existing CSV does not contain a contiguous valid window prefix.')
    with csv_path.open('a', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        if f.tell() == 0:
            writer.writeheader()
            f.flush()
        for i in range(len(rows), COUNT):
            planned = start + timedelta(seconds=i * INTERVAL)
            while slot_state(datetime.now(UTC), planned) == 'wait':
                time.sleep(min(5, max(0, (planned - datetime.now(UTC)).total_seconds())))
            observed = datetime.now(UTC)
            state = slot_state(observed, planned)
            result = 'missed' if state == 'missed' else 'healthy' if check(args.url, args.service) else 'unhealthy'
            row = {'slot': str(i), 'scheduled_utc': planned.isoformat(), 'observed_utc': observed.isoformat(), 'result': result}
            writer.writerow(row)
            f.flush()
            rows.append(row)
    report = summarize(rows, args.rehearsal)
    (args.output / 'summary.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    return 0 if report['target_met'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
