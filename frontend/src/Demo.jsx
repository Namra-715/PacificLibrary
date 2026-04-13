import { useState } from 'react'
import AgenticPane from './AgenticPane'

export default function Demo() {
  const [role, setRole] = useState('admin')
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(false)
  const [extending, setExtending] = useState(false)
  const [result, setResult] = useState(null)
  const [extensions, setExtensions] = useState([])
  const [totalInputTokens, setTotalInputTokens] = useState(0)
  const [allRetrievedIds, setAllRetrievedIds] = useState([])
  const [currentAnswer, setCurrentAnswer] = useState(null)
  const [error, setError] = useState(null)

  async function handleAsk(e) {
    e?.preventDefault()
    if (!query.trim()) return

    setError(null)
    setResult(null)
    setExtensions([])
    setAllRetrievedIds([])
    setTotalInputTokens(0)
    setCurrentAnswer(null)
    setLoading(true)

    try {
      const res = await fetch('/query/agentic', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query, role }),
      })
      if (!res.ok) throw new Error('Request failed')
      const data = await res.json()
      setResult(data)
      setCurrentAnswer(data.answer)
      setTotalInputTokens(data.total_input_tokens || 0)
      setAllRetrievedIds(data.retrieved_chunk_ids || [])
    } catch {
      setError('Query failed. Check that the backend is running.')
    } finally {
      setLoading(false)
    }
  }

  async function handleExtend() {
    setExtending(true)
    setError(null)

    try {
      const res = await fetch('/query/agentic/extend', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query, role, previous_chunk_ids: allRetrievedIds }),
      })
      if (!res.ok) throw new Error('Request failed')
      const data = await res.json()

      setCurrentAnswer(data.answer)
      setTotalInputTokens(prev => prev + data.input_tokens)
      setAllRetrievedIds(prev => [...prev, ...(data.new_chunks?.map(c => c.id) || [])])
      setExtensions(prev => [...prev, data])
    } catch {
      setError('Failed to extend context.')
    } finally {
      setExtending(false)
    }
  }

  const naiveEquivalent = result?.naive_token_equivalent || 0
  const tokensSaved = naiveEquivalent > 0 ? naiveEquivalent - totalInputTokens : null
  const tokensSavedPct = naiveEquivalent > 0 && tokensSaved !== null
    ? Math.round((tokensSaved / naiveEquivalent) * 100)
    : null

  const totalChunksAvailable = result?.total_chunks_available || 0
  const canExtend = result && !loading && !extending && allRetrievedIds.length < totalChunksAvailable

  // Build a combined result for AgenticPane: updated answer + extension rounds appended
  const combinedResult = result ? {
    ...result,
    answer: currentAnswer,
    total_input_tokens: totalInputTokens,
    rounds: [
      ...(result.rounds || []),
      ...extensions.map((ext, i) => ({
        round_number: (result.rounds?.length || 0) + i + 1,
        chunks: ext.new_chunks || [],
        chunk_cache_hits: 0,
        decision: null,
        input_tokens: ext.input_tokens,
        output_tokens: ext.output_tokens,
        is_extension: true,
      })),
    ],
  } : null

  return (
    <div>
      <h1 className="text-lg font-semibold text-gray-200 mb-1">Agentic Retrieval</h1>
      <p className="text-sm text-gray-500 mb-6">
        Saves context tokens by fetching only the chunks needed to answer. Add more context if the answer feels incomplete.
      </p>

      {/* Controls */}
      <div className="flex flex-col sm:flex-row gap-3 mb-6">
        <div className="flex gap-1">
          {['public', 'admin'].map(r => (
            <button
              key={r}
              onClick={() => setRole(r)}
              className={`px-3 py-1.5 text-sm rounded border transition-colors ${
                role === r
                  ? r === 'admin'
                    ? 'bg-amber-700/30 border-amber-600/50 text-amber-300'
                    : 'bg-blue-700/30 border-blue-600/50 text-blue-300'
                  : 'border-gray-700 text-gray-500 hover:text-gray-300'
              }`}
            >
              {r === 'public' ? 'Public' : 'Admin'}
            </button>
          ))}
        </div>

        <form onSubmit={handleAsk} className="flex flex-1 gap-2">
          <input
            type="text"
            value={query}
            onChange={e => setQuery(e.target.value)}
            placeholder="Ask anything about your library..."
            className="flex-1 bg-gray-900 border border-gray-700 rounded-lg px-4 py-2 text-gray-200 placeholder-gray-600 focus:outline-none focus:border-blue-500 text-sm"
          />
          <button
            type="submit"
            disabled={loading || extending || !query.trim()}
            className="px-5 py-2 bg-blue-600 hover:bg-blue-500 disabled:bg-gray-700 disabled:text-gray-500 text-white rounded-lg text-sm font-medium transition-colors whitespace-nowrap"
          >
            {loading ? 'Thinking...' : 'Ask'}
          </button>
          {(canExtend || extending) && (
            <button
              type="button"
              onClick={handleExtend}
              disabled={extending}
              className="px-4 py-2 bg-gray-800 hover:bg-gray-700 border border-gray-600 hover:border-gray-500 disabled:opacity-50 text-gray-300 rounded-lg text-sm font-medium transition-colors whitespace-nowrap"
            >
              {extending ? 'Fetching…' : '+ Add more context'}
            </button>
          )}
        </form>
      </div>

      {error && (
        <div className="bg-red-900/30 border border-red-700/40 rounded-lg px-4 py-3 text-red-400 text-sm mb-4">
          {error}
        </div>
      )}

      {/* Result pane */}
      {(result || loading) && (
        <div className="bg-gray-900/50 border border-gray-800 rounded-xl p-5 mb-4">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-green-400">Answer</h2>
              {result?.cache_hit && (
                <span className="text-xs px-1.5 py-0.5 rounded bg-green-900/40 border border-green-700/40 text-green-400 font-mono">
                  cache HIT
                </span>
              )}
            </div>
            {result && (
              <span className="text-xs text-gray-600 font-mono">
                {totalInputTokens.toLocaleString()} tokens · {allRetrievedIds.length} chunks retrieved
              </span>
            )}
          </div>
          <AgenticPane result={combinedResult} loading={loading} />
        </div>
      )}

      {/* Tokens saved */}
      {tokensSavedPct !== null && (
        <div className="bg-gray-900 border border-gray-800 rounded-xl px-6 py-4 flex flex-wrap gap-6 justify-center text-center">
          <div>
            <div className="text-2xl font-bold text-green-400">{tokensSavedPct}% less</div>
            <div className="text-xs text-gray-500 mt-0.5">tokens used</div>
          </div>
          <div>
            <div className="text-2xl font-bold text-gray-300">
              {tokensSaved?.toLocaleString()} saved
            </div>
            <div className="text-xs text-gray-500 mt-0.5">
              {naiveEquivalent.toLocaleString()} full context vs {totalInputTokens.toLocaleString()} used
            </div>
          </div>
          {result?.cache_hit && (
            <div>
              <div className="text-2xl font-bold text-green-400">0</div>
              <div className="text-xs text-gray-500 mt-0.5">LLM calls skipped</div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
