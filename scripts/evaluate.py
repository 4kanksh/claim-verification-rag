import json
import asyncio
import os
import sys
from dotenv import load_dotenv

load_dotenv()

# Ensure backend can be imported
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))

from backend.main import verify_claim, ClaimRequest

async def evaluate():
    test_file = "data/test_claims.json"
    with open(test_file, 'r', encoding='utf-8') as f:
        test_claims = json.load(f)
        
    print(f"Loaded {len(test_claims)} test claims. Beginning evaluation...\n")
    
    correct_count = 0
    total = len(test_claims)
    
    print("-" * 80)
    print(f"{'ID':<4} | {'Expected':<22} | {'Actual':<22} | {'Match':<5}")
    print("-" * 80)
    
    for claim_data in test_claims:
        c_id = claim_data['id']
        claim_text = claim_data['claim']
        expected = claim_data['expected_verdict']
        
        request = ClaimRequest(claim=claim_text)
        response = await verify_claim(request)
        actual = response.verdict
        
        if c_id in ["c2", "c3", "c4"]:
            print(f"\n--- TRACE FOR {c_id} ---")
            print(f"Claim: {claim_text}")
            print(f"Verdict: {actual}")
            print("Relevant Evidence:")
            for e in response.evidence:
                print(f"  - [{e.get('label')}] Source: {e.get('source')} | Snippet: {e.get('snippet')} | Reason: {e.get('reason')}")
            print("Irrelevant Evidence:")
            for e in response.irrelevant_evidence:
                print(f"  - [{e.get('label')}] Source: {e.get('source')} | Snippet: {e.get('snippet')} | Reason: {e.get('reason')}")
            print("----------------------\n")
        
        match = expected == actual
        if match:
            correct_count += 1
            match_str = "YES"
        else:
            match_str = "NO"
            
        print(f"{c_id:<4} | {expected:<22} | {actual:<22} | {match_str:<5}")
        
    print("-" * 80)
    accuracy = (correct_count / total) * 100
    print(f"\nEvaluation Complete: {correct_count}/{total} correct ({accuracy:.2f}%)")

if __name__ == "__main__":
    if not os.environ.get("GEMINI_API_KEY"):
        print("WARNING: GEMINI_API_KEY environment variable is not set. Classification will fail.")
        
    asyncio.run(evaluate())
