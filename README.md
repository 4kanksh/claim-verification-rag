# ClaimCheck AI - RAG Claim Verification Pipeline

ClaimCheck is a Retrieval-Augmented Generation (RAG) web application designed to evaluate user-submitted claims against a trusted corpus of text articles. It retrieves relevant evidence and uses a Large Language Model to classify the evidence and output a final verdict with a confidence score.

**Live demo:** [claim-verification-rag.vercel.app](https://claim-verification-rag.vercel.app)

![ClaimCheck home page with the claim form, example claims, how it works and the knowledge base](docs/screenshots/home.png)

![A verified claim showing a Likely True verdict, a confidence score and the supporting evidence with reasoning](docs/screenshots/result.png)

## 🛠️ Tech Stack

### Backend
* **Framework:** FastAPI, Uvicorn
* **Language:** Python 3.11+
* **Dependencies:** `python-dotenv`, `pydantic`

### AI & Data Pipeline
* **Vector Database:** ChromaDB (Persistent local storage)
* **Embeddings:** `sentence-transformers` (`all-MiniLM-L6-v2`)
* **LLM Provider:** Google Gemini API (`gemini-2.5-flash`)
* **LLM SDK:** `google-genai`

### Frontend
* **Framework:** React (Vite)
* **Styling:** Tailwind CSS (v3)

---

## 🚀 Quick Start

1. **Clone the repo and install dependencies:**
```bash
   # Backend
   cd backend
   pip install -r requirements.txt

   # Frontend
   cd ../frontend
   npm install
```

2. **Set up your API key:**
   Create a `.env` file in the project root:
```
GEMINI_API_KEY=your_key_here
# Optional: tried when the first key is rate-limited
GEMINI_API_KEY_BACKUP=your_second_key
# Optional free fallback (https://console.groq.com/keys), used when Gemini is limited or refused
GROQ_API_KEY=your_groq_key
```
   You need at least one of `GEMINI_API_KEY` or `GROQ_API_KEY`. The backend tries, in order:
   `gemini-2.5-flash` on each Gemini key, `gemini-2.5-flash-lite` (a separate quota), then Groq
   (`llama-3.3-70b-versatile`, `openai/gpt-oss-120b`, `llama-3.1-8b-instant`).
   An option that is rate-limited is skipped for 60 seconds; one that refuses the key (for example
   Gemini's "free tier not available for this project") or doesn't know the model is skipped for an hour.
   Change the order with `GEMINI_MODELS` / `GROQ_MODELS` (comma-separated). Cerebras is also supported
   with `CEREBRAS_API_KEY`, though it now needs a payment method. If every option is rate-limited the API
   answers `429`; if every option fails for other reasons it answers `503`. The page shows the message.

3. **Build the vector database:**
```bash
   python scripts/ingest.py
```

4. **Run the app:**
```bash
   # Terminal 1 - Backend
   uvicorn backend.main:app --reload

   # Terminal 2 - Frontend
   cd frontend
   npm run dev
```

5. Open the local frontend URL in your browser and start verifying claims.

---

## 🏗️ Components & Workflow

### 1. Ingestion (`scripts/ingest.py`)
* Reads plain-text articles from `data/articles/`.
* Splits text into overlapping chunks (250 words per chunk, 50-word overlap) to retain context.
* Embeds the chunks using the `all-MiniLM-L6-v2` model.
* Upserts the vectors, original text, and metadata (title, source) into the local ChromaDB database (`backend/chroma_db`).

### 2. Backend API (`backend/main.py`)
* Exposes the `POST /api/verify` endpoint.
* **Workflow:**
  1. Embeds the user's claim string.
  2. Queries ChromaDB for the Top-8 most relevant chunks using semantic search.
  3. Batches the retrieved chunks into a **single prompt** and sends it to Gemini.
  4. Forces Gemini to output a strict JSON array classifying each chunk as `SUPPORTS`, `CONTRADICTS`, or `NOT_RELEVANT`, along with a 1-sentence reasoning.
  5. Aggregates the classifications:
     * *Supports only* → Likely True
     * *Contradicts only* → Likely False
     * *Both* → Disputed
     * *Neither* → Insufficient Evidence
  6. Calculates a confidence score and returns the structured payload.

### 3. Frontend Web UI (`frontend/`)
* Provides a clean, modern interface where users can type a claim.
* Displays a loading spinner while waiting for the LLM.
* Renders the final verdict with color-coded badges, a confidence progress bar, and expandable cards showing the exact source snippet, classification, and AI reasoning for both relevant and irrelevant evidence.

### 4. Evaluation (`scripts/evaluate.py`)
* An automated script that bypasses the HTTP layer to directly test the core RAG logic.
* Loads predefined test claims from `data/test_claims.json`.
* Outputs a trace for each claim and calculates overall system accuracy.

---

## 🐛 Errors Encountered & Architectural Fixes

Throughout the implementation, several hurdles were encountered and resolved:

### 1. Missing API Key Context
* **Error:** `ValueError: No API key was provided.`
* **Context:** The system attempted to invoke the Gemini client without the key present in the isolated terminal session.
* **Fix:** Introduced a `.env` file for secure credential storage and integrated `python-dotenv` into the backend and scripts to automatically parse and load the `GEMINI_API_KEY`.

### 2. Windows Terminal Encoding
* **Error:** `UnicodeEncodeError: 'cp932' codec can't encode character '\u2705'`
* **Context:** The `evaluate.py` script attempted to print checkmark (✅) and cross (❌) emojis to standard output, which crashed the default Windows PowerShell terminal (cp932 encoding).
* **Fix:** Simplified terminal output to use standard ASCII text (`YES`/`NO`) instead of emojis to ensure cross-platform terminal compatibility.

### 3. API Rate Limiting (The "Hanging" Bug)
* **Error:** `429 RESOURCE_EXHAUSTED` / `tenacity.RetryError`
* **Context:** Originally, the backend evaluated each retrieved chunk concurrently by firing off 8 separate API calls per claim via `asyncio.gather()`. Because Google's Free Tier strictly enforces a 15 Requests Per Minute (RPM) limit, processing even a single claim triggered instant rate limit blocks. The `tenacity` exponential backoff kicked in, causing the frontend to hang on "Checking..." for several minutes.
* **Fix (Major Optimization):** The LLM classification function (`classify_all_chunks_with_llm`) was entirely refactored to **batch** the requests. Instead of 8 calls, the backend now passes all 8 chunks of evidence in a single prompt payload and instructs the LLM to return a JSON array of evaluations. 
* **Result:** This reduced API calls by 8x, bypassing the rate limit entirely, and dropping the response time from >3 minutes to approximately ~5 seconds.

> **⚠️ Known Limitation:** In addition to the per-minute rate limit, Google's Gemini free tier also enforces a **daily quota** (~20 requests/day for `gemini-2.5-flash`), tracked independently. Even with the batching fix, heavy testing (e.g. running `evaluate.py` multiple times) can exhaust this daily cap, causing `429` errors until it resets. This is a hard ceiling on the free tier — not something batching or retries alone can fully work around.
