# ADR 006: OCR-Capable Ingestion

## Status

Accepted

## Context

Internal document collections usually include a mix of machine-readable PDFs, Office files, scanned documents, and image-heavy material. The exact corpus mix is not yet known, so assume it is mainly PDFs plus Office files until the first corpus inventory says otherwise. Also assume the initial corpus and query workload is English-first; parser and OCR defaults should be judged against that baseline until real corpus evidence says otherwise. Text-only ingestion would silently reduce coverage, while a pure OCR-first stack would lose structure that matters for chunking and citations.

## Decision

Support OCR-capable ingestion with a tiered parser strategy:

- use Docling 2.90.0 as the primary parser for PDFs and image-heavy documents when layout, tables, or reading order matter
- use Apache Tika 3.3.0 for `DOCX`, `PPTX`, `XLSX`, and other Office or legacy formats, and as the broad fallback parser when the primary path fails
- keep PaddleOCR 3.x (`PP-StructureV3` with `PP-OCRv5`) as the OCR fallback and validation path for scanned or parser-ambiguous documents until Docling is proven on the actual corpus

Normalize every extraction into a common record containing `parser_source`, `page_ref`, `reading_order`, `bbox` or layout metadata when available, `table_content`, `metadata`, and `extraction_confidence`.

Preserve page references, layout metadata where available, reading order, and confidence metadata so downstream citation quality and ingestion health can be monitored.

### Why This Choice

Docling is the better current fit for a document-QA pipeline than an OCR-only default because it can preserve the structure that matters for chunking, citations, and table-heavy documents. Apache Tika still earns a place because it remains a pragmatic broad parser for Office and legacy formats without forcing the team to stitch together many format-specific extractors. Tika is mentioned less often in modern RAG tooling because it is a general extraction framework rather than a RAG-first document model, which is exactly why it is a better scoped parser than a primary PDF parser in this stack. PaddleOCR remains useful because the project already needs an OCR-capable fallback and validation path for scanned or parser-ambiguous material while corpus-specific Docling quality is being proven. This tiered design gives better document coverage and a safer operational fallback than standardizing on one parser or one OCR engine for every source type.

## Consequences

Positive:

- improves corpus coverage
- allows citations back to scanned source pages
- reduces the chance of missing critical content that exists only in image form
- stays compatible with an on-prem, open-source toolchain
- provides a layout-aware path for PDFs and scanned documents instead of only plain OCR text
- keeps chunking and citation logic stable behind one normalized extraction schema

Negative:

- increases ingestion complexity and runtime
- introduces parser routing and OCR quality as additional operational dependencies
- requires regression testing across Docling, Tika, and PaddleOCR paths as source mixes change
- outputs still need validation on difficult source files

## Rejected Alternatives

### Text-only ingestion

- simplest pipeline
- rejected because it excludes part of the source corpus and creates uneven answer quality

### Apache Tika as the primary parser

- broad format coverage and mature deployment model
- rejected because it is weaker than Docling on the layout and provenance fidelity that matter most for RAG chunking and citations

### Docling only for every file type

- simplifies the parser stack on paper
- rejected because Office and legacy-format breadth is better with Tika kept as a fallback

### PaddleOCR 3.x as the primary OCR and parsing stack

- strong current OCR toolkit and still self-hostable
- rejected as the default because this design benefits more from Docling's document-conversion path plus Tika's broad file-format coverage than from centering the ingestion stack on a standalone OCR toolkit; PaddleOCR stays as the fallback and validation path instead

### Cloud OCR or parsing APIs

- can improve accuracy and reduce local maintenance
- rejected because the serving environment is on-prem and internet-restricted, and external document processing raises governance concerns for internal material
