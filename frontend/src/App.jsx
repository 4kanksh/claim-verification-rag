import { useEffect, useState } from 'react';

// Set VITE_API_URL on Vercel to the Render back end, e.g. https://claimcheck-backend.onrender.com
const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');
const REPO_URL = 'https://github.com/4kanksh/claim-verification-rag';

// One-click examples: a mix of claims the knowledge base supports, contradicts, and doesn't cover.
const EXAMPLE_CLAIMS = [
  'Oracle is laying off 5,000 employees to focus on AI.',
  'Microsoft laid off 1,900 employees in its gaming division.',
  'Coinbase is hiring 1,200 new employees.',
  'LinkedIn laid off 4,000 employees.',
  'Apple laid off 2,000 employees.',
];

// Mirrors data/articles/: the documents the backend indexes at build time.
const KNOWLEDGE_BASE = [
  { company: 'Citi', source: 'Financial Times', title: 'Citi Group 2026 Restructuring' },
  { company: 'Coinbase', source: 'CoinDesk', title: 'Coinbase 2026 Headcount Reductions' },
  { company: 'LinkedIn', source: 'Bloomberg', title: 'LinkedIn Trims Sales Team' },
  { company: 'Microsoft', source: 'The Verge', title: 'Microsoft Gaming Division Cuts' },
  { company: 'Microsoft', source: 'IGN', title: 'Xbox Restructuring 2026' },
  { company: 'Oracle', source: 'TechCrunch', title: 'Oracle Layoffs 2026' },
  { company: 'Oracle', source: 'Wall Street Journal', title: 'Oracle Q2 Reorg' },
];

const STEPS = [
  {
    name: 'Retrieve',
    text: 'The claim is embedded with all-MiniLM-L6-v2 and matched against the indexed articles in ChromaDB, returning up to 8 passages.',
  },
  {
    name: 'Classify',
    text: 'An LLM labels each passage as supporting, contradicting or not relevant to the claim, in a single batched request (Gemini, with Groq as fallback).',
  },
  {
    name: 'Verdict',
    text: 'The labels are combined into a verdict and a confidence score, shown with every passage and the reasoning behind its label.',
  },
];

const VERDICTS = [
  { label: 'Likely True', dot: 'bg-emerald-500', text: 'Only supporting evidence was found.' },
  { label: 'Likely False', dot: 'bg-rose-500', text: 'Only contradicting evidence was found.' },
  { label: 'Disputed', dot: 'bg-amber-500', text: 'Sources both support and contradict the claim.' },
  { label: 'Insufficient Evidence', dot: 'bg-slate-400', text: 'Nothing in the knowledge base addresses the claim.' },
];

const STATUS = {
  checking: { dot: 'bg-slate-400', text: 'Connecting to server…' },
  waking: { dot: 'bg-amber-500 animate-pulse', text: 'Waking server (free hosting sleeps when idle, about 1 min)' },
  ready: { dot: 'bg-emerald-500', text: 'Server ready' },
  offline: { dot: 'bg-rose-500', text: 'Server unreachable, try again later' },
};

function useServerStatus() {
  const [status, setStatus] = useState('checking');
  useEffect(() => {
    let cancelled = false;
    let attempts = 0;
    let retry;
    const slow = setTimeout(() => !cancelled && setStatus((s) => (s === 'checking' ? 'waking' : s)), 2500);
    const check = async () => {
      attempts += 1;
      try {
        const r = await fetch(`${API_URL}/api/health`);
        if (!r.ok) throw new Error(String(r.status));
        if (!cancelled) setStatus('ready');
      } catch {
        if (cancelled) return;
        if (attempts >= 30) setStatus('offline');
        else retry = setTimeout(check, 5000);
      }
    };
    check();
    return () => {
      cancelled = true;
      clearTimeout(slow);
      clearTimeout(retry);
    };
  }, []);
  return status;
}

function sectionTitle(text, id) {
  return (
    <h2 id={id} className="text-xs font-semibold uppercase tracking-wider text-teal-800 mb-3 scroll-mt-20">
      {text}
    </h2>
  );
}

