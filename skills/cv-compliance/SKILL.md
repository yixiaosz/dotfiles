---
name: cv-compliance
description: >-
  Audit, fix, and lightly review CVs, cover letters, and merged application PDFs for
  VMock, Smart Resume, and ATS compliance (both PDF file-format internals and lightweight,
  non-restrictive content/locale polish). Use when a resume PDF is rejected as invalid or
  damaged, when compiling RenderCV/Typst resumes or merging submission packets, or when
  checking CV formatting, locale consistency, and readability before submission.
---

# CV & Application PDF Compliance

Make CV, cover letter, and combined submission PDFs reliably parseable by strict ATS/VMock backends while keeping content reviews lightweight, advisory, and tailored to the candidate's goals.

## 1. File-Format Compliance (Strict)

### Audit Before & After
Inspect every target PDF (and every component PDF before merging) using:
- `pdffonts <file>` — Target **100% `TrueType` (`WinAnsi`)** with `emb=yes` and `uni=yes`. Flag `CID Type 0C` (`.otf`/CFF), `Type 3`, or `Identity-H` fonts—these are the primary cause of VMock *"Invalid or Damaged PDF File"* rejections even when desktop viewers render the file fine.
- `pdfinfo <file>` — Confirm 0 `stderr` errors (watch for Poppler's `Syntax Error: Suspects object is wrong type (boolean)` on Typst 0.14+/0.15 tagged PDFs), unencrypted, expected page count and page size (e.g., A4 or US Letter), and classic `PDF 1.4` when strict compatibility is needed.
- `pdftotext <file> -` — Verify clean text extraction and scan for invisible/broken Unicode (e.g., `U+FE0E` variation selectors, inverted smart quotes like `‘25` instead of `’25`).
- `pikepdf` (`uvx --with pikepdf`) — Verify `pdf.check_pdf_syntax()` returns `[]` and check for dangling `/StructParent` (on link annotations) or `/StructParents` (on pages) when `/StructTreeRoot` is absent.

### Proven VMock/ATS-Safe Pipeline (RenderCV / Typst)
1. **Use a `.ttf` font at source** (e.g., `Liberation Serif`, `Gentium Book Plus`, `Lato`, `Roboto`) instead of `.otf` fonts (like `XCharter`), because `pdftocairo` only emits `TrueType` `WinAnsi` from `.ttf` sources.
2. **Flatten font encodings via Cairo:**
   ```bash
   pdftocairo -pdf raw.pdf cairo.pdf
   ```
   This converts `CID TrueType` into standard `TrueType` (`WinAnsi`) with plain readable text streams and removes Typst metadata, `/ICCBased` profiles, and `/MarkInfo /Suspects`.
3. **Restore clean links & save as classic PDF 1.4 via `pikepdf`:**
   - Copy only minimal URI `/Link` annotations from `raw.pdf` (`/Type`, `/Subtype`, `/Rect`, `/Border`, `/A << /S /URI /URI ... >>`)—never copy `/StructParent`.
   - Delete `/StructParents` from all pages.
   - Save with `force_version="1.4"` and `object_stream_mode=pikepdf.ObjectStreamMode.disable`.

### Merging Multi-Page Submissions
- Audit and normalise **every** source PDF before merging (e.g., cover letter + CV + transcript); a single raw Typst cover letter will silently re-introduce `CID Type 0C` fonts and dangling `/StructParent` entries into the merged file.
- Keep cover letter and CV typography consistent, strip `/StructParents` across all merged pages, and save as `PDF 1.4`.

### Known Pitfalls to Avoid
- **Never use `pdf2ps | ps2pdf`** — converts text into `Type 3` fonts with garbled character mapping.
- **Don't rely on plain `gs -sDEVICE=pdfwrite` on `.otf`/Typst PDFs** — preserves `CID Type 0C` (`Identity-H`), keeps `Creator: Typst`, and leaves dangling `/StructParent` entries after stripping `/StructTreeRoot`.

### Visual Verification
Always inspect the rendered PDF with `read_file` to verify page count, margins, font consistency across pages, and absence of awkward wraps or orphan lines.

---

## 2. Content-Format Review (Lightweight & Advisory)

Treat content guidelines as **optional suggestions, not rigid rules**. Preserve the candidate's authentic voice, factual scope, and role focus—never pad older or less-relevant roles just to chase an automated score.

Apply only what is relevant to the user's target region and role:
- **Locale & consistency:** Match regional spelling/punctuation (e.g., AU/UK `-ise`/`-our`, spaced en-dashes ` – `, uniform 3-letter months `Jan`–`Dec`, hemisphere-neutral dates instead of `Spring 2023`, country names on foreign cities, parallel degree titles such as `Bachelor of Science` or unpunctuated `BSc`).
- **CV-calibrated de-jargoning:** Keep real ATS keywords, tools, and meaningful metrics, but flag low-signal clutter (hardware SKUs/DOF counts already listed in Skills, internal simulator thresholds, dataset version numbers, unexplained niche acronyms).
- **Impact & soft-skill balance:** Flag passive starter verbs (`Supported`, `Collected`, `Helped`) or bullets missing clear outcomes; surface genuine leadership, communication, and teamwork signals only where truthful and concise.
- **Tight layout:** Flag 1–2 word orphan wrap lines and page-budget spills.
