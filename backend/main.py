from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import chromadb
from sentence_transformers import SentenceTransformer
import os
import json
import asyncio
from google import genai
from google.genai import types
from dotenv import load_dotenv
import time
import httpx

load_dotenv()

app = FastAPI()

llm_semaphore = asyncio.Semaphore(1)


# Comma-separated front-end origins allowed to call the API, e.g. "https://your-app.vercel.app".
# Defaults to "*" (any origin) for local development.
allowed_origins = [o.strip().rstrip("/") for o in os.environ.get("ALLOWED_ORIGINS", "*").split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Models
embedding_model = SentenceTransformer('all-MiniLM-L6-v2')
chroma_client = chromadb.PersistentClient(path="backend/chroma_db")
collection = chroma_client.get_or_create_collection(name="articles")

@app.get("/api/health")
async def health():
    return {"status": "ok", "chunks": collection.count()}

class ClaimRequest(BaseModel):
    claim: str

class VerificationResponse(BaseModel):
    verdict: str
    confidence_score: int
    evidence: list
    irrelevant_evidence: list

def _env_list(name: str, default: str = "") -> list:
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]

def _load_gemini_keys():
    """Gemini keys in the order to try them.

    GEMINI_API_KEYS takes a comma-separated list; GEMINI_API_KEY and
    GEMINI_API_KEY_BACKUP are added after it. Duplicates and blanks are dropped.
    """
    keys = _env_list("GEMINI_API_KEYS")
    keys += [os.environ.get("GEMINI_API_KEY", "").strip(), os.environ.get("GEMINI_API_KEY_BACKUP", "").strip()]
    return list(dict.fromkeys(k for k in keys if k))

GEMINI_KEYS = _load_gemini_keys()
# flash-lite has its own, larger quota, so it is tried when flash is limited.
GEMINI_MODELS = _env_list("GEMINI_MODELS", "gemini-2.5-flash,gemini-2.5-flash-lite")

# Free fallbacks tried, in order, when every Gemini option is limited or refused.
# Both use the OpenAI-compatible chat API; a provider is used only if its key is set,
# and its models are tried in order, skipping any that don't exist.
FALLBACK_PROVIDERS = [
    {
        "name": "Groq",
        "key": os.environ.get("GROQ_API_KEY", "").strip(),
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "models": _env_list("GROQ_MODELS", "llama-3.3-70b-versatile,openai/gpt-oss-120b,llama-3.1-8b-instant"),
    },
    {
        "name": "Cerebras",
        "key": os.environ.get("CEREBRAS_API_KEY", "").strip(),
        "url": "https://api.cerebras.ai/v1/chat/completions",
        "models": _env_list("CEREBRAS_MODELS", "qwen-3.8-27b,gpt-oss-120b"),
    },
]

# How long to skip an option after it fails, instead of spending more requests on it.
RATE_LIMIT_COOLDOWN = int(os.environ.get("RATE_LIMIT_COOLDOWN", os.environ.get("GEMINI_RATE_LIMIT_COOLDOWN", "60")))
REFUSED_COOLDOWN = int(os.environ.get("REFUSED_COOLDOWN", "3600"))  # bad key, no free tier, unknown model

_gemini_clients = {}
_cooldown_until = {}  # option name -> time.monotonic() when it may be tried again

class ProviderError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status

class NoProviderAvailable(Exception):
    def __init__(self, all_rate_limited: bool, failures: list):
        super().__init__("; ".join(failures))
        self.all_rate_limited = all_rate_limited

def _status_of(e: Exception):
    """HTTP-like status of a provider error: 429 rate limit, 401/403 refused, 404 unknown model."""
    status = getattr(e, "status", None) or getattr(e, "code", None)
    if isinstance(status, int):
        return status
    text = str(e)
    if "RESOURCE_EXHAUSTED" in text or "429" in text:
        return 429
    if "PERMISSION_DENIED" in text or "403" in text:
        return 403
    if "UNAUTHENTICATED" in text or "401" in text:
        return 401
    if "NOT_FOUND" in text or "404" in text:
        return 404
    return None

