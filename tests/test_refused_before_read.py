# SPDX-License-Identifier: MIT
"""A caller without the right is refused before his body is read
(refuse-before-the-body-is-read, #529).

Measured at the ASGI boundary, not at `Request.form`: the application is
called with a `receive` that counts, so a body read by any road (multipart,
urlencoded, JSON) is seen. The rows come from the route inventory: a new
writing route is held to this without anybody adding it here.
"""
from __future__ import annotations

import asyncio

import pytest
from fastapi import Depends
from fastapi.routing import APIRoute

import inventory_app
from route_inventory import OPEN_WRITES, REFUSING
from route_rows import ROWS

MULTIPART = b"multipart/form-data; boundary=b"
UPLOAD = (b"--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.csv\"\r\n"
          b"\r\nnaam\r\nx\r\n--b--\r\n")
BODIES = {"multipart": (MULTIPART, UPLOAD),
          "not JSON": (b"application/json", b"{nope")}

WRITES = [r for r in ROWS if r.method not in ("GET", "HEAD") and r.policy in REFUSING]


def send(app, method: str, path: str, key: str, content_type: bytes, body: bytes):
    """`(status, reads)`: the answer, and how often the body was asked for."""
    reads, status = [], []

    async def receive():
        reads.append(1)
        return {"type": "http.request", "body": body, "more_body": False}

    async def reply(message):
        if message["type"] == "http.response.start":
            status.append(message["status"])

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
             "method": method, "scheme": "http", "path": path,
             "raw_path": path.encode(), "query_string": b"", "root_path": "",
             "client": ("127.0.0.1", 1), "server": ("testserver", 80),
             "headers": [(b"host", b"testserver"), (b"x-api-key", key.encode()),
                         (b"content-type", content_type),
                         (b"content-length", str(len(body)).encode())]}
    asyncio.run(app(scope, receive, reply))
    return status[0], len(reads)


def _path(row) -> str:
    return inventory_app._PLACEHOLDER.sub(inventory_app.VALID_ID, row.path)


@pytest.fixture(scope="module")
def app():
    return inventory_app.full_app(rate_limiters={})


@pytest.mark.parametrize("body", BODIES)
@pytest.mark.parametrize("row", WRITES, ids=lambda r: f"{r.method} {r.path}")
def test_a_refused_write_never_reads_the_body(app, row, body):
    assert send(app, row.method, _path(row), "kderde", *BODIES[body]) == (403, 0)


def test_a_reader_who_is_no_issuer_has_his_dataset_refused_unread(app):
    """The case of #529 as filed: a corpus reader may not run a dataset."""
    assert send(app, "POST", "/datasets/pseudonymize", "klezer",
                *BODIES["multipart"]) == (403, 0)


def test_the_instrument_sees_an_issuers_upload_being_read(app):
    status, reads = send(app, "POST", "/datasets/pseudonymize", "kuitgever",
                         *BODIES["multipart"])
    assert status == 400 and reads > 0       # read, then: no profile given


def test_without_gate_first_the_dataset_upload_is_read_before_the_403():
    """#529 as filed: the gate declared, the body read anyway."""
    app = inventory_app.full_app(rate_limiters={})
    i, old = next((i, r) for i, r in enumerate(app.router.routes)
                  if isinstance(r, APIRoute) and r.path == "/datasets/pseudonymize")
    app.router.routes[i] = APIRoute(
        old.path, old.endpoint, methods=old.methods,
        dependencies=[Depends(d.dependency) for d in old.dependencies])
    status, reads = send(app, "POST", old.path, "kderde", *BODIES["multipart"])
    assert status == 403 and reads > 0


def test_the_login_form_is_the_only_open_write():
    """What this suite does not cover: the login form, and the two reveal
    routes, whose body IS the grant that decides."""
    covered = {(r.method, r.path) for r in WRITES}
    left = {(r.method, r.path) for r in ROWS
            if r.method not in ("GET", "HEAD")} - covered
    assert left == set(OPEN_WRITES) | {
        ("POST", "/documents/{document_id}/reveal"),
        ("POST", "/documents/{document_id}/reveal.pdf")}
