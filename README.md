# wordsworth

Wordsworth turns a pile of (mostly Dutch) government documents into a corpus
you can search without exposing the people in it.
It reads each document, finds the personal data (rules plus a local model), and
replaces every value with a code before anything is indexed.
The codes can be irreversible (anonymised) or reversible under keys the
organisation holds (pseudonymised), and a code is only turned back into its
value for someone with a grant for that type. Every step lands in an
append-only, hash-chained audit trail. It runs on your own machines: no cloud
API sits in the path.

**Status: pilot.** It runs on one real, published Woo dossier (Gooise Meren,
415 documents) in the maintainer's own cluster. No organisation uses it yet.
What has been measured, and what has not, is in
[limits and evaluation](docs/explanation/limits-and-evaluation.md).

## What you can do with it

| Task | How | Guide |
|---|---|---|
| **Anonymise** a document: every detected value becomes a code such as `[PERSON:fc796423]`, or `[PERSOON 1]` in the readable view | `POST /ingest`, then `GET /documents/{id}/anonymized` | [anonymise a document](docs/how-to/anonymise-a-document.md) |
| **Get an anonymised PDF**: each page rebuilt from an image, with a labelled box (`[PERSOON 1]`) over every detected value and the rest of the text still searchable | `GET /documents/{id}/redacted.pdf` | [the anonymised PDF](docs/how-to/pdf-redaction.md) |
| **Pseudonymise reversibly**, then **reveal** one type for one person: keys per type, encrypted values, grants with an expiry, every reveal audited | `POST /grants`, `POST /documents/{id}/reveal` | [pseudonymise and reveal](docs/how-to/pseudonymise-and-reveal.md) |
| **Search and rank** by words (BM25) and by meaning (bge-m3 embeddings, fused with RRF), ask a question over a dossier, export a ranking | `GET /search`, `/hybrid`, `/ask`, `/export/ranking.csv` | [search and rank](docs/how-to/search-and-rank.md) |
| **Pseudonymise a CSV** column by column with the same keys as the documents | `POST /datasets/pseudonymize` | [dataset pseudonymisation](docs/how-to/dataset-pseudonymisation.md) |
| **Follow the audit trail**: every state change, detection count, reveal and deletion, with no clear value in it | `GET /documents/{id}` (`steps`) | [how Wordsworth works](docs/explanation/how-wordsworth-works.md#the-audit-chain) |
| **Export keys** | not built yet | [export keys](docs/how-to/export-keys.md) |

Every endpoint, with an example request and response on synthetic data:
[API reference](docs/reference/api.md). How the pieces fit together, with a
diagram: [how Wordsworth works](docs/explanation/how-wordsworth-works.md).

## Quick start: the demo on synthetic data

The local demo runs the real API and console over 30 synthetic letters, with
in-process stand-ins for OpenSearch, Ollama, OpenBao, S3 and OpenAnonymiser.
It shows what the pages and the API do; it does not show detection or ranking
quality (the stand-in detector knows only the values the seed wrote).

You need Python 3.12+, [`uv`](https://docs.astral.sh/uv/) and a local
PostgreSQL with a role `wordsworth` that may create databases.

```sh
git clone https://github.com/MWest2020/wordsworth && cd wordsworth
uv sync
psql postgresql://wordsworth:wordsworth@127.0.0.1/postgres -c 'CREATE DATABASE wordsworth_demo'
uv run python tools/demo/serve_local.py \
    --database-url postgresql+psycopg://wordsworth:wordsworth@127.0.0.1/wordsworth_demo \
    --port 8765 --reset
```

It prints two API keys (new on every start) and a document id. Then:

```sh
export K=<the key printed for mark>
curl -s -H "X-API-Key: $K" "http://127.0.0.1:8765/search?q=parkeervergunning&dossier=alle"
curl -s -H "X-API-Key: $K" "http://127.0.0.1:8765/documents/<document id>/anonymized?view=legible"
```

Or open `http://127.0.0.1:8765/console/login`, paste the key, and use the
console. The interactive API docs are at `/docs`. The demo refuses uploads on
purpose; see [the local demo](docs/how-to/local-demo.md) for what is real and
what is a stand-in.

## Running it for real

A real installation needs PostgreSQL, S3-compatible storage (SeaweedFS or
Ceph RGW), OpenSearch, Ollama with `bge-m3`, an
[OpenAnonymiser](https://github.com/ConductionNL/openanonymiser_light)
service for the model layer, and OpenBao for the keys. The manifests and the
runbook are under [`deploy/`](deploy/README.md). The `wordsworth` command-line
client (Python 3 standard library only) ingests a directory and runs searches:

```sh
scripts/install-cli.sh --url http://<api-host>:8000
export WORDSWORTH_API_KEY=<your key>           # from your secret store
wordsworth ingest ./corpus --dossier "Mijn dossier"
wordsworth hybrid "vergunning" --dossier "Mijn dossier"   # or --dossier alle
```

All commands: [CLI reference](docs/reference/cli.md).

## Principles

- **No clear personal data in the index.** Pseudonymisation happens before
  indexing; the index and the embeddings see codes only.
- **No silent fallbacks.** The model service down, an embedding failing, a
  value that cannot be located on the PDF page: each is a hard error, never a
  document that passes through half done.
- **The audit trail is the state machine.** There is no workflow engine; a
  document's state is derived from its latest audit record.
- **Local inference only**, and every adapter (storage, search, embeddings,
  anonymisation, keys) behind a driver seam.
- **Boring and auditable** over fast or clever.

The contract every contributor and agent works to is [AGENTS.md](AGENTS.md).
Design changes follow OpenSpec under [`openspec/`](openspec/). The plan for an
API backbone, a web UI and more evaluation is in
[roadmap: backbone and UI](docs/explanation/roadmap-backbone-and-ui.md).

## Reused components

- [OpenAnonymiser](https://github.com/ConductionNL/openanonymiser_light)
  (EUPL-1.2): the model layer (spaCy plus GLiNER), reached over HTTP as a
  separate service and never linked in.
- [zeef](https://github.com/MWest2020/zeef) (MIT): ranking and clustering.

## Licence

MIT, see [LICENSE](LICENSE).
