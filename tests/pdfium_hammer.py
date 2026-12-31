"""Every kind of PDF work at once, from threads. Run as its own process by
test_pdfium_lock.py: without the lock it dies in pdfium (SIGSEGV or SIGABRT),
and that must fail one test, not end the test run.

    python tests/pdfium_hammer.py            # exit 0
    python tests/pdfium_hammer.py --no-lock  # shows the crash of #671
"""
from __future__ import annotations

import io
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext

from reportlab.pdfgen import canvas

from wordsworth import pdf_render, pdfium_lock
from wordsworth.pdf_boxes import build_box_map
from wordsworth.pdf_text import positioned_text
from wordsworth.profiling import profile_pdf

NAME = "Jansen"
TOKEN = "[PERSON:aaaaaaaa]"
PAGES = 3


def source_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(300, 300))
    for _ in range(PAGES):
        for y in range(20, 280, 12):
            c.drawString(20, y, f"Aanvrager {NAME} woont in Naarden.")
        c.showPage()
    c.save()
    return buf.getvalue()


def hammer(rounds: int = 25, threads: int = 8) -> None:
    pdf = source_pdf()
    text = positioned_text(pdf).replace(NAME, TOKEN)
    boxes = build_box_map(pdf, text, [(TOKEN, NAME)])
    work = [
        lambda: len(positioned_text(pdf)),
        lambda: profile_pdf(pdf, 1)["chars"],
        lambda: len(build_box_map(pdf, text, [(TOKEN, NAME)])),
        lambda: len(pdf_render.render(pdf, boxes, {TOKEN: "[PERSOON 1]"})) > 0,
    ]
    alone = [w() for w in work]
    with ThreadPoolExecutor(threads) as pool:
        runs = [(i % 4, pool.submit(work[i % 4])) for i in range(4 * rounds)]
        for kind, run in runs:
            assert run.result() == alone[kind], f"work {kind} gave another answer"


if __name__ == "__main__":
    if "--no-lock" in sys.argv:
        pdfium_lock.PDFIUM_LOCK = pdf_render.PDFIUM_LOCK = nullcontext()
    hammer()
