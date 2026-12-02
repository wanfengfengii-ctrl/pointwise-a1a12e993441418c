import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from counter.http import serve


_SAMPLE_DIRECTORY = Path(__file__).resolve().parents[1] / 'samples'


def sample(name='route'):
    return json.loads((_SAMPLE_DIRECTORY / f'{name}.json').read_text(encoding='utf-8'))


class WorkshopCase(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / 'workshop.sqlite3'
        self.opener = build_opener(ProxyHandler({}))
        self.server = None
        self.addCleanup(self.stop)
        self.start()

    def start(self, shifts=('early', 'late')):
        self.server = serve(self.database, port=0, shifts=shifts)
        self.origin = f'http://127.0.0.1:{self.server.server_port}'
        self.worker = Thread(
            target=self.server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True
        )
        self.worker.start()

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.worker.join(timeout=5)
            self.assertFalse(self.worker.is_alive(), 'HTTP service did not stop')
            self.server = None

    def restart(self, shifts=('early', 'late')):
        self.stop()
        self.start(shifts)

    def request(self, path, payload=None, *, status=200):
        headers = {}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        request = Request(self.origin + path, data=body, headers=headers)
        try:
            response = self.opener.open(request, timeout=5)
        except HTTPError as error:
            response = error
        with closing(response):
            result = json.load(response)
            self.assertEqual(response.code, status, result)
        return result

    def sql_value(self, statement, parameters=()):
        uri = self.database.as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            return connection.execute(statement, parameters).fetchone()[0]

    def current_id(self, book='courtyard'):
        return self.sql_value('SELECT edition_id FROM current_editions WHERE book = ?', (book,))

    def save(self, draft):
        return self.request('/drafts', draft, status=201)

    def prove(self, draft_id, lines=4, *, status=201):
        return self.request('/proofs', {'draft_id': draft_id, 'lines_per_page': lines}, status=status)

    def approve(self, proof_id, entrances, *, status=201):
        return self.request('/editions', {'proof_id': proof_id, 'entrances': entrances}, status=status)

    def publish(self, case=None):
        if case is None:
            case = sample()
        draft = self.save(case['draft'])
        proof = self.prove(draft['draft_id'], case['lines_per_page'])
        return self.approve(proof['proof_id'], case['entrances'])['edition']

    def issue(self, edition_id, entrance='main', shift_id='early', *, status=201):
        return self.request('/issues', {
            'edition_id': edition_id, 'entrance': entrance, 'shift_id': shift_id,
        }, status=status)

    def follow(self, source_issue_id, reference_id='read-detail', shift_id='early', *, status=201):
        return self.request('/follow', {
            'source_issue_id': source_issue_id, 'reference_id': reference_id, 'shift_id': shift_id,
        }, status=status)

    def receipt(self, issue_id, *, status=200):
        return self.request(f'/issues/{issue_id}', status=status)

    def handover(self, shift_id='early', *, status=200):
        return self.request('/handovers', {'shift_id': shift_id}, status=status)

    def report(self, handover_id, *, status=200):
        return self.request(f'/handovers/{handover_id}', status=status)

    def machine(self, *, database=None):
        database = database or self.database.with_name('machine.sqlite3')
        server = serve(database, port=0, device=True)
        self.addCleanup(server.server_close)
        worker = Thread(
            target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True
        )
        worker.start()

        def stop_worker():
            server.shutdown()
            worker.join(timeout=5)
            self.assertFalse(worker.is_alive(), 'pickup machine did not stop')

        self.addCleanup(stop_worker)
        return _Client(f'http://127.0.0.1:{server.server_port}', self, server, worker)


class _Client:
    def __init__(self, origin, case, server, worker):
        self.origin = origin
        self.case = case
        self.server = server
        self.worker = worker

    def stop(self):
        self.server.shutdown()
        self.worker.join(timeout=5)
        self.case.assertFalse(self.worker.is_alive(), 'pickup machine did not stop')

    def request(self, path, payload=None, *, status=200):
        headers = {}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        request = Request(self.origin + path, data=body, headers=headers)
        try:
            response = self.case.opener.open(request, timeout=5)
        except HTTPError as error:
            response = error
        with closing(response):
            result = json.load(response)
            self.case.assertEqual(response.code, status, result)
        return result