def _parse_labels(text: str) -> list:
    """Accept a JSON array, an object wrapping one, or either inside a code fence."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("\n") + 1:] if "\n" in text else text
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("["), text.rfind("]")
        if start == -1 or end <= start:
            raise ValueError("model reply was not JSON")
        data = json.loads(text[start:end + 1])
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), None)
    if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
        raise ValueError("model reply was not a list of labels")
    return data

def _gemini_client(i: int):
    if i not in _gemini_clients:
        _gemini_clients[i] = genai.Client(api_key=GEMINI_KEYS[i])
    return _gemini_clients[i]

def _gemini_option(i: int, model: str):
    async def call(prompt: str) -> str:
        response = await _gemini_client(i).aio.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        return response.text
    return f"Gemini key #{i + 1} / {model}", call

def _openai_compatible_option(provider: dict, model: str):
    async def call(prompt: str) -> str:
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                provider["url"],
                headers={"Authorization": f"Bearer {provider['key']}"},
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt + "\nReturn only the JSON array, with no other text."}],
                    "temperature": 0,
                    # Caps the reply; some providers otherwise reserve a large output budget against rate limits.
                    "max_completion_tokens": 1024,
                },
            )
        if r.status_code >= 400:
            raise ProviderError(r.status_code, f"{provider['name']} {r.status_code}: {r.text[:300]}")
        return r.json()["choices"][0]["message"]["content"]
    return f"{provider['name']} / {model}", call

def _options():
    opts = [_gemini_option(i, m) for m in GEMINI_MODELS for i in range(len(GEMINI_KEYS))]
    for provider in FALLBACK_PROVIDERS:
        if provider["key"]:
            opts += [_openai_compatible_option(provider, m) for m in provider["models"]]
    return opts

async def _classify_with_fallback(prompt: str) -> list:
    """Try Gemini (each model on each key), then the fallback providers, until one returns usable labels."""
    options = _options()
    if not options:
        raise NoProviderAvailable(False, ["no AI provider configured: set GEMINI_API_KEY or GROQ_API_KEY"])
    failures, all_rate_limited = [], True
    for name, call in options:
        if _cooldown_until.get(name, 0) > time.monotonic():
            continue
        try:
            return _parse_labels(await call(prompt))
        except Exception as e:
            status = _status_of(e)
            if status == 429:
                cooldown = RATE_LIMIT_COOLDOWN
            elif status in (401, 403, 404):
                cooldown, all_rate_limited = REFUSED_COOLDOWN, False
            else:
                cooldown, all_rate_limited = 0, False
            if cooldown:
                _cooldown_until[name] = time.monotonic() + cooldown
            failures.append(f"{name}: {status or type(e).__name__}")
            print(f"{name} failed ({status or e}); trying the next option.")
    raise NoProviderAvailable(all_rate_limited and bool(failures), failures or ["every option is cooling down"])

async def classify_all_chunks_with_llm(claim: str, chunk_texts: list, metadatas: list):
    async with llm_semaphore:
        prompt = f"""
You are a strict fact-checking assistant. You will be provided with a claim and a list of evidence chunks. 
For EACH evidence chunk, you need to determine if it supports or contradicts the given claim.
If a chunk does not contain enough information to make a determination, label it as NOT_RELEVANT.

Claim: {claim}

Evidence Chunks:
"""
        for i, (chunk, meta) in enumerate(zip(chunk_texts, metadatas)):
            prompt += f"\n[Chunk {i}]\nSource: {meta.get('source')} - {meta.get('title')}\nText: {chunk}\n"
            
        prompt += """
Output strictly in JSON format as an array of objects, where each object corresponds to a chunk in the order they were provided.
Schema:
[
  {"label": "SUPPORTS" | "CONTRADICTS" | "NOT_RELEVANT", "reason": "<one sentence explaining why>"}
]
"""
        try:
            return await _classify_with_fallback(prompt)
        except NoProviderAvailable as e:
            print(f"No AI provider available: {e}")
            if e.all_rate_limited:
                raise HTTPException(status_code=429, detail="Limit reached: this live demo runs on a free AI API tier, and its per-minute quota is used up. The app itself is working fine. Please try again in a minute.")
            raise HTTPException(status_code=503, detail="Limit reached: this live demo runs on a free AI API tier, and its usage quota is used up for now. The app itself is working fine. Please try again later.")

@app.post("/api/verify", response_model=VerificationResponse)
async def verify_claim(request: ClaimRequest):
    claim_embedding = embedding_model.encode(request.claim).tolist()
    
    results = collection.query(
        query_embeddings=[claim_embedding],
        n_results=8
    )
    
    documents = results['documents'][0]
    metadatas = results['metadatas'][0]
    
    if not documents:
        return VerificationResponse(verdict="Insufficient Evidence", confidence_score=0, evidence=[], irrelevant_evidence=[])
        
    classifications = await classify_all_chunks_with_llm(request.claim, documents, metadatas)
    
    # Ensure classifications matches the number of documents in case the LLM returned too few/many
    while len(classifications) < len(documents):
        classifications.append({"label": "NOT_RELEVANT", "reason": "LLM failed to evaluate this chunk."})
    
    supports_count = 0
    contradicts_count = 0
    
    evidence = []
    irrelevant_evidence = []
    
    for i in range(len(documents)):
        c = classifications[i]
        c['snippet'] = documents[i]
        c['source'] = metadatas[i].get('source')
        c['title'] = metadatas[i].get('title')
        
        if c.get('label') == 'SUPPORTS':
            supports_count += 1
            evidence.append(c)
        elif c.get('label') == 'CONTRADICTS':
            contradicts_count += 1
            evidence.append(c)
        else:
            irrelevant_evidence.append(c)
            
    if supports_count > 0 and contradicts_count == 0:
        verdict = "Likely True"
        confidence = min(100, supports_count * 25 + 25)
    elif contradicts_count > 0 and supports_count == 0:
        verdict = "Likely False"
        confidence = min(100, contradicts_count * 25 + 25)
    elif supports_count > 0 and contradicts_count > 0:
        verdict = "Disputed"
        confidence = 50
    else:
        verdict = "Insufficient Evidence"
        confidence = 0
        
    return VerificationResponse(
        verdict=verdict,
        confidence_score=confidence,
        evidence=evidence,
        irrelevant_evidence=irrelevant_evidence
    )
