# ⚖️ AI-Powered Contract & Legal Document Risk Analyzer

A production-ready Streamlit application that automatically analyzes contracts and legal documents, extracts key clauses, detects risks with confidence scores, generates executive summaries, and produces downloadable PDF/DOCX risk assessment reports — powered by Google Gemini.

---

## Features

| Area | What's Implemented |
|---|---|
| **Authentication** | Registration, secure login (bcrypt password hashing + JWT session tokens), role-based access (`user` / `admin`), profile management, password change |
| **Document Upload** | PDF, DOCX, TXT with extension + magic-byte validation, 25MB size limit |
| **AI Document Analysis** | Contract type, parties, effective/expiry dates, payment terms, renewal/confidentiality/termination clauses, responsibilities |
| **Risk Detection** | Missing clauses, high-risk conditions, ambiguous statements, unusual payment terms, legal red flags — each with a severity level, confidence score, and explanation |
| **AI Summary** | Executive summary, key obligations, important dates, important clauses, recommended actions |
| **Semantic Search** | Natural-language queries over one document or across all of a user's documents, using sentence embeddings + FAISS, with an AI-generated direct answer on top of the retrieved excerpts |
| **AI Insights Dashboard** | Total documents, average risk score, high-risk document count, frequently detected risk types, recent processing history |
| **Report Generation** | Full risk assessment report exportable as PDF and DOCX |
| **Document History** | Per-user list of uploads with status, full analysis viewer, re-analysis, deletion |
| **Admin Panel** | User management (role changes, suspend/reactivate), system-wide stats, all-documents view with delete, system activity logs |

### Bonus features implemented
- **RAG-based Question Answering** — the Semantic Search page retrieves the most relevant clause chunks via FAISS and feeds them to Gemini to produce a grounded, direct answer (not just a list of matching excerpts).

### Bonus features not implemented (documented for transparency)
OCR for scanned PDFs, multi-language analysis, AI clause comparison between contract versions, voice summaries, email report delivery, and Docker deployment were left out to keep this submission focused — see **Extending This Project** below for notes on where each would hook in.

---

## Tech Stack

