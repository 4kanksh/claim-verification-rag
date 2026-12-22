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

def _load_api_keys():
    """Gemini keys in the order to try them.

    GEMINI_API_KEYS takes a comma-separated list; otherwise GEMINI_API_KEY and
    GEMINI_API_KEY_BACKUP are used. Duplicates and blanks are dropped.
    """
    raw = os.environ.get("GEMINI_API_KEYS", "")
    keys = [k.strip() for k in raw.split(",")]
    keys += [os.environ.get("GEMINI_API_KEY", "").strip(), os.environ.get("GEMINI_API_KEY_BACKUP", "").strip()]
    return list(dict.fromkeys(k for k in keys if k))

API_KEYS = _load_api_keys()
# Models to fall back through when one is rate-limited; flash-lite has its own, larger quota.
MODELS = [m.strip() for m in os.environ.get("GEMINI_MODELS", "gemini-2.5-flash,gemini-2.5-flash-lite").split(",") if m.strip()]
# After a key/model pair hits its limit, skip it for this many seconds instead of spending more requests on it.
RATE_LIMIT_COOLDOWN = int(os.environ.get("GEMINI_RATE_LIMIT_COOLDOWN", "60"))

_clients = {}
_cooldown_until = {}  # (key index, model) -> time.monotonic() when it may be tried again

class AllKeysRateLimited(Exception):
    pass

def _is_rate_limit(e: Exception) -> bool:
    text = str(e)
    return "RESOURCE_EXHAUSTED" in text or "429" in text

def _client(i: int):
    if i not in _clients:
        _clients[i] = genai.Client(api_key=API_KEYS[i])
    return _clients[i]

async def _generate_with_fallback(prompt: str) -> str:
    """Try each model on each key, moving on as soon as one is rate-limited."""
    if not API_KEYS:
        raise RuntimeError("No Gemini API key set: add GEMINI_API_KEY (and optionally GEMINI_API_KEY_BACKUP).")
    now = time.monotonic()
    for model in MODELS:
        for i in range(len(API_KEYS)):
            if _cooldown_until.get((i, model), 0) > now:
                continue
            try:
                response = await _client(i).aio.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type="application/json"),
                )
                return response.text
            except Exception as e:
                if not _is_rate_limit(e):
                    raise
                print(f"Gemini key #{i + 1} is rate-limited on {model}; trying the next option.")
                _cooldown_until[(i, model)] = time.monotonic() + RATE_LIMIT_COOLDOWN
    raise AllKeysRateLimited()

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
            return json.loads(await _generate_with_fallback(prompt))
        except AllKeysRateLimited:
            raise HTTPException(
                status_code=429,
                detail="Every Gemini API key and model is rate-limited right now. Try again in a minute.",
            )
        except Exception as e:
            print(f"Error classifying chunks: {e}")
            # Fallback if the LLM completely fails
            return [{"label": "NOT_RELEVANT", "reason": str(e)} for _ in chunk_texts]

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
