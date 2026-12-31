# one-pdf-at-a-time

## Why

Issue #671. On 31 Dec 2026 two PDF requests at the same moment made an API
worker in production die with SIGSEGV. pdfium is not thread-safe, not even for
two different documents, and the code took no lock. Two users opening a PDF at
once can cause it, and it breaks off whatever else that worker was doing, such
as a reprocess.

Reproduced on 31 Dec 2026 with `tests/pdfium_hammer.py` (text, profiling, box
maps and renders from 8 threads): 5 of 5 runs without the lock crashed, 5 of 5
with it finished with the right answers.

## What changes

- One lock per process around every call into pdfium: profiling, text
  extraction, the box map, the render, and the generator of the synthetic long
  corpus. Reprocess goes through the same functions.
- OCR recovery too. ocrmypdf rasterises with pdfium inside the API process,
  under a lock of its own, which does not keep it apart from our work. It gets
  our lock. If a later ocrmypdf no longer has that lock, OCR refuses instead of
  running without one.
- Text extraction and the box map hold the lock for one document. A render
  holds it for one step on one page, so a long PDF does not hold up the rest.
- A page bitmap is closed explicitly. Until now the garbage collector closed
  it, in whichever thread it ran.

## What does not change

- The output: text, box maps and rendered PDFs are byte for byte the same, so
  `RENDER_VERSION` stays 2 and cached PDFs stay valid.
- Two workers or two pods still work at the same time; each has its own pdfium.
- No setting, no schema change.

## Considered and not chosen

- **A render queue with one worker.** The same exclusion with more parts, and
  it covers only renders.
- **Ghostscript for OCR**, through ocrmypdf's public `rasterizer` option. That
  avoids its private lock, but changes the image tesseract reads, and so
  possibly the text of a recovered document.

## Open questions

None.
