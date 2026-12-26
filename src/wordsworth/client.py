#!/usr/bin/env python3
"""``wordsworth`` / ``wordsworthctl`` — a tiny client for the Wordsworth HTTP API.

Stdlib only (no dependencies), so it runs anywhere with Python 3.12 — copy this
one file to a machine on the tailnet and run it, or use the installed
``wordsworthctl`` entrypoint.

    wordsworthctl --url https://wordsworth-api.tail8f7877.ts.net health
    wordsworthctl --url https://wordsworth-api.tail8f7877.ts.net ingest /path/to/corpus
    wordsworthctl --url https://wordsworth-api.tail8f7877.ts.net search "vergunning" --dossier alle
    wordsworthctl --url https://wordsworth-api.tail8f7877.ts.net state <document-id>

``ingest`` takes a file or a directory (walked recursively; ``*.pdf`` by default,
``--all`` for every file) and uploads to ``POST /ingest`` in batches, printing a
per-file result and a final summary. The base URL defaults to
``$WORDSWORTH_API_URL`` or ``http://localhost:8000``.

An installation with caller authentication on wants an API key: set
``$WORDSWORTH_API_KEY`` (or ``api_key`` in the config file) and it is sent as
``X-API-Key`` on every request. There is deliberately no flag for it — a key on
the command line lands in shell history and in the process list.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

DEFAULT_URL = "http://localhost:8000"
CONFIG_PATH = Path(os.environ.get(
    "WORDSWORTH_CONFIG",
    str(Path.home() / ".config" / "wordsworth" / "config.yaml")))


def _load_config() -> dict[str, str]:
    """Read a flat ``key: value`` config (a small YAML subset: url, batch,
    timeout, api_key). Missing/unreadable file → empty. Stdlib only (no YAML dep)."""
    cfg: dict[str, str] = {}
    try:
        text = CONFIG_PATH.read_text()
    except OSError:
        return cfg
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        cfg[key.strip()] = val.strip().strip('"').strip("'")
    return cfg


def _resolve_url(flag: str | None, cfg: dict[str, str]) -> str:
    # --url flag > $WORDSWORTH_API_URL > config file > built-in default.
    return (flag or os.environ.get("WORDSWORTH_API_URL")
            or cfg.get("url") or DEFAULT_URL)


# Set by main() from $WORDSWORTH_API_KEY or the config file; None = send none.
# Never printed or logged: every error path below names the URL, not headers.
_API_KEY: str | None = None


class BadApiKey(ValueError):
    """The configured key cannot go into a header. Names where it came from,
    never the key: http.client's own error would echo it in a traceback."""


def _usable_key_char(c: str) -> bool:
    # Printable latin-1 without whitespace: what a header value can carry.
    return "!" <= c <= "~" or "\xa1" <= c <= "\xff"


def _resolve_api_key(cfg: dict[str, str]) -> str | None:
    # $WORDSWORTH_API_KEY > config file. No flag: shell history, process list.
    for source, raw in (("$WORDSWORTH_API_KEY", os.environ.get("WORDSWORTH_API_KEY")),
                        ("api_key in the config file", cfg.get("api_key"))):
        key = (raw or "").strip()
        if not key:
            continue
        if not all(_usable_key_char(c) for c in key):
            raise BadApiKey(
                f"{source} is not a usable API key: it contains whitespace, a "
                "control character or a character outside latin-1 (a second "
                "line from a key file, for instance). The key is not shown.")
        return key
    return None