- **Language:** Python 3.12
- **Frontend:** Streamlit
- **LLM:** Google Gemini (`gemini-3.5-flash` by default, configurable — free tier) via `google-generativeai`
- **Embeddings / Vector Search:** `sentence-transformers` (`all-MiniLM-L6-v2`) + FAISS
- **Database:** SQLite (WAL mode)
- **Document Parsing:** PyMuPDF + pypdf (PDF), python-docx (DOCX)
- **Reports:** ReportLab (PDF), python-docx (DOCX)
- **Auth:** bcrypt + PyJWT
- **Testing:** pytest (56 tests, see [Testing](#testing))

NLP is handled entirely through LLM prompting rather than spaCy/NLTK pipelines — contracts vary too much in structure for rule-based clause parsing to hold up, so extraction, risk detection, and summarization are all done via structured JSON prompts to Gemini instead.

---

## AI Processing Workflow

```mermaid
flowchart TD
    A[User uploads PDF/DOCX/TXT] --> B[Validate: extension + magic bytes + size]
    B --> C[Extract raw text]
    C --> D[Save document + text to SQLite]
    D --> E[Clause Extraction<br/>Gemini structured JSON prompt]
    D --> F[Risk Detection<br/>Gemini structured JSON prompt]
    D --> G[Summarization<br/>Gemini structured JSON prompt]
    D --> H[Chunk + embed text<br/>sentence-transformers to FAISS]
    E --> I[Persist analysis + risk findings to SQLite]
    F --> I
    G --> I
    H --> J[Semantic search index ready]
    I --> K[Dashboard / History / Reports]
    J --> L[Natural-language search + RAG Q&A]
```

Each Gemini call is prompted to return **only** JSON matching an explicit schema. Responses are cleaned (markdown fences and trailing commas stripped), parsed, and defensively normalized — invalid enum values, out-of-range scores, and malformed entries are corrected or filtered rather than allowed to crash the pipeline or corrupt the database. If JSON parsing fails outright, one repair pass asks Gemini to fix its own broken output before giving up.

---

## Project Structure

```
contract-risk-analyzer/
├── streamlit_app.py           # Entry point: auth gate + home page
├── pages/                      # Streamlit requires this exact top-level folder name for multipage apps
│   ├── 1_Upload.py            # Upload + trigger analysis
│   ├── 2_Dashboard.py         # AI insights dashboard
│   ├── 3_History.py           # Document history + full analysis viewer + reports
│   ├── 4_Search.py            # Semantic search / RAG Q&A
│   ├── 5_Profile.py           # Profile management
│   └── 6_Admin.py             # Admin panel
├── app/
│   └── session.py             # Session state helpers (login/logout/guards)
├── core/
│   ├── database.py            # SQLite schema + connection handling
│   ├── auth.py                 # Registration, login, roles, JWT
│   ├── document_processor.py  # Upload validation + text extraction
│   ├── ai_engine.py            # Gemini prompts: extraction, risk, summary, Q&A
│   ├── semantic_search.py     # Embedding + FAISS indexing/search
│   ├── analysis_service.py    # Orchestrates the full pipeline + dashboard stats
│   └── report_generator.py    # PDF/DOCX report generation
├── tests/                      # pytest suite (56 tests)
├── sample_documents/           # 3 sample contracts for testing (see its README)
├── data/
│   ├── db/                     # SQLite database file lives here
│   ├── uploads/                 # Uploaded document files
│   └── reports/                 # Generated PDF/DOCX reports
├── .vscode/                     # Launch config, tasks, recommended extensions
├── requirements.txt
├── pytest.ini
└── .env.example
```

---

## Setup (VS Code)

### 1. Prerequisites
- Python 3.10+ installed
- A free Google Gemini API key: [aistudio.google.com/apikey](https://aistudio.google.com/apikey)
- VS Code with the **Python** extension (recommended extensions are pre-configured in `.vscode/extensions.json` — VS Code will prompt you to install them on first open)

### 2. Open the project
Open the `contract-risk-analyzer` folder in VS Code (**File → Open Folder**).

### 3. Create a virtual environment
Open a terminal in VS Code (`` Ctrl+` ``):

```bash
python -m venv venv
```

Activate it:
- **Windows:** `venv\Scripts\activate`
- **macOS/Linux:** `source venv/bin/activate`

Select this environment as your interpreter in VS Code: `Ctrl+Shift+P` → *Python: Select Interpreter* → choose the one inside `venv`.

### 4. Install dependencies
```bash
pip install -r requirements.txt
```
(Or use **Terminal → Run Task → Install Requirements**, pre-configured in `.vscode/tasks.json`.)

> First run will also download the `all-MiniLM-L6-v2` sentence-transformer model (~90MB) from Hugging Face the first time semantic search or analysis runs — this requires normal internet access and happens automatically.

### 5. Configure environment variables
```bash
cp .env.example .env
```
Edit `.env` and set:
```
GEMINI_API_KEY=your_actual_key_here
JWT_SECRET=any_random_string_you_want
```

### 6. Run the app
**Option A — VS Code Run/Debug panel:** press `F5` and select **"Streamlit: Run App"** (pre-configured in `.vscode/launch.json`). This lets you set breakpoints in your Python code.

**Option B — Terminal:**
```bash
streamlit run streamlit_app.py
```

**Option C — VS Code Task:** `Ctrl+Shift+P` → *Tasks: Run Task* → **Run Streamlit App**.

The app opens at `http://localhost:8501`. Register an account, then upload a document from `sample_documents/` to try it out.

---

## Testing

The project ships with a 56-test pytest suite covering auth, document validation/extraction (real PDF/DOCX/TXT files, not mocks), AI response parsing and defensive normalization, full pipeline orchestration, and report generation.

```bash
pip install pytest  # already in requirements.txt
pytest
```

AI-calling functions (`extract_clauses`, `detect_risks`, `generate_summary`) are tested by stubbing `_call_gemini` with `monkeypatch` rather than hitting the real API — this keeps tests fast, free, and independent of network/quota, while still fully exercising the JSON-cleaning, retry, and defensive-normalization logic that wraps every Gemini call. Document extraction tests use real PDF/DOCX files generated on the fly (via PyMuPDF/python-docx), not mocked text, so the actual parsing libraries are genuinely exercised.

---

## Environment Variables Reference

| Variable | Required | Description |
|---|---|---|
| `GEMINI_API_KEY` | Yes | Free-tier key from [Google AI Studio](https://aistudio.google.com/apikey) |
| `JWT_SECRET` | Yes | Any random string, used to sign session tokens |
| `GEMINI_MODEL_NAME` | No | Defaults to `gemini-3.5-flash`. Override if Google deprecates the default — see note below. |
| `DB_PATH` | No | Defaults to `data/db/app.db` |
| `UPLOAD_DIR` | No | Defaults to `data/uploads` |
| `REPORTS_DIR` | No | Defaults to `data/reports` |

> **Maintenance note:** Google retires old Gemini model versions on a fairly aggressive schedule — Gemini 1.5 and 2.0 Flash were both fully shut down within the lifetime of this project. If AI analysis starts failing with a `404 ... is not found for API version` error, the default model has likely been deprecated. Check the [current model list](https://ai.google.dev/gemini-api/docs/models), pick a current Flash-tier model, and set `GEMINI_MODEL_NAME` in `.env` — no code change needed. If you'd rather not think about this again, set `GEMINI_MODEL_NAME=gemini-flash-latest` — Google's auto-updating alias that always points at the current stable Flash release (with 2 weeks' notice by email before it changes). This project defaults to a pinned version instead, since Google's own guidance is that pinned stable versions are more predictable for production use.

---

## Design Notes / Production Considerations

- **Race-condition-safe schema init** — `database.py` uses a thread lock around `CREATE TABLE IF NOT EXISTS`, since Streamlit can spin up multiple session threads that would otherwise attempt concurrent schema creation on cold start.
- **Cross-platform file handling** — uploads are written to a temp file in the same target directory and atomically renamed (`os.replace`), avoiding partial files on crash and avoiding cross-device rename errors on Windows.
- **Defensive AI-output handling** — every Gemini JSON response is validated and repaired: enum fields fall back to safe defaults, scores are clamped to valid ranges, malformed list entries are filtered out. This was deliberately stress-tested (see `tests/test_ai_engine.py`) with adversarial inputs (out-of-range scores, invalid enums, non-dict entries).
- **Ownership boundaries** — regular users can only see/delete their own documents (enforced at the query level, not just the UI level); admins get a separate privileged path (`admin_delete_document`) for moderation.
- **Semantic indexing is best-effort** — if embedding generation fails for any reason, the analysis itself (extraction/risk/summary) still succeeds and is saved; only the search index is affected.

---

## Known Limitations

- Scanned/image-only PDFs will fail text extraction with a clear error message (OCR is a documented bonus feature, not implemented).
- The free Gemini tier has rate limits; very rapid consecutive uploads may need the built-in retry/backoff to kick in.
- Semantic search requires downloading the embedding model on first use, which needs outbound internet access to Hugging Face.

---

## Extending This Project

- **OCR:** hook `pytesseract` or a cloud OCR API into `document_processor.extract_text_pdf`'s failure path, before it raises `DocumentError`.
- **Docker:** the app has no external service dependencies beyond SQLite (file-based) and the Gemini API, so a single-stage `Dockerfile` copying the repo and running `streamlit run streamlit_app.py --server.address 0.0.0.0` would be sufficient — no docker-compose/multi-container setup needed.
- **Multi-language:** Gemini already handles non-English contracts reasonably well zero-shot; the main gap is UI copy, which is all in English.
- **Email delivery:** `report_generator.py` already returns a file path — wiring that into an SMTP/SendGrid call after generation is a small addition in `3_History.py`.
