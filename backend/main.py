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
from tenacity import retry, stop_after_attempt, wait_exponential

load_dotenv()

app = FastAPI()

llm_semaphore = asyncio.Semaphore(1)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Models
embedding_model = SentenceTransformer('all-MiniLM-L6-v2')
chroma_client = chromadb.PersistentClient(path="backend/chroma_db")
collection = chroma_client.get_or_create_collection(name="articles")

class ClaimRequest(BaseModel):
    claim: str

class VerificationResponse(BaseModel):
    verdict: str
    confidence_score: int
    evidence: list
    irrelevant_evidence: list

@retry(stop=stop_after_attempt(5), wait=wait_exponential(multiplier=1, min=2, max=15))
async def classify_all_chunks_with_llm(claim: str, chunk_texts: list, metadatas: list):
    async with llm_semaphore:
        client = genai.Client() # Uses GEMINI_API_KEY env var
        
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
            response = await client.aio.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                )
            )
            results = json.loads(response.text)
            return results
        except Exception as e:
            if "RESOURCE_EXHAUSTED" in str(e) or "429" in str(e):
                print(f"Rate limited. Retrying batch request...")
                raise e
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
