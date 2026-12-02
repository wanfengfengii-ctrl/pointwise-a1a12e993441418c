from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from counter.follow import follow_reference
from counter.issue import issue_entrance
from counter.receipts import get_receipt
from counter.repository import IssueRepository
from handover.closing import close_shift, get_report
from handover.repository import HandoverRepository
from handover.shift import register_shifts
from manuscript.drafts import save_draft
from manuscript.repository import DraftRepository
from proof.repository import ProofRepository
from proof.sheets import create_proof
from release.approval import approve_edition
from release.repository import EditionRepository


_DEFAULT_SHIFTS = ('early', 'late')
_MAX_ID = (1 << 63) - 1
_POST_ROUTES = {
    '/drafts': (save_draft, {'book': str, 'paragraphs': list, 'references': list}, 201),
    '/proofs': (create_proof, {'draft_id': int, 'lines_per_page': object}, 201),
    '/editions': (approve_edition, {'proof_id': int, 'entrances': list}, 201),
    '/issues': (issue_entrance, {'edition_id': int, 'entrance': str, 'shift_id': str}, 201),
    '/follow': (follow_reference, {'source_issue_id': int, 'reference_id': str, 'shift_id': str}, 201),
    '/handovers': (close_shift, {'shift_id': str}, 200),
}
_GET_ROUTES = {'issues': get_receipt, 'handovers': get_report}


def _connect(database: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(database, timeout=5)
    connection.execute('PRAGMA foreign_keys = ON')
    return connection


def initialize_store(database: str | Path, shifts: tuple[str, ...] = _DEFAULT_SHIFTS) -> None:
    with closing(_connect(Path(database))) as connection, connection:
        connection.execute('BEGIN IMMEDIATE')
        DraftRepository(connection).initialize()
        ProofRepository(connection).initialize()
        EditionRepository(connection).initialize()
        HandoverRepository(connection).initialize()
        IssueRepository(connection).initialize()
        register_shifts(connection, shifts)


class _WorkshopServer(ThreadingHTTPServer):
    def __init__(self, database: Path, port: int):
        self.database = database
        super().__init__(('127.0.0.1', port), WorkshopRequestHandler)


class WorkshopRequestHandler(BaseHTTPRequestHandler):
    server: _WorkshopServer

    def _send_json(self, status: int, data: dict) -> None:
        response = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(response)))
        self.end_headers()
        self.wfile.write(response)

    def _read_json(self) -> object:
        if self.headers.get_content_type() != 'application/json':
            raise ValueError('expected an application/json body')
        header = self.headers.get('Content-Length', '')
        if not header.isascii() or not header.isdecimal():
            raise ValueError('expected Content-Length')
        length = int(header)
        if length > sys.maxsize:
            raise ValueError('invalid Content-Length')
        body = self.rfile.read(length)
        if len(body) != length:
            raise ValueError('truncated request body')
        payload = json.loads(body.decode('utf-8'))
        # Reject escaped lone surrogates before an identifier reaches SQLite.
        json.dumps(payload, ensure_ascii=False).encode('utf-8')
        return payload

    @staticmethod
    def _validate_arguments(payload: object, fields: dict[str, type]) -> dict:
        if not isinstance(payload, dict) or set(payload) != fields.keys():
            raise ValueError(f'expected exactly these fields: {", ".join(fields)}')
        for name, kind in fields.items():
            value = payload[name]
            if kind is object:
                continue
            if type(value) is not kind:
                raise ValueError(f'{name} must be a {kind.__name__}')
            if kind is int and not 1 <= value <= _MAX_ID:
                raise ValueError(f'{name} must be a positive record id')
            if kind is str and not value.strip():
                raise ValueError(f'{name} must be nonblank')
        return payload

    def _perform(self, operation, arguments: dict, status: int, *, write: bool) -> None:
        try:
            with closing(_connect(self.server.database)) as connection, connection:
                if write:
                    connection.execute('BEGIN IMMEDIATE')
                result = operation(connection, **arguments)
        except (ValueError, LookupError) as error:
            if type(error) is ValueError:
                self._send_json(422, {'error': str(error)})
            elif type(error) is LookupError:
                self._send_json(404, {'error': str(error)})
            else:
                raise
            return
        except sqlite3.DatabaseError as error:
            self.log_error('database operation failed: %s', error)
            self._send_json(500, {'error': 'database operation failed'})
            return
        self._send_json(status, result)

    def do_POST(self) -> None:
        route = _POST_ROUTES.get(self.path.partition('?')[0])
        if route is None:
            self._send_json(404, {'error': 'unknown route'})
            return
        operation, fields, success = route
        try:
            payload = self._read_json()
        except (ValueError, RecursionError):
            self._send_json(400, {'error': 'expected a complete UTF-8 JSON request'})
            return
        try:
            arguments = self._validate_arguments(payload, fields)
        except ValueError as error:
            self._send_json(422, {'error': str(error)})
            return
        self._perform(operation, arguments, success, write=True)

    def do_GET(self) -> None:
        match = re.fullmatch(r'/(issues|handovers)/([0-9]{1,19})', self.path.partition('?')[0])
        if match is None or not 1 <= int(match[2]) <= _MAX_ID:
            self._send_json(404, {'error': 'unknown route or record id'})
            return
        collection, raw_id = match.groups()
        argument = 'issue_id' if collection == 'issues' else 'handover_id'
        self._perform(_GET_ROUTES[collection], {argument: int(raw_id)}, 200, write=False)

    def log_request(self, code='-', size='-') -> None:
        # The operator receives each business result in the HTTP response.
        pass


def serve(
    database: str | Path, *, port: int = 8080, shifts: tuple[str, ...] = _DEFAULT_SHIFTS
) -> _WorkshopServer:
    path = Path(database).resolve()
    initialize_store(path, shifts)
    return _WorkshopServer(path, port)


def main() -> int:
    parser = argparse.ArgumentParser(description='Serve the print workshop on loopback.')
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('--port', default=8080, type=int)
    parser.add_argument('--shift', action='append', help='register a shift, repeat to register more')
    options = parser.parse_args()
    shifts = tuple(options.shift) if options.shift else _DEFAULT_SHIFTS
    with serve(options.db, port=options.port, shifts=shifts) as server:
        print(f'Workshop listening on http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
