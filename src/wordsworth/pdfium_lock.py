# SPDX-License-Identifier: MIT
"""One thread at a time in pdfium, per process (#671).

PDFium is not thread-safe, not even for two different documents: two PDF
requests at once made an API worker die with SIGSEGV (2026-12-31). Every call
into it, opening and closing included, therefore runs under `PDFIUM_LOCK`.
This is the only module that imports pypdfium2; `tests/test_pdfium_lock.py`
checks that, and that no call into the library is made without the lock.

Two rules for a caller:

- Close every pdfium object before the lock is released. What is left open is
  closed by the garbage collector, in whichever thread it happens to run.
- Take no other lock and wait for nothing (database, store, network) while
  holding it. It is the last lock in the order (docs/reference/lock-order.md).

It is a plain lock, not re-entrant: taking it twice in one thread hangs, so a
function that holds it must not call one that takes it.
"""
from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

import pypdfium2 as pdfium

PDFIUM_LOCK = threading.Lock()


@contextmanager
def locked_pdf(pdf_bytes: bytes) -> Iterator[pdfium.PdfDocument]:
    """The document, with the lock held from before it is opened until after
    it is closed. For work that is short per document (text, positions)."""
    with PDFIUM_LOCK:  # released on every exit, also when opening fails
        pdf = pdfium.PdfDocument(pdf_bytes)
        try:
            yield pdf
        finally:
            pdf.close()


@contextmanager
def shared_pdf(pdf_bytes: bytes) -> Iterator[pdfium.PdfDocument]:
    """The document, with the lock held only to open and to close it. The
    caller takes `PDFIUM_LOCK` around each step in between. For a render,
    which takes seconds per page: other PDF work gets its turn between pages."""
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(pdf_bytes)
    try:
        yield pdf
    finally:
        with PDFIUM_LOCK:
            pdf.close()


def page_image(page: pdfium.PdfPage, scale: float):
    """The page as an RGB PIL image that no longer refers to pdfium memory:
    `convert` copies, and the bitmap is closed here. Caller holds the lock."""
    bitmap = page.render(scale=scale)
    try:
        return bitmap.to_pil().convert("RGB")
    finally:
        bitmap.close()
