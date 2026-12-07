#!/usr/bin/env bash
# Film claims `api-live` (arg `api`) and `console-live` (arg `console`): the API and
# the console work on the real installation today. Two sides, both must hold:
#   - outside, as a newcomer without a key: https://wordsworth.westerweel.work
#     answers /health, refuses the API without a key, and sends a browser to the
#     sign-in page, also on a console page;
#   - inside the api pod, as a configured caller: a search over the pilot dossier
#     returns hits over HTTP (words and meaning), or the console's login form sets
#     its cookie and the document list, one document page (with its tokens marked)
#     and the search page answer, while a browser without the cookie is sent to the
#     login form.
# Read-only (search and pages write nothing). Prints status codes and counts only:
# never a key, a cookie, a document id, a name or text. Any error fails closed.
set -euo pipefail
what=${1:-}
case "$what" in api|console) ;; *) echo "usage: $0 api|console" >&2; exit 2 ;; esac
pub=https://wordsworth.westerweel.work
code() { curl -s -o /dev/null -w '%{http_code}' --max-time 30 "$@"; }
to_signin() {
  case "$(curl -s -o /dev/null -w '%{redirect_url}' --max-time 30 -H 'accept: text/html' "$pub$1")" in
    https://iam.westerweel.work/*) echo yes ;; *) echo no ;; esac
}
p_health=$(code "$pub/health")
p_locked=$(code -H 'accept: application/json' "$pub/search?q=besluit&dossier=alle")
p_signin=$(to_signin /)
p_console_signin=$(to_signin /console/documents)
rc=0
inside=$(ssh -o BatchMode=yes jumpy "kubectl -n wordsworth exec -i deploy/wordsworth-api -- /app/.venv/bin/python - $what" <<'PY'
import json, re, sys, urllib.error, urllib.parse, urllib.request
from wordsworth.config import settings
B, DOSSIER = "http://127.0.0.1:8000", "Gooise Meren Woo-publicatie 2022"
by_key = settings.api_keys  # key -> label; neither is ever printed
readers = settings.corpus_read_labels
key = next(k for pref in ["cli", "console", *readers] for k, l in by_key.items()
           if l == pref and (not readers or l in readers))
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
def call(path, data=None, **headers):
    req = urllib.request.Request(B + path, data=data, headers=headers)
    try:
        r = urllib.request.build_opener(NoRedirect).open(req, timeout=120)
        return r.status, r.headers, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, ""
q = urllib.parse.urlencode({"q": "besluit", "dossier": DOSSIER, "size": 10})
if sys.argv[1] == "api":
    s_unauth, _, _ = call(f"/search?{q}", accept="application/json")
    s, _, body = call(f"/search?{q}", **{"X-API-Key": key})
    h, _, hbody = call(f"/hybrid?{q}", **{"X-API-Key": key})
    hits = json.loads(body)["hits"] if s == 200 else []
    hhits = json.loads(hbody)["hits"] if h == 200 else []
    no_vec = int(bool(hhits) and all("vector" not in x for x in hhits))
    print(f"api_unauth={s_unauth} api_search={s} api_search_hits={len(hits)} "
          f"api_hybrid={h} api_hybrid_hits={len(hhits)} api_no_vectors={no_vec}")
    ok = s_unauth == 401 and s == h == 200 and hits and hhits and no_vec
else:
    html = {"accept": "text/html"}
    form, _, _ = call("/console/login", **html)
    anon, anon_h, _ = call("/console/documents", **html)
    login, login_h, _ = call("/console/login", urllib.parse.urlencode({"key": key}).encode())
    set_cookie = login_h.get("set-cookie", "")
    cookie_ok = int(set_cookie.startswith("ww_console=") and "httponly" in set_cookie.lower()
                    and "secure" in set_cookie.lower())
    jar = {**html, "Cookie": set_cookie.split(";", 1)[0]}
    d, _, dbody = call("/console/documents", **jar)
    ids = re.findall(r'href="/console/documents/([0-9a-f-]{36})"', dbody)
    p, toks = 0, 0
    for i in ids[:10]:  # a document without PII has no token; take the first that has
        p, _, pbody = call(f"/console/documents/{i}", **jar)
        toks = pbody.count('<span class="tok"')
        if p != 200 or toks:
            break
    s, _, sbody = call(f"/console/search?{q}", **jar)
    found = sbody.count('href="/console/documents/')
    print(f"console_form={form} console_anon={anon} console_login={login} "
          f"console_cookie={cookie_ok} console_documents={d} console_doc_links={len(ids)} "
          f"console_doc_page={p} console_doc_tokens={toks} console_search={s} "
          f"console_search_links={found}")
    ok = (form == 200 and anon == 303 and anon_h.get("location", "").endswith("/console/login")
          and login == 303 and login_h.get("location") == "/console" and cookie_ok
          and d == p == s == 200 and ids and toks > 0 and found > 0)
sys.exit(0 if ok else 1)
PY
) || rc=$?
echo "public_health=$p_health public_api_locked=$p_locked public_signin=$p_signin" \
     "public_console_signin=$p_console_signin $inside"
[ "$rc" = 0 ] && [ "$p_health" = 200 ] && [ "$p_locked" = 401 ] \
  && [ "$p_signin" = yes ] && [ "$p_console_signin" = yes ]
