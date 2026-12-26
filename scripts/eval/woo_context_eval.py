# SPDX-License-Identifier: MIT
"""Contextual passages and rerank, measured offline on the Woo documents.

Change contextual-passages-and-rerank. Everything runs on one host, read-only,
against text files -- never against the production database or index:

    # 1. the model work, cached in CACHE and resumable (hours on CPU)
    python scripts/eval/woo_context_eval.py prepare herkomst.jsonl TEXTS CACHE
    # 2. the scores, from the cache (plus the reranker, if --rerank-url)
    python scripts/eval/woo_context_eval.py score herkomst.jsonl TEXTS CACHE \
        [--rerank-url http://127.0.0.1:18091 --rerank-candidates 20]

TEXTS holds one ``<file name>.txt`` per document of ``herkomst.jsonl``: the
published PDF's text as the production extractor gives it
(`pdf_text.positioned_text`). The production index holds the *de-identified*
text instead; these documents are published and already redacted by their
publisher, so the difference is the pseudonym tokens. The numbers are
comparable between configurations measured here, not with the production
index's -- which is why BM25 alone is measured here too.

Models are local: Ollama (``--ollama-url``) for bge-m3 and the context model,
llama.cpp's ``llama-server --reranking`` for the cross-encoder.
"""
import argparse
import json
from pathlib import Path

from wordsworth.eval.context_cache import STEPS, Cache, prepare
from wordsworth.eval.woo_collection import build_from
from wordsworth.passage_context import OllamaContextWriter


def texts_of(herkomst: Path, root: Path) -> dict[str, str]:
    """File name -> text, for the documents that have any (a scan has none)."""
    out = {}
    for line in herkomst.read_text().splitlines():
        if line.strip():
            name = json.loads(line)["bestand"]
            p = root / f"{name}.txt"
            if p.exists() and p.read_text().strip():
                out[name] = p.read_text()
    return out


def collection(herkomst: Path, texts: dict[str, str]):
    return build_from(herkomst, {k: (k, len(v)) for k, v in texts.items()})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("prepare", "score"))
    ap.add_argument("herkomst", type=Path)
    ap.add_argument("texts", type=Path)
    ap.add_argument("cache", type=Path)
    ap.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    ap.add_argument("--context-model", default="llama3.2:3b")
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--steps", default=",".join(STEPS),
                    help="prepare only these steps (comma-separated); runs sharing "
                         "a cache must not share a step")
    ap.add_argument("--rerank-url")
    ap.add_argument("--rerank-candidates", type=int, default=20)
    ap.add_argument("--rerank-words", type=int, default=0,
                    help="cut each candidate to this many words (0: whole passage)")
    ap.add_argument("--rerank-context", action="store_true",
                    help="rerank the LLM-context passages instead of the bare ones")
    ap.add_argument("--only-rerank", action="store_true",
                    help="score only the rerank configuration (it is the slow one)")
    ap.add_argument("--k", type=int, default=8,
                    help="sources handed to the model (8: the collection's k; 5: /ask's default)")
    ap.add_argument("--third", choices=("short", "middle", "long"),
                    help="only the single-document known items of this length third")
    args = ap.parse_args()
    texts = texts_of(args.herkomst, args.texts)
    queries, lengths, info = collection(args.herkomst, texts)
    if args.third:
        from wordsworth.eval.woo_collection import thirds
        third = thirds(lengths)
        queries = {q: v for q, v in queries.items() if q.startswith("K") and len(v[1]) == 1
                   and third[next(iter(v[1]))] == args.third}
    cache = Cache(args.cache)
    if args.command == "prepare":
        writer = OllamaContextWriter(args.ollama_url, args.context_model,
                                     num_thread=args.threads)
        prepare(texts, sorted({q for q, _ in queries.values()}), cache, writer,
                args.ollama_url, num_thread=args.threads,
                steps=set(args.steps.split(",")))
        return
    from wordsworth.eval.context_score import report
    print(json.dumps(report(texts, queries, lengths, info, cache, args),
                     indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
