"""pdfium is used by one thread at a time (#671). Pure -- no DB."""
from __future__ import annotations

import ast
import gc
import subprocess
import sys
import threading
from pathlib import Path

import pypdfium2.raw as raw
import pytest
from ocrmypdf.builtin_plugins import pypdfium as ocr_plugin
from ocrmypdf.helpers import Resolution

from pdfium_hammer import NAME, TOKEN, source_pdf
from wordsworth import ocr
from wordsworth.eval.long_corpus_pdf import _rasterize
from wordsworth.pdf_boxes import build_box_map
from wordsworth.pdf_render import render
from wordsworth.pdf_text import positioned_text
from wordsworth.pdfium_lock import PDFIUM_LOCK, locked_pdf
from wordsworth.profiling import ProfilingError, profile_pdf

SRC = Path(__file__).parent.parent / "src" / "wordsworth"
HAMMER = Path(__file__).parent / "pdfium_hammer.py"


@pytest.fixture
def calls(monkeypatch):
    """Every call into the pdfium library, as (function, was the lock held)."""
    gc.collect()  # what earlier tests left open is not ours
    seen: list[tuple[str, bool]] = []

    def watched(name, func):
        def call(*args):
            seen.append((name, PDFIUM_LOCK.locked()))
            return func(*args)
        return call

    for name in dir(raw):
        if name.startswith("FPDF") and hasattr(getattr(raw, name), "argtypes"):
            monkeypatch.setattr(raw, name, watched(name, getattr(raw, name)))
    return seen


def _ocr_raster(pdf: bytes, tmp_path: Path) -> None:
    """ocrmypdf's own pdfium step, without the tesseract binary."""
    src, out = tmp_path / "in.pdf", tmp_path / "out.png"
    src.write_bytes(pdf)
    ocr._share_pdfium_lock()
    ocr_plugin.rasterize_pdf_page(
        input_file=src, output_file=out, raster_device="png16m",
        raster_dpi=Resolution(72, 72), pageno=1, page_dpi=None, rotation=None,
        filter_vector=False, stop_on_soft_error=True, options=None,
        use_cropbox=False)
    assert out.stat().st_size


def _box_map(pdf: bytes):
    text = positioned_text(pdf).replace(NAME, TOKEN)
    return build_box_map(pdf, text, [(TOKEN, NAME)])


PATHS = {
    "text": lambda pdf, tmp: positioned_text(pdf),
    "profile": lambda pdf, tmp: profile_pdf(pdf, 1),
    "box map": lambda pdf, tmp: _box_map(pdf),
    "render": lambda pdf, tmp: render(pdf, _box_map(pdf), {TOKEN: "[PERSOON 1]"}),
    "eval raster": lambda pdf, tmp: _rasterize(pdf, 0),
    "ocr raster": _ocr_raster,
}


@pytest.mark.parametrize("path", PATHS)
def test_every_call_into_pdfium_holds_the_lock(path, calls, tmp_path):
    PATHS[path](source_pdf(), tmp_path)
    gc.collect()  # an object left open would be closed here, without the lock
    names = {name for name, _ in calls}
    assert any(n.startswith("FPDF_Load") for n in names)  # the watch works
    assert "FPDF_CloseDocument" in names
    assert [name for name, held in calls if not held] == []
    assert not PDFIUM_LOCK.locked()


def test_only_the_lock_module_imports_pdfium():
    importers = set()
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom)
                     else [])
            if any(n.split(".")[0] == "pypdfium2" for n in names):
                importers.add(path.name)
    assert importers == {"pdfium_lock.py"}


def test_the_lock_is_released_after_a_failure():
    with pytest.raises(ProfilingError):
        profile_pdf(b"not a pdf", 1)
    assert not PDFIUM_LOCK.locked()
    with pytest.raises(RuntimeError, match="halfway"):
        with locked_pdf(source_pdf()):
            raise RuntimeError("halfway")
    assert not PDFIUM_LOCK.locked()


def test_a_render_lets_other_work_in_between_pages(monkeypatch):
    """Painting and encoding run without the lock."""
    import wordsworth.pdf_render as pdf_render

    pdf, held = source_pdf(), []
    encode = pdf_render._encode

    def watched(image):
        held.append(PDFIUM_LOCK.locked())
        return encode(image)

    monkeypatch.setattr(pdf_render, "_encode", watched)
    render(pdf, [], {})
    assert held == [False] * 3


def test_an_ocrmypdf_without_its_lock_is_refused(monkeypatch):
    monkeypatch.delattr(ocr_plugin, "_pdfium_lock")
    with pytest.raises(ocr.OcrError, match="_pdfium_lock"):
        ocr._share_pdfium_lock()


def test_text_waits_for_the_lock():
    pdf, done = source_pdf(), threading.Event()
    with PDFIUM_LOCK:
        worker = threading.Thread(target=lambda: (positioned_text(pdf), done.set()))
        worker.start()
        assert not done.wait(0.3)
    assert done.wait(10)
    worker.join()


def test_concurrent_pdf_work_survives():
    run = subprocess.run([sys.executable, str(HAMMER)], capture_output=True,
                         text=True, timeout=300)
    assert run.returncode == 0, f"exit {run.returncode}: {run.stderr[-2000:]}"
