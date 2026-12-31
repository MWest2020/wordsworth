# Tasks: one-pdf-at-a-time

## 1. Build
- [x] 1.1 `pdfium_lock.py`: the lock, and the only import of pypdfium2.
- [x] 1.2 Profiling, text, box map, render and the long-corpus generator use it.
- [x] 1.3 `ocr.py` gives ocrmypdf the same lock, or refuses.

## 2. Tests
- [x] 2.1 `tests/test_pdfium_lock.py`: every call into the library is watched on
      each path; the lock is free after a failure and between pages.
- [x] 2.2 `tests/pdfium_hammer.py`, run as its own process: concurrent work from
      threads. With `--no-lock` it shows the crash.

## 3. Verify
- [x] 3.1 Text and rendered PDF byte-identical to `main` on one synthetic and
      four existing PDFs.
- [x] 3.2 After the deploy (Mark's word): two PDF requests at once on one pod,
      both 200, no worker restart. Then archive this change.
      31 Dec 2026, homelab#194: two at once, both 200, but each on its own
      worker. So also three at once on the same pod (2 workers): all 200, two
      of them rendering in one worker. None was cached; no worker restarted.
