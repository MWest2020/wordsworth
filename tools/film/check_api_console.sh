#!/usr/bin/env bash
# Film claims `api-live` (arg `api`) and `console-live` (arg `console`): the API and
# the console work on the real installation today. Two sides, both must hold:
#   - outside, as a newcomer without a key: https://wordsworth.westerweel.work
#     answers /health, refuses the API without a key, and sends a browser to the
#     sign-in page;
#   - inside the api pod, as a configured caller: a search over the pilot dossier
#     returns hits over HTTP (words and meaning), and the console's login form,
#     document list and search page answer.
# Read-only (search and pages write nothing). Prints status codes and counts only:
# never a key, a document id, a name or text. Any error fails closed.
set -euo pipefail
what=${1:?usage: check_api_console.sh api|console}
pub=https://wordsworth.westerweel.work
code() { curl -s -o /dev/null -w '%{http_code}' --max-time 30 "$@"; }
p_health=$(code "$pub/health")
p_locked=$(code -H 'accept: application/json' "$pub/search?q=besluit&dossier=alle")
p_login=$(curl -s -o /dev/null -w '%{redirect_url}' --max-time 30 -H 'accept: text/html' "$pub/")
case "$p_login" in https://iam.westerweel.work/*) p_signin=yes ;; *) p_signin=no ;; esac
inside=$(ssh -o BatchMode=yes jumpy "kubectl -n wordsworth exec -i deploy/wordsworth-api -- /app/.venv/bin/python - $what" <<'PY'
import json, sys, urllib.error, urllib.parse, urllib.request
from wordsworth.config import settings
B, DOSSIER = "http://127.0.0.1:8000", "Gooise Meren Woo-publicatie 2022"
by_key = settings.api_keys  # key -> label; neither is ever printed
readers = settings.corpus_read_labels
key = next(k for pref in ["cli", "console", *readers] for k, l in by_key.items()
           if l == pref and (not readers or l in readers))
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
def get(path, **headers):
    req = urllib.request.Request(B + path, headers=headers)
    try:
        r = urllib.request.build_opener(NoRedirect).open(req, timeout=120)
        return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""
q = urllib.parse.urlencode({"q": "besluit", "dossier": DOSSIER, "size": 10})
if sys.argv[1] == "api":
    s_unauth, _ = get(f"/search?{q}", accept="application/json")
    s, body = get(f"/search?{q}", **{"X-API-Key": key})
    h, hbody = get(f"/hybrid?{q}", **{"X-API-Key": key})
    hits = len(json.loads(body)["hits"]) if s == 200 else 0
    hhits = len(json.loads(hbody)["hits"]) if h == 200 else 0
    no_vec = int(h == 200 and all("vector" not in x for x in json.loads(hbody)["hits"]))
    print(f"api_unauth={s_unauth} api_search={s} api_search_hits={hits} "
          f"api_hybrid={h} api_hybrid_hits={hhits} api_no_vectors={no_vec}")
    ok = s_unauth == 401 and s == h == 200 and hits > 0 and hhits > 0 and no_vec
else:
    data = urllib.parse.urlencode({"key": key}).encode()
    try:
        r = urllib.request.build_opener(NoRedirect).open(
            urllib.request.Request(B + "/console/login", data=data), timeout=60)
        login = r.status
    except urllib.error.HTTPError as e:
        login = e.code
    cookie = {"Cookie": f"ww_console={key}", "accept": "text/html"}
    d, dbody = get("/console/documents", **cookie)
    s, sbody = get(f"/console/search?{q}", **cookie)
    docs, found = dbody.count('href="/console/documents/'), sbody.count('href="/console/documents/')
    print(f"console_login={login} console_documents={d} console_doc_links={docs} "
          f"console_search={s} console_search_links={found}")
    ok = login == 303 and d == s == 200 and docs > 0 and found > 0
sys.exit(0 if ok else 1)
PY
)
echo "public_health=$p_health public_api_locked=$p_locked public_signin=$p_signin $inside"
[ "$p_health" = 200 ] && [ "$p_locked" = 401 ] && [ "$p_signin" = yes ]
