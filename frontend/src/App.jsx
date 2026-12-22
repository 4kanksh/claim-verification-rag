import React, { useState } from 'react';

// Set VITE_API_URL on Vercel to the Render back end, e.g. https://claimcheck-backend.onrender.com
const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');

// One-click examples: a mix of claims the knowledge base supports, contradicts, and doesn't cover.
const EXAMPLE_CLAIMS = [
  'Oracle is laying off 5,000 employees to focus on AI.',
  'Microsoft laid off 1,900 employees in its gaming division.',
  'Coinbase is hiring 1,200 new employees.',
  'LinkedIn laid off 4,000 employees.',
  'Apple laid off 2,000 employees.',
];

function App() {
  const [claim, setClaim] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  const handleCheck = async (e) => {
    e.preventDefault();
    if (!claim.trim()) return;

    setLoading(true);
    setResult(null);
    setError(null);

    try {
      const response = await fetch(`${API_URL}/api/verify`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ claim }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.detail || 'Failed to verify claim');
      }
      
      const data = await response.json();
      setResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const getVerdictColor = (verdict) => {
    switch (verdict) {
      case 'Likely True': return 'bg-emerald-100 text-emerald-800 border-emerald-200';
      case 'Likely False': return 'bg-rose-100 text-rose-800 border-rose-200';
      case 'Disputed': return 'bg-amber-100 text-amber-800 border-amber-200';
      default: return 'bg-gray-100 text-gray-800 border-gray-200';
    }
  };

  const getLabelColor = (label) => {
    if (label === 'SUPPORTS') return 'text-emerald-600 bg-emerald-50 border-emerald-200';
    if (label === 'CONTRADICTS') return 'text-rose-600 bg-rose-50 border-rose-200';
    return 'text-gray-600 bg-gray-50 border-gray-200';
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 to-slate-100 p-8 font-sans">
      <div className="max-w-4xl mx-auto space-y-8">
        {/* Header */}
        <div className="text-center space-y-4">
          <h1 className="text-4xl font-extrabold text-slate-900 tracking-tight">
            ClaimCheck <span className="text-blue-600">AI</span>
          </h1>
          <p className="text-slate-500 text-lg max-w-2xl mx-auto">
            Verify claims against our trusted knowledge base using semantic search and reasoning.
          </p>
          <p className="text-slate-400 text-sm">
            Knowledge base: 2026 news on layoffs at Citi, Coinbase, LinkedIn, Microsoft and Oracle.
          </p>
        </div>

        {/* Input Card */}
        <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-6">
          <form onSubmit={handleCheck} className="flex gap-4">
            <input
              type="text"
              value={claim}
              onChange={(e) => setClaim(e.target.value)}
              placeholder="Enter a claim to verify... (e.g., 'Oracle is laying off 5000 employees')"
              className="flex-1 px-4 py-3 rounded-xl border border-slate-200 bg-white text-slate-900 placeholder:text-slate-400 focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none transition-all"
            />
            <button
              type="submit"
              disabled={loading || !claim.trim()}
              className="px-6 py-3 bg-blue-600 hover:bg-blue-700 text-white font-medium rounded-xl transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2 shadow-sm"
            >
              {loading ? (
                <>
                  <svg className="animate-spin h-5 w-5 text-white" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path></svg>
                  Checking...
                </>
              ) : 'Verify Claim'}
            </button>
          </form>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <span className="text-sm text-slate-500">Try an example:</span>
            {EXAMPLE_CLAIMS.map((example) => (
              <button
                key={example}
                type="button"
                onClick={() => setClaim(example)}
                disabled={loading}
                className={`text-sm px-3 py-1.5 rounded-full border transition-colors disabled:opacity-50 ${claim === example ? 'bg-blue-50 border-blue-300 text-blue-700' : 'bg-slate-50 border-slate-200 text-slate-700 hover:bg-slate-100'}`}
              >
                {example}
              </button>
            ))}
          </div>
          {error && <p className="text-rose-500 mt-4 text-sm font-medium">{error}</p>}
        </div>

        {/* Results Section */}
        {result && (
          <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-500">
            {/* Verdict Overview */}
            <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-8 flex flex-col items-center gap-6">
              <div className={`px-6 py-2 rounded-full border-2 font-bold text-xl uppercase tracking-wider ${getVerdictColor(result.verdict)}`}>
                {result.verdict}
              </div>
              
              <div className="w-full max-w-md space-y-2">
                <div className="flex justify-between text-sm font-medium text-slate-600">
                  <span>Confidence Score</span>
                  <span>{result.confidence_score}%</span>
                </div>
                <div className="h-3 w-full bg-slate-100 rounded-full overflow-hidden">
                  <div 
                    className={`h-full rounded-full transition-all duration-1000 ${result.confidence_score > 75 ? 'bg-emerald-500' : result.confidence_score > 40 ? 'bg-amber-500' : 'bg-rose-500'}`}
                    style={{ width: `${result.confidence_score}%` }}
                  />
                </div>
              </div>
            </div>

            {/* Evidence Cards */}
            <div className="space-y-4">
              <h2 className="text-xl font-bold text-slate-900">Relevant Evidence ({result.evidence.length})</h2>
              {result.evidence.length === 0 ? (
                <p className="text-slate-500 italic bg-white p-6 rounded-xl border border-slate-200 text-center">No relevant evidence found.</p>
              ) : (
                <div className="grid gap-4">
                  {result.evidence.map((ev, i) => (
                    <div key={i} className="bg-white rounded-xl shadow-sm border border-slate-200 p-6 space-y-4 hover:shadow-md transition-shadow">
                      <div className="flex justify-between items-start gap-4">
                        <div>
                          <span className="font-semibold text-slate-900">{ev.source}</span>
                          <span className="text-slate-400 mx-2">•</span>
                          <span className="text-slate-500 text-sm">{ev.title}</span>
                        </div>
                        <span className={`px-3 py-1 rounded-full text-xs font-bold border uppercase tracking-wide ${getLabelColor(ev.label)}`}>
                          {ev.label}
                        </span>
                      </div>
                      
                      <p className="text-slate-700 leading-relaxed border-l-4 border-slate-200 pl-4 italic">
                        "{ev.snippet}"
                      </p>
                      
                      <div className="bg-slate-50 rounded-lg p-4 text-sm text-slate-600">
                        <span className="font-semibold text-slate-900 mr-2">Reasoning:</span> 
                        {ev.reason}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Irrelevant Results Toggle */}
            {result.irrelevant_evidence.length > 0 && (
              <details className="group bg-white rounded-xl shadow-sm border border-slate-200">
                <summary className="p-4 font-medium text-slate-600 cursor-pointer select-none hover:text-slate-900 flex items-center justify-between">
                  <span>View Irrelevant Sources ({result.irrelevant_evidence.length})</span>
                  <svg className="w-5 h-5 transition-transform group-open:rotate-180" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                  </svg>
                </summary>
                <div className="p-4 border-t border-slate-200 space-y-4 bg-slate-50 rounded-b-xl">
                  {result.irrelevant_evidence.map((ev, i) => (
                    <div key={i} className="text-sm bg-white p-4 rounded-lg border border-slate-200">
                      <div className="font-semibold text-slate-700 mb-1">{ev.source} - {ev.title}</div>
                      <p className="text-slate-500 mb-2 truncate">"{ev.snippet}"</p>
                      <p className="text-slate-400 italic">Reason: {ev.reason}</p>
                    </div>
                  ))}
                </div>
              </details>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export default App;
