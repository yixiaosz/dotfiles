---
name: cover-letter-tailoring
description: >-
  Transform an informative, generic, detail-heavy, or unfinished cover letter draft
  (or a CV plus job description) into a sincere, concise, HR-readable, 1-page cover
  letter closely tailored to a specific role and organisation, including organisation
  research and a mandatory second-model naturalness and effectiveness review. Use when
  the user asks to write, polish, de-jargon, or tailor a cover letter for a specific
  job or internship application.
---

# Cover Letter Tailoring Workflow

Use this workflow to turn a raw, generic, or overly technical draft (or CV + JD) into a natural, sincere, closely tailored 1-page cover letter that passes first-pass HR screening while still resonating with technical hiring managers.

## Core Principles

- **Division of labour with the CV:** The CV carries dense specs, benchmarks, model names, and acronyms; the cover letter carries motivation, fit, engineering judgment, and plain-English communication.
- **HR-first readability:** Assume the first reader is an HR/People screener spending ~30 seconds on the letter. Avoid alphabet-soup jargon, dense metric dumps, and copy-pasted resume bullets.
- **Sincere human tone:** Aim for concise, respectful, humble, yet quietly confident prose (typically 4 short paragraphs, ~250–310 body words, strictly within **1 page**). Avoid LLM tells such as bold JD-mirroring bullet checklists, nested em-dash marathons, and hollow flattery.
- **Two-Message Gate:** Every finished cover letter must unmistakably answer:
  1. **Why I want this position** (both why this specific organisation *and* why this role/team at this stage of my growth).
  2. **Why the organisation should hire me** (concrete, plain-English differentiators that map cleanly to the attached CV).

## Step-by-Step Procedure

### 1. Gather Inputs & Context
Collect or confirm:
- The candidate's unfinished/generic draft and/or latest CV (read the actual CV file so every degree title, award name, and project claim is factually consistent).
- Target job description, role title, and organisation name.
- Locale and spelling convention (e.g., British/Australian English vs US English; expand region-specific degree abbreviations like `BS` → `Bachelor of Science` for UK/AU readers).
- Desired outputs (Markdown file, and whether to export a matching 1-page PDF).

### 2. Research the Organisation
Use `search_web` to look up the organisation across:
1. Its official website and flagship product/case-study pages.
2. General web/news results for real-world deployments, clients, or technical philosophy.
3. Community discussions (e.g., Reddit) for team culture and hiring context.

Extract **1–2 concrete, verifiable details** (such as a specific production deployment, engineering philosophy, or product focus) that genuinely connect to the candidate's own background. Never fabricate facts or quote buzzwords without tying them naturally to the candidate's experience.

### 3. Draft the Tailored, De-Jargoned Letter
Convert the raw draft or CV material into four tight prose paragraphs:
1. **Opening (~35–50 words):** State the exact role, organisation, and current academic/professional standing cleanly.
2. **Why This Organisation & Role (~65–85 words):** Connect 1–2 researched specifics about the organisation to what the candidate genuinely wants to learn and build in *this* role and team environment.
3. **Relevant Execution Without Jargon (~75–95 words):** Translate 1–2 strongest projects/internships into plain English—highlight *what problem was solved*, *practical lifecycle habits* (data curation, reliability/cost trade-offs, stress-testing), and *independent ownership*, leaving raw benchmarks and obscure acronyms on the CV.
4. **Team Fit & Respectful Close (~65–85 words):** Summarise core day-to-day tools succinctly (avoid long ATS keyword strings), highlight a distinguishing human/communication/cross-disciplinary strength, and close politely with appreciation.

### 4. Mandatory Second-Model Review
Before finalising, invoke a read-only `research` subagent (`invoke_subagent`) using a **different model** from your own (for example, `Gemini Carbon (High)` when drafting on Neon, or `Gemini Neon (High)` when drafting on Carbon; fall back to `pro` if unavailable).

Provide the reviewer subagent with:
- The draft cover letter, candidate background summary, and job/organisation context.
- Explicit instructions to evaluate and tighten the draft on:
  1. **Naturalness & HR cognitive load:** Flag abrupt technical terms, metric overload, resume duplication, or templated/AI-like phrasing.
  2. **Tone:** Verify respectful, humble, yet confident voice matching the target region's English conventions.
  3. **Two-Message Gate:** Explicitly audit whether the letter clearly communicates *(a) why the candidate wants this position* and *(b) why the organisation should hire them*, and fix any gap.

### 5. Independent Synthesis & Fact Check
Once the second-model review returns:
- Perform your **own independent check** of the Two-Message Gate and tone—do not blindly copy the subagent's rewrite.
- Cross-check every proper noun, degree title, award name, and technical claim against the candidate's CV and verified research (e.g., ensure award names match the exact official category).
- Keep body length around **250–310 words** so the letter breathes comfortably on 1 page.

### 6. Save & Optionally Render Matching PDF
- Save the final cover letter to the workspace (e.g., `<org>-cover-letter.md`).
- If the user requests a PDF, render a clean **1-page** PDF matching the candidate's CV typography (e.g., Typst with the CV's font family such as `XCharter`, A4 or US Letter matching the CV).
- **Visual verification (required for PDFs):** Render a PNG preview and inspect it with `read_file` to verify:
  - Strictly **1 page** (`pdfinfo` reports `Pages: 1`).
  - Balanced margins and whitespace, clean single-line header, no awkward hyphenations or orphan words.

## Final Verification Checklist
- [ ] Zero unexplained acronyms or dense metric dumps that would stall an HR reader.
- [ ] Every factual detail matches the candidate's CV and verified web research.
- [ ] Both **why I want the position** and **why you should hire me** are unmistakably clear.
- [ ] Consistent spelling/locale (British/Australian vs US English).
- [ ] Second-model review completed and synthesised with your own independent check.
- [ ] Fits cleanly on 1 page (visually verified if rendered to PDF).
