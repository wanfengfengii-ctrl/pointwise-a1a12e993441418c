"""Workshop preview and HTTP exercise for a desk and a pickup machine."""
import argparse
import json
import socket
import subprocess
import sys
import time
from collections import deque
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory

from counter.http import WorkshopRequestHandler, serve


ROOT = Path(__file__).resolve().parent


class PreviewHandler(WorkshopRequestHandler):
    def do_GET(self):
        if self.path == "/ready":
            self._send_json(200, {"ready": True})
        else:
            super().do_GET()


def preview(db, port):
    with serve(db, port=port) as server:
        server.RequestHandlerClass = PreviewHandler
        server.serve_forever()


class Endpoint:
    def __init__(self, db, *, device=False):
        self.db = db
        self.device = device
        self.process = None
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            self.port = reserved.getsockname()[1]

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_error):
        self.stop()

    def start(self):
        db_args = ["--db", str(self.db), "--port", str(self.port)]
        if self.device:
            argv = ["-m", "counter.http", *db_args, "--device"]
            path, expected = "/pickups/9223372036854775807", 404
        else:
            argv = [str(ROOT / "pickup_lab.py"), "start", *db_args]
            path, expected = "/ready", 200
        self.process = subprocess.Popen([sys.executable, "-B", *argv], cwd=ROOT)
        try:
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError(f"service exited with {self.process.returncode}: {argv}")
                try:
                    status, _ = self.request(path)
                    if status == expected:
                        return
                except (OSError, HTTPException):
                    pass
                time.sleep(0.03)
            raise RuntimeError(f"service did not become ready: {argv}")
        except BaseException:
            self.stop()
            raise

    def stop(self):
        if self.process is None:
            return
        if self.process.poll() is None:
            self.process.terminate()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        self.process = None

    def request(self, path, payload=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            if payload is None:
                conn.request("GET", path)
            else:
                conn.request("POST", path, json.dumps(payload).encode(),
                             {"Content-Type": "application/json"})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def expect(self, path, payload=None, *, status=200):
        actual, body = self.request(path, payload)
        if actual != status:
            raise AssertionError((path, status, actual, body))
        return body


def exchange(endpoint, item):
    return endpoint.expect("/pickup-exchange", {"item": item})["items"]


def relay(sender, receiver, items):
    pending = deque((sender, receiver, item) for item in items)
    delivered = set()
    while pending:
        src, dst, item = pending.popleft()
        key = (dst.port, json.dumps(item, sort_keys=True))
        if key not in delivered:
            delivered.add(key)
            pending.extend((dst, src, reply) for reply in exchange(dst, item))


def publish(desk):
    route = json.loads((ROOT / "samples" / "route.json").read_text(encoding="utf-8"))
    draft = desk.expect("/drafts", route["draft"], status=201)
    proof = desk.expect("/proofs", {"draft_id": draft["draft_id"],
                        "lines_per_page": route["lines_per_page"]}, status=201)
    edition = desk.expect("/editions", {"proof_id": proof["proof_id"],
                          "entrances": route["entrances"]}, status=201)
    return edition["edition"]["edition_id"]


def exercise(root, *, cover_first):
    with Endpoint(root / "desk.sqlite3") as desk, Endpoint(root / "device.sqlite3", device=True) as machine:
        edition = publish(desk)
        cover_request = {"request_id": "cover", "shift_id": "early", "edition_id": edition, "entrance": "main"}
        detail_request = {**cover_request, "request_id": "detail", "entrance": "detail"}
        cover = desk.expect("/pickup-tickets", cover_request, status=201)
        detail = desk.expect("/pickup-tickets", detail_request, status=201)
        a, b = cover["ticket_id"], detail["ticket_id"]
        relay(desk, machine, cover["items"])
        if cover_first:
            desk.stop()
            first = machine.expect("/pickups", {"ticket_id": a}, status=201)
            desk.start()
        transfer_request = {"request_id": "change", "from_shift": "early", "to_shift": "late"}
        transfer = desk.expect("/pickup-transfers", transfer_request, status=202)
        transfer_id = transfer["transfer_id"]
        early_request = {"shift_id": "early"}
        late_request = {"shift_id": "late"}
        assert desk.expect("/handovers", early_request, status=202)["missing"]
        assert desk.expect("/handovers", late_request, status=202)["missing"]
        assert desk.expect("/pickup-tickets", cover_request, status=201)["ticket_id"] == a
        desk.expect("/pickup-tickets", {**cover_request, "request_id": "new"}, status=409)
        relay(desk, machine, transfer["items"])
        if cover_first:
            relay(machine, desk, first["items"])
        desk.expect(f"/pickup-transfers/{transfer_id}")
        early = desk.expect("/handovers", early_request)
        assert early["count"] == int(cover_first)
        assert b in desk.expect("/handovers", late_request, status=202)["missing"]

        desk.stop()
        machine.stop()
        machine.start()
        late_items = []
        for item in detail["items"]:
            late_items.extend(exchange(machine, item))
        machine.expect(f"/pickups/{b}", status=202)
        cover_again = machine.expect("/pickups", {"ticket_id": a}, status=201)
        if cover_first:
            assert cover_again["receipt"] == first["receipt"]
        detail_first = machine.expect("/pickups", {"ticket_id": b}, status=201)
        for item in detail["items"]:
            late_items.extend(exchange(machine, item))
        assert machine.expect("/pickups", {"ticket_id": b}, status=201)["receipt"] == detail_first["receipt"]
        assert machine.expect(f"/pickups/{a}")["receipt"] == cover_again["receipt"]
        for pickup, ticket_id, page, shift in (
            (cover_again, a, "A", "early" if cover_first else "late"),
            (detail_first, b, "B", "late"),
        ):
            receipt = pickup["receipt"]
            assert (receipt["ticket_id"], receipt["edition_id"], receipt["page"]["page_id"],
                    receipt["range"], receipt["shift_id"], receipt["transfer_id"]) == (
                        ticket_id, edition, page, {"first": 1, "last": 4}, shift,
                        None if shift == "early" else transfer_id,
                    )
        desk.start()
        relay(machine, desk, late_items + cover_again["items"] + detail_first["items"])
        late = desk.expect("/handovers", late_request)
        assert desk.expect("/handovers", early_request) == early
        early_id = early["handover_id"]
        assert desk.expect(f"/handovers/{early_id}") == early
        expected = [["A"], ["B"]] if cover_first else [[], ["A", "B"]]
        actual = [[entry["page_id"] for entry in report["entries"]] for report in (early, late)]
        assert actual == expected and late["count"] == len(expected[1])
        evidence = {pickup["receipt"]["ticket_id"]: pickup["receipt"] for pickup in (cover_again, detail_first)}
        for report in (early, late):
            for entry in report["entries"]:
                source = entry["source"]
                receipt = evidence[source["ticket_id"]]
                assert source["kind"] == "pickup" and receipt["shift_id"] == report["shift_id"]
                assert (entry["edition_id"], entry["range"]) == (edition, receipt["range"])
                assert (source["device_issue_id"], source["transfer_id"]) == (
                    receipt["device_issue_id"], receipt["transfer_id"],
                )
        print("POINTWISE_SCENARIO " + json.dumps({"case_id": "cover-first" if cover_first else "transfer-first",
              "expected": expected, "actual": actual, "early": early, "late": late}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    start = actions.add_parser("start")
    start.add_argument("--db", default="workshop.sqlite3", type=Path)
    start.add_argument("--host", default="127.0.0.1", choices=("127.0.0.1",))
    start.add_argument("--port", default=8080, type=int)
    actions.add_parser("preview-check")
    actions.add_parser("exercise")
    args = parser.parse_args()
    if args.action == "start":
        preview(args.db, args.port)
    elif args.action == "preview-check":
        with TemporaryDirectory() as tmp, Endpoint(Path(tmp) / "preview.sqlite3") as desk:
            assert desk.expect("/ready") == {"ready": True}
    else:
        for before in (True, False):
            with TemporaryDirectory() as tmp:
                exercise(Path(tmp), cover_first=before)


if __name__ == "__main__":
    main()
