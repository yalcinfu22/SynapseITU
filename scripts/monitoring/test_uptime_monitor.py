import csv
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
import uptime_monitor as m

START = datetime(2026, 12, 14, tzinfo=timezone.utc)

class MonitorTests(unittest.TestCase):
    def test_timestamp(self):
        self.assertEqual(m.timestamp('2026-12-14T03:00:00+03:00'), START)
        for value in ('2026-12-14T00:00:00', '2026-12-14T00:01:00+00:00'):
            with self.assertRaises(ValueError): m.timestamp(value)

    def test_url(self):
        m.validate_url('https://example.test/health', False)
        m.validate_url('http://localhost/health', True)
        for url in ('http://localhost/health', 'https://a:b@example.test/', 'https://example.test/?q=1', 'https://example.test:xyz/'):
            with self.assertRaises(ValueError): m.validate_url(url, False)

    def test_slot_boundaries(self):
        self.assertEqual(m.slot_state(START-timedelta(seconds=1), START), 'wait')
        self.assertEqual(m.slot_state(START+timedelta(seconds=15), START), 'check')
        self.assertEqual(m.slot_state(START+timedelta(seconds=16), START), 'missed')

    def test_threshold_and_window(self):
        rows = [{'result':'healthy'}]*2006 + [{'result':'missed'}]*10
        self.assertTrue(m.summarize(rows, False, True)['target_met'])
        self.assertFalse(m.summarize(rows, False, False)['target_met'])
        self.assertFalse(m.summarize(rows, True, True)['target_met'])
        self.assertFalse(m.summarize(rows[1:]+[{'result':'unhealthy'}], False, True)['target_met'])
        self.assertEqual(m.summarize(rows[:5], False)['unrecorded'], 2011)

    def test_exclusive_lock(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            with m.exclusive_window(p):
                with self.assertRaises(ValueError):
                    with m.exclusive_window(p): pass
            with m.exclusive_window(p): pass
            self.assertFalse((p/'.monitor.lock').exists())

    def test_lock_release_on_exception(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            with self.assertRaises(RuntimeError):
                with m.exclusive_window(p): raise RuntimeError()
            self.assertFalse((p/'.monitor.lock').exists())

    def test_resume_validation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'checks.csv'
            def write(row):
                with p.open('w',newline='') as f:
                    w=csv.DictWriter(f,fieldnames=m.FIELDS); w.writeheader(); w.writerow(row)
            now=START+timedelta(hours=1)
            row={'slot':'0','scheduled_utc':START.isoformat(),'observed_utc':START.isoformat(),'result':'healthy'}
            write(row); self.assertEqual(m.load_rows(p,START,now),[row])
            for bad in ({'slot':'1'},{'observed_utc':''},{'observed_utc':(START+timedelta(seconds=16)).isoformat()},{'observed_utc':(now+timedelta(seconds=1)).isoformat()},{'result':'missed'},{'observed_utc':'2026-12-14T00:00:00'}):
                write(row|bad)
                with self.assertRaises(ValueError): m.load_rows(p,START,now)
            late=row|{'observed_utc':now.isoformat(),'result':'missed'}
            write(late); self.assertEqual(m.load_rows(p,START,now),[late])

    def test_truncated_record(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'checks.csv'
            p.write_text(','.join(m.FIELDS)+'\n0,'+START.isoformat()+','+START.isoformat()+',healthy')
            with self.assertRaises(ValueError): m.load_rows(p,START,START)

    def test_atomic_json(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'summary.json'
            m.atomic_json(p,{'complete':False}); m.atomic_json(p,{'complete':True})
            self.assertEqual(json.loads(p.read_text()),{'complete':True})
            self.assertFalse(p.with_suffix('.json.tmp').exists())

    def test_expired_window_and_resume(self):
        with tempfile.TemporaryDirectory() as d, patch.object(m,'COUNT',3), patch.object(m,'MAX_FAILURES',0), patch.object(m,'check') as check:
            args=SimpleNamespace(url='http://localhost/health',service='backend',release='synthetic',output=Path(d),rehearsal=True)
            start=m.timestamp('2020-01-01T00:00:00+00:00')
            self.assertEqual(m.run(args,start),1)
            rows=m.load_rows(args.output/'checks.csv',start,datetime.now(timezone.utc))
            self.assertEqual([r['result'] for r in rows],['missed']*3)
            self.assertEqual(m.run(args,start),1)
            self.assertEqual(len(m.load_rows(args.output/'checks.csv',start,datetime.now(timezone.utc))),3)
            check.assert_not_called()
            args.release='different'
            with self.assertRaises(ValueError): m.run(args,start)

    def test_loopback_health(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path=='/redirect':
                    self.send_response(302); self.send_header('Location','/ok'); self.end_headers(); return
                payload={'/ok':b'{"status":"ok","service":"backend"}', '/wrong':b'{"status":"ok","service":"frontend"}', '/large':b'{"status":"ok","service":"backend"}'+b' '*5000, '/bad':b'not JSON'}.get(self.path,b'{}')
                self.send_response(503 if self.path=='/error' else 200); self.end_headers(); self.wfile.write(payload)
            def log_message(self,*args): pass
        s=ThreadingHTTPServer(('127.0.0.1',0),Handler); t=Thread(target=s.serve_forever); t.start()
        try:
            url=f'http://127.0.0.1:{s.server_port}'
            self.assertTrue(m.check(url+'/ok','backend'))
            for route in ('/redirect','/wrong','/large','/bad','/error'):
                self.assertFalse(m.check(url+route,'backend'))
        finally:
            s.shutdown(); t.join(); s.server_close()

if __name__=='__main__': unittest.main()
