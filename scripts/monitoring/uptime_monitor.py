"""MC-14 fixed-window health monitor; standard library only."""
import argparse
import csv
import json
import os
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

UTC = timezone.utc
INTERVAL = 300
COUNT = 2016
MAX_FAILURES = 10
GRACE = 15
FIELDS = ['slot', 'scheduled_utc', 'observed_utc', 'result']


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
    _ = parts.port


def check(url, service):
    try:
        with build_opener(NoRedirect()).open(Request(url, headers={'Accept': 'application/json'}), timeout=10) as response:
            body = response.read(4097)
            if len(body) > 4096:
                return False
            data = json.loads(body)
            return response.status == 200 and isinstance(data, dict) and data.get('status') == 'ok' and data.get('service') == service
    except (OSError, HTTPException, ValueError, TypeError):
        return False


def slot_state(now, planned):
    delay = (now - planned).total_seconds()
    return 'wait' if delay < 0 else 'missed' if delay > GRACE else 'check'


@contextmanager
def exclusive_window(directory):
    lock = directory / '.monitor.lock'
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError('Window is locked; verify the previous process has stopped before manually removing a stale lock.') from None
    try:
        yield
    finally:
        lock.rmdir()


def atomic_json(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('w', encoding='utf-8') as f:
        json.dump(value, f, indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporary, path)


def load_rows(path, start, now):
    if not path.exists():
        return []
    if path.stat().st_size:
        with path.open('rb') as raw:
            raw.seek(-1, os.SEEK_END)
            if raw.read(1) != b'\n':
                raise ValueError('Incomplete final CSV record; preserve evidence and investigate.')
    with path.open(newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise ValueError('Unexpected CSV header.')
        rows = list(reader)
    if len(rows) > COUNT:
        raise ValueError('Too many rows.')
    for i, row in enumerate(rows):
        planned = start + timedelta(seconds=i * INTERVAL)
        try:
            observed = datetime.fromisoformat(row['observed_utc'])
            if observed.tzinfo is None or observed > now:
                raise ValueError('Invalid observation time.')
            state = slot_state(observed, planned)
            if (set(row) != set(FIELDS) or row['slot'] != str(i)
                or row['scheduled_utc'] != planned.isoformat()
                or (row['result'] == 'missed' and state != 'missed')
                or (row['result'] in {'healthy', 'unhealthy'} and state != 'check')
                or row['result'] not in {'healthy', 'unhealthy', 'missed'}):
                raise ValueError('Invalid row.')
        except (ValueError, TypeError, KeyError):
            raise ValueError(f'Invalid resumed evidence at slot {i}; preserve the file and investigate.') from None
    return rows


def summarize(rows, rehearsal, window_elapsed=False):
    failed = sum(row['result'] != 'healthy' for row in rows)
    complete = len(rows) == COUNT and window_elapsed
    return {'checks': len(rows), 'expected_checks': COUNT, 'failed': failed,
            'unrecorded': COUNT - len(rows),
            'healthy_percent': round(100 * (len(rows) - failed) / COUNT, 4),
            'complete': complete, 'threshold_met': complete and failed <= MAX_FAILURES,
            'target_met': complete and failed <= MAX_FAILURES and not rehearsal,
            'deployment_identity_independently_verified': False, 'rehearsal': rehearsal}


def run(args, start):
    end = start + timedelta(seconds=COUNT * INTERVAL)
    meta = {'url': args.url, 'service': args.service, 'release': args.release,
            'start_utc': start.isoformat(), 'end_exclusive_utc': end.isoformat(),
            'interval_seconds': INTERVAL, 'expected_checks': COUNT,
            'max_failures': MAX_FAILURES, 'grace_seconds': GRACE, 'rehearsal': args.rehearsal}
    meta_path = args.output / 'window.json'
    csv_path = args.output / 'checks.csv'
    summary_path = args.output / 'summary.json'
    if meta_path.exists():
        if json.loads(meta_path.read_text(encoding='utf-8')) != meta:
            raise ValueError('Existing window has different settings.')
    else:
        if csv_path.exists() or summary_path.exists():
            raise ValueError('Evidence exists without window metadata.')
        atomic_json(meta_path, meta)
    rows = load_rows(csv_path, start, datetime.now(UTC))
    atomic_json(summary_path, summarize(rows, args.rehearsal, datetime.now(UTC) >= end))
    with csv_path.open('a', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if f.tell() == 0:
            writer.writeheader()
            f.flush()
            os.fsync(f.fileno())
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
            os.fsync(f.fileno())
            rows.append(row)
            atomic_json(summary_path, summarize(rows, args.rehearsal, datetime.now(UTC) >= end))
    while datetime.now(UTC) < end:
        time.sleep(min(5, max(0, (end - datetime.now(UTC)).total_seconds())))
    report = summarize(rows, args.rehearsal, True)
    atomic_json(summary_path, report)
    print(json.dumps(report))
    return 0 if report['target_met'] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True)
    parser.add_argument('--service', choices=['backend', 'frontend'], required=True)
    parser.add_argument('--start', required=True, help='ISO 8601 timestamp with offset, five-minute boundary')
    parser.add_argument('--release', required=True, help='Exact deployment commit or rehearsal identifier')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--rehearsal', action='store_true', help='Allow HTTP; never qualifies as release evidence')
    args = parser.parse_args()
    try:
        start = timestamp(args.start)
        validate_url(args.url, args.rehearsal)
        if not args.release.strip():
            raise ValueError('A release or rehearsal identifier is required.')
        args.output.mkdir(parents=True, exist_ok=True)
        with exclusive_window(args.output):
            return run(args, start)
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    raise SystemExit(main())
