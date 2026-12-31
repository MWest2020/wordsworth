# pdf-redaction

## ADDED Requirements

### Requirement: pdfium is used by one thread at a time

Within one process, every call into pdfium SHALL be made while holding one
process-wide lock, opening and closing a document included. This SHALL cover
profiling, text extraction, the box map, the render and the rasterising that
OCR recovery does through ocrmypdf. The lock SHALL be released on every exit,
also after an error. Every pdfium object SHALL be closed under the lock and not
left to the garbage collector. No database, store or network call SHALL be made
while holding it. A render SHALL release the lock between pages.

#### Scenario: PDF work from several threads at once

- **WHEN** text extraction, profiling, box maps and renders run at the same time
  in threads of one process
- **THEN** the process survives and every result equals the one the same work
  gives alone

#### Scenario: Every path takes the lock

- **WHEN** the calls into the pdfium library are watched during text extraction,
  profiling, a box map, a render and ocrmypdf's rasterising
- **THEN** none is made without the lock

#### Scenario: A failure releases the lock

- **WHEN** a PDF cannot be opened, or the work on it raises an error
- **THEN** the lock is free for the next request

#### Scenario: A long render does not hold up other PDF work

- **WHEN** a page raster is painted and encoded during a render
- **THEN** the lock is free

#### Scenario: An ocrmypdf whose lock cannot be shared

- **WHEN** the installed ocrmypdf has no pdfium lock to replace
- **THEN** OCR fails with an `OcrError` and does not run without the lock