function App() {
  const [claim, setClaim] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const status = useServerStatus();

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
      case 'Likely True': return 'bg-emerald-50 text-emerald-800 border-emerald-200';
      case 'Likely False': return 'bg-rose-50 text-rose-800 border-rose-200';
      case 'Disputed': return 'bg-amber-50 text-amber-800 border-amber-200';
      default: return 'bg-slate-50 text-slate-700 border-slate-200';
    }
  };

  const getLabelColor = (label) => {
    if (label === 'SUPPORTS') return 'text-emerald-700 bg-emerald-50 border-emerald-200';
    if (label === 'CONTRADICTS') return 'text-rose-700 bg-rose-50 border-rose-200';
    return 'text-slate-600 bg-slate-50 border-slate-200';
  };

  const s = STATUS[status];

  return (
    <div className="min-h-screen bg-[#F6F7F4] text-slate-900 font-sans flex flex-col">
      {/* Top bar */}
      <header className="sticky top-0 z-10 bg-white border-b-2 border-teal-700">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <a href="/" className="text-xl font-bold tracking-tight text-[#134E4A]">
            ClaimCheck <span className="text-teal-700">AI</span>
          </a>
          <nav className="flex items-center gap-5 text-sm text-slate-600">
            <a href="#how-it-works" className="hover:text-slate-900">How it works</a>
            <a href={REPO_URL} target="_blank" rel="noreferrer" className="hover:text-slate-900">GitHub</a>
          </nav>
        </div>
      </header>

      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 py-8 grid gap-8 lg:grid-cols-3">
        {/* Main column */}
        <div className="lg:col-span-2 space-y-8 min-w-0">
          <section className="rounded-lg bg-teal-700/5 border border-teal-100 px-5 py-6">
            <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight text-[#134E4A]">Check a claim against trusted sources</h1>
            <p className="mt-2 text-slate-600 max-w-2xl">
              ClaimCheck retrieves the most relevant passages from a curated set of news articles and has a language
              model judge each one, so every verdict comes with the evidence behind it.
            </p>
            <div className="mt-3 inline-flex items-center gap-2 text-xs text-slate-500">
              <span className={`h-2 w-2 rounded-full ${s.dot}`} />
              <span>{s.text}</span>
            </div>
          </section>

          {/* Input */}
          <section className="bg-white rounded-lg border border-slate-200 border-t-[3px] border-t-teal-700 p-5 shadow-sm">
            <form onSubmit={handleCheck} className="flex flex-col sm:flex-row gap-3">
              <input
                type="text"
                value={claim}
                onChange={(e) => setClaim(e.target.value)}
                placeholder="Enter a claim, e.g. Oracle is laying off 5,000 employees"
                className="flex-1 px-3.5 py-2.5 rounded-md border border-slate-300 bg-white text-slate-900 placeholder:text-slate-400 focus:ring-2 focus:ring-teal-600 focus:border-teal-600 outline-none"
              />
              <button
                type="submit"
                disabled={loading || !claim.trim()}
                className="px-5 py-2.5 bg-teal-700 hover:bg-teal-800 text-white text-sm font-medium rounded-md transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
              >
                {loading ? (
                  <>
                    <svg className="animate-spin h-4 w-4 text-white" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path></svg>
                    Checking…
                  </>
                ) : 'Verify claim'}
              </button>
            </form>
            <div className="mt-4">
              <p className="text-xs text-slate-500 mb-2">Try an example</p>
              <div className="flex flex-wrap gap-2">
                {EXAMPLE_CLAIMS.map((example) => (
                  <button
                    key={example}
                    type="button"
                    onClick={() => setClaim(example)}
                    disabled={loading}
                    className={`text-left text-xs sm:text-sm px-2.5 py-1 rounded-md border transition-colors disabled:opacity-50 ${claim === example ? 'bg-teal-700 border-teal-700 text-white' : 'bg-white border-slate-200 text-slate-700 hover:border-teal-300 hover:bg-teal-50 hover:text-teal-800'}`}
                  >
                    {example}
                  </button>
                ))}
              </div>
            </div>
            {error && <p className="text-rose-600 mt-4 text-sm">{error}</p>}
          </section>

          {/* Results */}
          {result && (
            <section className="space-y-5">
              <div className="bg-white rounded-lg border border-slate-200 p-5 flex flex-col sm:flex-row sm:items-center gap-5">
                <div className={`self-start px-4 py-1.5 rounded-md border font-semibold uppercase tracking-wide text-sm ${getVerdictColor(result.verdict)}`}>
                  {result.verdict}
                </div>
                <div className="flex-1 space-y-1.5">
                  <div className="flex justify-between text-sm text-slate-600">
                    <span>Confidence</span>
                    <span className="font-medium text-slate-900">{result.confidence_score}%</span>
                  </div>
                  <div className="h-2 w-full bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all duration-700 ${result.confidence_score > 75 ? 'bg-emerald-500' : result.confidence_score > 40 ? 'bg-amber-500' : 'bg-rose-500'}`}
                      style={{ width: `${result.confidence_score}%` }}
                    />
                  </div>
                </div>
              </div>

              <div>
                {sectionTitle(`Relevant evidence (${result.evidence.length})`)}
                {result.evidence.length === 0 ? (
                  <p className="text-slate-500 bg-white p-5 rounded-lg border border-slate-200 text-sm">
                    No passage in the knowledge base supports or contradicts this claim.
                  </p>
                ) : (
                  <div className="space-y-3">
                    {result.evidence.map((ev, i) => (
                      <article key={i} className="bg-white rounded-lg border border-slate-200 p-5 space-y-3">
                        <div className="flex justify-between items-start gap-4">
                          <div className="text-sm">
                            <span className="font-medium text-slate-900">{ev.source}</span>
                            <span className="text-slate-300 mx-2">/</span>
                            <span className="text-slate-500">{ev.title}</span>
                          </div>
                          <span className={`shrink-0 px-2 py-0.5 rounded text-[11px] font-semibold border uppercase tracking-wide ${getLabelColor(ev.label)}`}>
                            {ev.label}
                          </span>
                        </div>
                        <p className="text-slate-700 leading-relaxed border-l-2 border-slate-200 pl-4">{ev.snippet}</p>
                        <p className="text-sm text-slate-600">
                          <span className="font-medium text-slate-900">Reasoning: </span>
                          {ev.reason}
                        </p>
                      </article>
                    ))}
                  </div>
                )}
              </div>

              {result.irrelevant_evidence.length > 0 && (
                <details className="group bg-white rounded-lg border border-slate-200">
                  <summary className="px-5 py-3 text-sm text-slate-600 cursor-pointer select-none hover:text-slate-900 flex items-center justify-between">
                    <span>Passages judged not relevant ({result.irrelevant_evidence.length})</span>
                    <svg className="w-4 h-4 transition-transform group-open:rotate-180" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                    </svg>
                  </summary>
                  <div className="px-5 pb-4 border-t border-slate-200 divide-y divide-slate-100">
                    {result.irrelevant_evidence.map((ev, i) => (
                      <div key={i} className="py-3 text-sm">
                        <div className="font-medium text-slate-700">{ev.source} / {ev.title}</div>
                        <p className="text-slate-500 truncate">{ev.snippet}</p>
                        <p className="text-slate-400">{ev.reason}</p>
                      </div>
                    ))}
                  </div>
                </details>
              )}
            </section>
          )}

          {/* Knowledge base */}
          <section>
            {sectionTitle(`Knowledge base (${KNOWLEDGE_BASE.length} articles)`)}
            <div className="bg-white rounded-lg border border-slate-200 overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-[#134E4A] bg-teal-50 border-b border-teal-100">
                    <th className="px-4 py-2.5 font-medium">Company</th>
                    <th className="px-4 py-2.5 font-medium">Publication</th>
                    <th className="px-4 py-2.5 font-medium">Headline</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 [&>tr:nth-child(even)]:bg-slate-50/70">
                  {KNOWLEDGE_BASE.map((a) => (
                    <tr key={a.title}>
                      <td className="px-4 py-2.5 text-slate-900 whitespace-nowrap">{a.company}</td>
                      <td className="px-4 py-2.5 text-slate-600 whitespace-nowrap">{a.source}</td>
                      <td className="px-4 py-2.5 text-slate-600">{a.title}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-xs text-slate-500">
              Claims about anything outside these articles return Insufficient Evidence by design.
            </p>
          </section>
        </div>

        {/* Side column */}
        <aside className="space-y-8">
          <section>
            {sectionTitle('How it works', 'how-it-works')}
            <ol className="bg-white rounded-lg border border-slate-200 border-l-[3px] border-l-teal-700 divide-y divide-slate-100">
              {STEPS.map((step, i) => (
                <li key={step.name} className="p-4 flex gap-3">
                  <span className="shrink-0 h-6 w-6 rounded-full bg-teal-700 text-white text-xs font-semibold flex items-center justify-center">{i + 1}</span>
                  <div>
                    <p className="text-sm font-medium text-[#134E4A]">{step.name}</p>
                    <p className="text-sm text-slate-600 mt-0.5 leading-relaxed">{step.text}</p>
                  </div>
                </li>
              ))}
            </ol>
          </section>

          <section>
            {sectionTitle('Reading the verdict')}
            <div className="bg-white rounded-lg border border-slate-200 border-l-[3px] border-l-teal-700 p-4 space-y-3">
              {VERDICTS.map((v) => (
                <div key={v.label} className="flex gap-3">
                  <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${v.dot}`} />
                  <div className="text-sm">
                    <span className="font-medium text-slate-900">{v.label}</span>
                    <span className="text-slate-600"> {v.text}</span>
                  </div>
                </div>
              ))}
              <p className="text-xs text-slate-500 pt-3 border-t border-slate-100 leading-relaxed">
                Confidence is 25 points per agreeing passage plus 25, capped at 100. Disputed claims score 50.
              </p>
            </div>
          </section>
        </aside>
      </main>

      <footer className="bg-[#134E4A]">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 py-5 flex flex-col sm:flex-row gap-2 sm:items-center sm:justify-between text-xs text-slate-300">
          <span>Built by Akanksh Singh</span>
          <span className="font-mono">FastAPI · ChromaDB · Sentence-Transformers · React · Render + Vercel</span>
          <a href={REPO_URL} target="_blank" rel="noreferrer" className="text-white hover:underline">Source on GitHub</a>
        </div>
      </footer>
    </div>
  );
}

export default App;