def _is_local(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname or ""
    return host in ("localhost", "127.0.0.1", "::1") or host.endswith(".localhost")


def _request(url: str, data: bytes | None = None, headers: dict | None = None,
             method: str | None = None) -> urllib.request.Request:
    """A request carrying ``X-API-Key`` when a key is set. Unredirected: urllib
    copies ordinary headers onto a redirect, to whatever host it points at."""
    req = urllib.request.Request(url, data=data, headers=headers or {},
                                 method=method)
    if _API_KEY:
        req.add_unredirected_header("X-API-Key", _API_KEY)
    return req


def _get(base: str, path: str, params: dict | None = None, timeout: float = 30):
    url = base.rstrip("/") + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(_request(url), timeout=timeout) as resp:  # noqa: S310
        return json.loads(resp.read())


def _post_json(base: str, path: str, payload: dict, timeout: float = 3600):
    """POST a JSON body and return the parsed response."""
    req = _request(
        base.rstrip("/") + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return json.loads(resp.read())


def _download(base: str, path: str, dest: str, params: dict | None = None,
              timeout: float = 120) -> int:
    """GET a binary payload (zip/csv) and write it to ``dest``; return byte count."""
    url = base.rstrip("/") + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(_request(url), timeout=timeout) as resp:  # noqa: S310
        data = resp.read()
    Path(dest).write_bytes(data)
    return len(data)


def _post_files(base: str, paths: list[Path], timeout: float = 600,
                domain: str | None = None, dossier: str | None = None):
    """Upload files to POST /ingest as multipart/form-data (field name ``files``)."""
    boundary = uuid.uuid4().hex
    body = bytearray()
    for p in paths:
        body += f'--{boundary}\r\n'.encode()
        body += (
            f'Content-Disposition: form-data; name="files"; '
            f'filename="{p.name}"\r\n'
        ).encode()
        body += b"Content-Type: application/pdf\r\n\r\n"
        body += p.read_bytes()
        body += b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    params = {k: v for k, v in (("domain", domain), ("dossier", dossier)) if v}
    req = _request(
        base.rstrip("/") + "/ingest"
        + ("?" + urllib.parse.urlencode(params) if params else ""),
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return json.loads(resp.read())


def _iter_files(root: Path, include_all: bool) -> list[Path]:
    if root.is_file():
        return [root]
    pattern = "*" if include_all else "*.pdf"
    return sorted(p for p in root.rglob(pattern) if p.is_file())


class _ServerBusy(Exception):
    """The API still answered 503 after every attempt: it is busy or a service
    it needs is away, which says nothing about the files. ``results`` holds the
    per-file results the last 503 carried (files finished before it stopped)."""

    def __init__(self, detail: str, results: list[dict]):
        super().__init__(detail)
        self.detail, self.results = detail, results


#: A 503 can come from anything on the path, so its body is read up to this many
#: bytes and no further. A longer one does not parse and counts as no body.
_BUSY_BODY_MAX = 64 * 1024
# What a terminal would act on rather than show, whole sequences first so their
# parameters go with them: OSC (ESC ] or C1 0x9d, up to BEL, ST or the end), CSI
# (ESC [ or C1 0x9b), charset designators (ESC ( B), any other two-byte escape.
_ANSI = re.compile(
    r"(?:\x1b\]|\x9d).*?(?:\x07|\x1b\\|\x9c|$)"
    r"|(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]?"
    r"|\x1b[()*+\-./][ -~]?"
    r"|\x1b[ -~]?", re.DOTALL)
_NAME_MAX = 255      # a file name is at most 255 bytes on the systems we walk


def _printable(text: str, limit: int = 200) -> str:
    """``text`` without escape sequences, control characters or format
    characters (bidi overrides among them), cut to ``limit``: a server's words
    go to the terminal, and may not move the cursor or reorder the line there."""
    text = _ANSI.sub("", text)
    return "".join(c for c in text if c.isprintable())[:limit]


def _clean_result(r: dict) -> dict:
    """One per-file result from a 503 body, rebuilt from the fields this client
    prints and nothing else: strings through ``_printable``, ``duration_ms``
    only when it is a number, ``counts`` only as name -> whole number."""
    def number(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    out: dict = {}
    for field, limit in (("filename", _NAME_MAX), ("state", 40), ("error", 200),
                         ("document_id", 64)):
        if r.get(field) is not None:
            out[field] = _printable(str(r[field]), limit)
    if number(r.get("duration_ms")):
        out["duration_ms"] = r["duration_ms"]
    counts = r.get("counts")
    if isinstance(counts, dict):
        out["counts"] = {_printable(str(k), 40): v for k, v in counts.items()
                         if isinstance(v, int) and not isinstance(v, bool)}
    return out


def _busy_body(e: urllib.error.HTTPError) -> tuple[str, list[dict]]:
    """``detail`` and ``results`` of a 503 body, or empty ones when it is not
    the API's JSON (a proxy's error page). Everything in it is untrusted: a 503
    can come from anything on the path, so no string leaves here uncleaned."""
    try:
        body = json.loads(e.read(_BUSY_BODY_MAX))
        results = [_clean_result(r) for r in body.get("results") or []
                   if isinstance(r, dict)]
        return _printable(str(body.get("detail") or "")), results
    except (ValueError, AttributeError, TypeError, OSError):
        return "", []


def _retry_after(e: urllib.error.HTTPError, delay: int) -> int:
    """The server's Retry-After in whole seconds when it sends one (at most 60),
    else our own backoff."""
    try:
        return max(1, min(int(e.headers.get("Retry-After")), 60))
    except (TypeError, ValueError, AttributeError):
        return delay


def _post_batch_with_retry(url, chunk, timeout, retries, index,
                           domain: str | None = None, dossier: str | None = None):
    """POST one batch, retrying on transport errors / 5xx (transient: a server
    worker recycle drops the in-flight connection). Returns the parsed response,
    or None if every attempt failed. Prints each attempt's failure visibly.
    A 503 that outlasts every attempt raises ``_ServerBusy`` instead (#403)."""
    delay = 3
    for attempt in range(1, retries + 1):
        busy = None
        pause = delay
        try:
            # keyword only when set, so a domain-unaware seam/test double still fits
            extra = {k: v for k, v in (("domain", domain), ("dossier", dossier))
                     if v}
            return _post_files(url, chunk, timeout=timeout, **extra)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise  # no key / wrong key: every batch would fail the same way
            transient = e.code >= 500
            reason = f"HTTP {e.code} {e.reason}"
            if e.code == 503:
                busy = _ServerBusy(*_busy_body(e))
                pause = _retry_after(e, delay)
                reason += f" ({busy.detail})" if busy.detail else ""
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
            transient = True
            reason = str(getattr(e, "reason", e))
        except ValueError as e:
            # Non-JSON / truncated response body (e.g. a proxy error page on a
            # hiccup). Treat as transient — must NOT crash the whole run.
            transient = True
            reason = f"invalid response ({e})"
        tag = f"batch @{index} (attempt {attempt}/{retries})"
        if transient and attempt < retries:
            print(f"  ! {tag}: {reason} — retrying in {pause}s", flush=True)
            time.sleep(pause)
            delay = min(delay * 2, 30)
        elif busy is not None:
            print(f"  ! {tag}: {reason} — server busy, stopping the run", flush=True)
            raise busy
        else:
            print(f"  ! {tag}: {reason} — giving up on this batch", flush=True)
            return None
    return None


def _cmd_ingest(args) -> int:
    root = Path(args.path)
    if not root.exists():
        print(f"path not found: {root}", file=sys.stderr)
        return 2
    files = _iter_files(root, args.all)
    if not files:
        print(f"no files to ingest under {root}", file=sys.stderr)
        return 2
    total = len(files)
    indexed = skipped = 0
    failures: list[tuple[str, str]] = []  # (filename, reason)
    not_ingested: list[str] = []          # server busy: says nothing about the file
    server_busy = False
    print(f"ingesting {total} file(s) in batches of {args.batch}...", flush=True)
    for i in range(0, total, args.batch):
        chunk = files[i:i + args.batch]
        try:
            resp = _post_batch_with_retry(args.url, chunk, args.timeout,
                                          args.retries, i, domain=args.domain,
                                          dossier=args.dossier)
        except _ServerBusy as busy:
            # Later batches would meet the same server: stop here. What the
            # last 503 reported as finished is counted below as usual; the rest
            # of this batch and every later file was not ingested.
            server_busy = True
            resp = {"results": busy.results}
            done = [r.get("filename") for r in busy.results]
            for p in files[i:]:
                name = _printable(p.name, _NAME_MAX)   # as _busy_body cleaned it
                if name in done:
                    done.remove(name)     # one result accounts for one file
                else:
                    not_ingested.append(p.name)
                    print(f"{p.name}: NOT INGESTED (server busy)", flush=True)
        if resp is None:
            # Whole batch failed after retries — the server may or may not have
            # processed some; report each file so nothing fails silently.
            for p in chunk:
                failures.append((p.name, "batch failed (see above)"))
                print(f"{p.name}: FAILED (batch @{i})", flush=True)
            continue
        for r in resp.get("results", []):
            state = r.get("state")
            if state == "indexed":
                indexed += 1
            elif state == "skipped":       # already indexed (idempotent resume)
                skipped += 1
            else:
                failures.append((r.get("filename"), r.get("error") or state))
            print(f"{r.get('filename')}: {state}{_result_extra(r)}", flush=True)
        if server_busy:
            break      # on the 503 itself, also when it left no file unfinished
    tail = f", {skipped} skipped" if skipped else ""
    busy_tail = (f", {len(not_ingested)} not ingested (server busy)"
                 if not_ingested else "")
    print(f"\n{indexed}/{total} indexed{tail}, {len(failures)} failed{busy_tail}")
    if failures:
        print("failed files:")
        for name, reason in failures:
            print(f"  - {name}: {reason}")
    if server_busy:
        print("the server was busy (HTTP 503) after every attempt; nothing is "
              "wrong with these files.\nRun the same command again later: files "
              "already indexed are skipped.")
    return 0 if not (failures or server_busy) else 1


def _result_extra(r: dict) -> str:
    """Compact per-file suffix: duration + non-zero PII counts, or the error."""
    if r.get("duration_ms") is not None:
        parts = [f"{r['duration_ms'] / 1000:.1f}s"]
        nz = {k: v for k, v in (r.get("counts") or {}).items() if v}
        if nz:
            parts.append(" ".join(f"{k}={v}" for k, v in sorted(nz.items())))
        return f" ({', '.join(parts)})"
    if r.get("error"):
        return f" ({r['error']})"
    return ""


def _cmd_health(args) -> int:
    print(json.dumps(_get(args.url, "/health")))
    return 0


def _cmd_search(args) -> int:
    print(json.dumps(_get(args.url, "/search",
                          {"q": args.query, "size": args.size,
                           "dossier": args.dossier}), indent=2))
    return 0


def _cmd_hybrid(args) -> int:
    print(json.dumps(_get(args.url, "/hybrid",
                          {"q": args.query, "size": args.size,
                           "dossier": args.dossier}), indent=2))
    return 0


def _cmd_ask(args) -> int:
    # RAG answer: local LLM over CPU can be slow → generous timeout.
    print(json.dumps(_get(args.url, "/ask", {"q": args.query, "k": args.k,
                                             "dossier": args.dossier},
                          timeout=610), indent=2))
    return 0


def _cmd_state(args) -> int:
    print(json.dumps(_get(args.url, f"/documents/{args.document_id}/state")))
    return 0


def _cmd_meta(args) -> int:
    print(json.dumps(_get(args.url, f"/documents/{args.document_id}"), indent=2))
    return 0


def _cmd_export(args) -> int:
    """Download a corpus export (de-identified ZIP) or a ranking (CSV)."""
    if args.kind == "docs":
        n = _download(args.url, "/export/anonymized.zip", args.out)
    else:  # ranking
        n = _download(args.url, "/export/ranking.csv", args.out,
                      {"query": args.query, "k": args.k})
    print(f"wrote {args.out} ({n} bytes)")
    return 0


def _cmd_reprocess(args) -> int:
    """Backfill: POST /reprocess to re-de-identify documents reversibly."""
    payload: dict = {}
    if args.ids:
        payload["document_ids"] = [x.strip() for x in args.ids.split(",") if x.strip()]
    res = _post_json(args.url, "/reprocess", payload, timeout=args.timeout or 3600)
    print(json.dumps(res, indent=2))
    return 0


def _post_dataset(base: str, path: Path, profile: str | None, profile_name: str | None,
                  timeout: float = 600) -> dict:
    """Upload a CSV + profile to POST /datasets/pseudonymize (multipart)."""
    boundary = uuid.uuid4().hex
    body = bytearray()

    def part(name: str, value: bytes, filename: str | None = None,
             ctype: str = "text/plain") -> None:
        body.extend(f"--{boundary}\r\n".encode())
        disp = f'Content-Disposition: form-data; name="{name}"'
        if filename:
            disp += f'; filename="{filename}"'
        body.extend((disp + "\r\n").encode())
        body.extend(f"Content-Type: {ctype}\r\n\r\n".encode())
        body.extend(value)
        body.extend(b"\r\n")

    part("file", path.read_bytes(), path.name, "text/csv")
    if profile is not None:
        part("profile", profile.encode())
    if profile_name is not None:
        part("profile_name", profile_name.encode())
    body.extend(f"--{boundary}--\r\n".encode())
    req = _request(
        base.rstrip("/") + "/datasets/pseudonymize", data=bytes(body), method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _cmd_dataset(args) -> int:
    """Pseudonymise selected CSV columns; CSV to stdout, stats to stderr."""
    path = Path(args.csv)
    if not path.exists():
        print(f"file not found: {path}", file=sys.stderr)
        return 2
    profile = Path(args.profile).read_text() if args.profile else None
    res = _post_dataset(args.url, path, profile, args.profile_name, args.timeout)
    sys.stdout.write(res["csv"])
    stats = {k: v for k, v in res.items() if k != "csv"}
    print(json.dumps(stats, indent=2), file=sys.stderr)
    return 0


def _cmd_grant(args) -> int:
    """Issue, inspect, or revoke a reveal grant (operator/admin surface)."""
    if args.grant_cmd == "issue":
        payload: dict = {"recipient": args.recipient}
        if args.ppl is not None:  # PPL shorthand; the server expands it
            payload["ppl"] = args.ppl
        else:
            payload["allowed_types"] = [
                t.strip() for t in (args.types or "").split(",") if t.strip()]
        if args.document:
            payload["document_id"] = args.document
        if args.domain:
            payload["domain"] = args.domain
        if args.expires:
            payload["expires_at"] = args.expires
        res = _post_json(args.url, "/grants", payload, timeout=30)
    elif args.grant_cmd == "show":
        res = _get(args.url, f"/grants/{args.grant_id}")
    else:  # revoke
        res = _post_json(args.url, f"/grants/{args.grant_id}/revoke", {}, timeout=30)
    print(json.dumps(res, indent=2))
    return 0


def _cmd_config(args) -> int:
    """Show or set persistent CLI defaults in the config file."""
    cfg = _load_config()
    updates = {k: getattr(args, k) for k in ("url", "batch", "timeout")
               if getattr(args, k) is not None}
    if not updates or args.show:
        print(f"config: {CONFIG_PATH}")
        for k in ("url", "batch", "timeout"):
            if k in cfg:
                print(f"{k}: {cfg[k]}")
        if cfg.get("api_key"):
            print("api_key: (set, not shown)")
        return 0
    cfg.update({k: str(v) for k, v in updates.items()})
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text("".join(f"{k}: {v}\n" for k, v in cfg.items()))
    print(f"wrote {CONFIG_PATH}")
    return 0


def _auth_hint(code: int, key_sent: bool, base: str, final_url: str) -> str:
    """One line on why a 401/403 happened, depending on whether a key went out.
    The key itself is never part of it."""
    if code == 403:
        return ("       the key was accepted, but its caller may not do this"
                if key_sent else
                "       refused, and no key was sent: this may need an API key "
                "whose caller is allowed to do it ($WORDSWORTH_API_KEY)")
    redirected = (final_url and urllib.parse.urlsplit(final_url)[:2]
                  != urllib.parse.urlsplit(base)[:2])
    if redirected:
        # The key is deliberately not re-sent on a redirect, to any host.
        target = "{0}://{1}".format(*urllib.parse.urlsplit(final_url)[:2])
        return (f"       the API redirected to {target}, and the key is never "
                "sent along on a redirect: use that (https) URL directly")
    if key_sent:
        return ("       the key was not accepted by this API: check it is a "
                "current key for this installation")
    return ("       the API wants a key and none was sent: set "
            "$WORDSWORTH_API_KEY (or api_key in the config file)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Client for the Wordsworth HTTP API.")
    parser.add_argument("--url", default=None,
                        help="API base URL "
                             "(--url > $WORDSWORTH_API_URL > config file > "
                             f"{DEFAULT_URL})")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("health", help="check the API is up").set_defaults(
        func=_cmd_health)

    pi = sub.add_parser("ingest", help="upload a file or directory to /ingest")
    pi.add_argument("path", help="a PDF file or a directory of PDFs")
    # Required: a document in no dossier is invisible to every scoped search.
    pi.add_argument("--dossier", required=True,
                    help="the dossier these documents belong to")
    pi.add_argument("--all", action="store_true",
                    help="upload every file, not just *.pdf")
    pi.add_argument("--batch", type=int, default=None,
                    help="files per request (config 'batch', else 25)")
    pi.add_argument("--timeout", type=float, default=None,
                    help="per-batch timeout in seconds (config 'timeout', else 600)")
    pi.add_argument("--retries", type=int, default=3,
                    help="attempts per batch on a transient error (default 3)")
    pi.add_argument("--domain", default=None,
                    help="pseudonymisation domain for this batch (default: server default)")
    pi.set_defaults(func=_cmd_ingest)

    ps = sub.add_parser("search", help="lexical (BM25) search")
    ps.add_argument("query")
    ps.add_argument("--size", type=int, default=10)
    # Required, and no default: leaving the scope out must never be the same as
    # asking for everything. Pass "alle" to mean every dossier.
    ps.add_argument("--dossier", required=True,
                    help="dossier to search, or 'alle' for every dossier")
    ps.set_defaults(func=_cmd_search)

    ph = sub.add_parser("hybrid", help="hybrid (BM25 + vector) relevance search")
    ph.add_argument("query")
    ph.add_argument("--size", type=int, default=10)
    ph.add_argument("--dossier", required=True,
                    help="dossier to search, or 'alle' for every dossier")
    ph.set_defaults(func=_cmd_hybrid)

    pa = sub.add_parser("ask", help="RAG question answering (local LLM)")
    pa.add_argument("query")
    pa.add_argument("--k", type=int, default=5, help="passages to retrieve")
    pa.add_argument("--dossier", required=True,
                    help="dossier to ask over, or 'alle' for every dossier")
    pa.set_defaults(func=_cmd_ask)

    pst = sub.add_parser("state", help="pipeline state of a document")
    pst.add_argument("document_id")
    pst.set_defaults(func=_cmd_state)

    pm = sub.add_parser("meta", help="document metadata (timing, PII counts, trail)")
    pm.add_argument("document_id")
    pm.set_defaults(func=_cmd_meta)

    pe = sub.add_parser("export", help="export the corpus (zip) or a ranking (csv)")
    esub = pe.add_subparsers(dest="kind", required=True)
    ed = esub.add_parser("docs", help="ZIP of de-identified document texts")
    ed.add_argument("out", help="output .zip path")
    ed.set_defaults(func=_cmd_export)
    er = esub.add_parser("ranking", help="CSV ranking for a query")
    er.add_argument("query")
    er.add_argument("out", help="output .csv path")
    er.add_argument("--k", type=int, default=50, help="hits to include (default 50)")
    er.set_defaults(func=_cmd_export)

    pr = sub.add_parser("reprocess",
                        help="backfill: re-de-identify documents reversibly")
    grp = pr.add_mutually_exclusive_group()
    grp.add_argument("--all", action="store_true",
                     help="reprocess all INDEXED documents (default)")
    grp.add_argument("--ids", help="comma-separated document ids to reprocess")
    pr.add_argument("--timeout", type=float, default=None,
                    help="request timeout in seconds (default 3600; long-running)")
    pr.set_defaults(func=_cmd_reprocess)

    pd = sub.add_parser("pseudonymize-dataset",
                        help="pseudonymise selected CSV columns by profile")
    pd.add_argument("csv", help="input CSV (header row required)")
    pd.add_argument("--profile", default=None, help="path to an inline profile JSON")
    pd.add_argument("--profile-name", default=None, help="server-side profiles/<name>.json")
    pd.add_argument("--timeout", type=float, default=600)
    pd.set_defaults(func=_cmd_dataset)

    pg = sub.add_parser("grant", help="issue / inspect / revoke reveal grants")
    gsub = pg.add_subparsers(dest="grant_cmd", required=True)
    gi = gsub.add_parser("issue", help="issue a reveal grant")
    gi.add_argument("--recipient", required=True)
    gi.add_argument("--types", default=None,
                    help="comma-separated PII types, e.g. PERSON,LOCATION")
    gi.add_argument("--ppl", type=int, default=None, choices=range(0, 4),
                    help="Privacy Protection Level 0-3 instead of --types "
                         "(0 none, 1 Art. 6, 2 Art. 6+9, 3 everything)")
    gi.add_argument("--document", default=None,
                    help="scope to one document id (required unless the "
                         "deployment sets WORDSWORTH_ALLOW_GLOBAL_GRANTS=true)")
    gi.add_argument("--domain", default=None,
                    help="bind to a pseudonymisation domain (default: the default domain)")
    gi.add_argument("--expires", default=None,
                    help="ISO-8601 timezone-aware expiry (e.g. 2026-12-31T00:00:00+00:00)")
    gi.set_defaults(func=_cmd_grant)
    gsh = gsub.add_parser("show", help="inspect a grant")
    gsh.add_argument("grant_id")
    gsh.set_defaults(func=_cmd_grant)
    grv = gsub.add_parser("revoke", help="revoke a grant")
    grv.add_argument("grant_id")
    grv.set_defaults(func=_cmd_grant)

    pc = sub.add_parser("config", help="show or set CLI defaults (url/batch/timeout)")
    pc.add_argument("--url")
    pc.add_argument("--batch", type=int)
    pc.add_argument("--timeout", type=float)
    pc.add_argument("--show", action="store_true", help="print config and exit")
    pc.set_defaults(func=_cmd_config)

    args = parser.parse_args(argv)

    # Resolve defaults from the config file (flag > env > config > built-in).
    cfg = _load_config()
    if args.cmd == "config":
        return args.func(args)  # local file op; skip network error handling

    args.url = _resolve_url(args.url, cfg)
    global _API_KEY
    try:
        _API_KEY = _resolve_api_key(cfg)
    except BadApiKey as e:
        _API_KEY = None
        print(f"error: {e}", file=sys.stderr)
        return 2
    if _API_KEY and args.url.lower().startswith("http://") and not _is_local(args.url):
        print(f"warning: {args.url} is plain http: the API key goes out in clear. "
              "Use the https URL.", file=sys.stderr)
    if args.cmd == "ingest":
        if args.batch is None:
            args.batch = int(cfg.get("batch", 25))
        if args.timeout is None:
            args.timeout = float(cfg.get("timeout", 600))

    try:
        return args.func(args)
    except urllib.error.HTTPError as e:
        # Show the API's own ``detail`` when it sends one — a 400 like "document_id
        # required (global grants are not allowed)" is only actionable with it.
        detail = ""
        try:
            body = json.loads(e.read().decode("utf-8"))
            if isinstance(body, dict) and body.get("detail"):
                detail = f": {body['detail']}"
        except Exception:
            pass
        print(f"error: {args.url} returned HTTP {e.code} {e.reason}{detail}",
              file=sys.stderr)
        if e.code in (401, 403):
            print(_auth_hint(e.code, bool(_API_KEY), args.url, e.filename or ""),
                  file=sys.stderr)
        return 1
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        reason = getattr(e, "reason", e)
        print(f"error: cannot reach Wordsworth API at {args.url}: {reason}\n"
              f"       set --url or $WORDSWORTH_API_URL to the API "
              f"(e.g. https://wordsworth-api.tail8f7877.ts.net)", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
