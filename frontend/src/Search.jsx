import { useState } from 'react'

const K_OPTIONS = [3, 5, 10]

function PermBadge({ permission }) {
  if (permission === 'private') {
    return (
      <span className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded bg-amber-900/40 text-amber-400 border border-amber-700/40">
        private
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded bg-blue-900/40 text-blue-400 border border-blue-700/40">
      public
    </span>
  )
}

function ChunkCard({ chunk, rank }) {
  const [expanded, setExpanded] = useState(false)
  const preview = chunk.text.length > 160 ? chunk.text.slice(0, 160) + '…' : chunk.text
  const hasMore = chunk.text.length > 160

  return (
    <div className="bg-gray-900 border border-gray-800 rounded-lg p-4">
      <div className="flex items-start justify-between gap-3 mb-2">
        <div className="flex items-center gap-2">
          <span className="text-gray-500 text-sm font-mono">{rank}</span>
          <span className="text-gray-300 text-sm font-semibold">{chunk.filename}</span>
          <PermBadge permission={chunk.permission} />
          {chunk.from_chunk_cache && (
            <span className="text-xs px-1.5 py-px rounded bg-blue-900/40 border border-blue-700/40 text-blue-400 font-mono">cached</span>
          )}
        </div>
        <div className="flex items-center gap-3 text-xs text-gray-500 shrink-0">
          <span>similarity: <span className="text-green-400 font-mono">{chunk.similarity?.toFixed(3)}</span></span>
          <span>~{chunk.token_estimate} tokens</span>
        </div>
      </div>
      <p className="text-gray-400 text-sm leading-relaxed">
        {expanded ? chunk.text : preview}
      </p>
      {hasMore && (
        <button
          onClick={() => setExpanded(e => !e)}
          className="mt-2 text-xs text-blue-400 hover:text-blue-300"
        >
          {expanded ? 'show less' : 'show full chunk'}
        </button>
      )}
    </div>
  )
}

export default function Search() {
  const [role, setRole] = useState('public')
  const [k, setK] = useState(5)
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)

  async function handleSearch(e) {
    e?.preventDefault()
    if (!query.trim()) return
    setLoading(true)
    setError(null)
    try {
      const params = new URLSearchParams({ query, role, k })
      const res = await fetch(`/search?${params}`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const data = await res.json()
      setResult(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  // Re-run search when role changes (if there's already a result)
  function handleRoleChange(newRole) {
    setRole(newRole)
    if (result && query.trim()) {
      setLoading(true)
      setError(null)
      const params = new URLSearchParams({ query, role: newRole, k })
      fetch(`/search?${params}`)
        .then(r => r.json())
        .then(data => setResult(data))
        .catch(err => setError(err.message))
        .finally(() => setLoading(false))
    }
  }

  const totalTokens = result?.chunks?.reduce((sum, c) => sum + (c.token_estimate || 0), 0) || 0

  return (
    <div className="max-w-3xl">
      <h1 className="text-lg font-semibold text-gray-200 mb-1">Search Library</h1>
      <p className="text-sm text-gray-500 mb-6">
        See exactly the chunks that would be sent to an LLM for your query.
      </p>

      {/* Controls */}
      <div className="flex items-center gap-3 mb-4">
        <div className="flex gap-1">
          {['public', 'admin'].map(r => (
            <button
              key={r}
              onClick={() => handleRoleChange(r)}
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
        <div className="flex items-center gap-2 text-sm text-gray-400">
          <span>Results:</span>
          <select
            value={k}
            onChange={e => setK(Number(e.target.value))}
            className="bg-gray-800 border border-gray-700 rounded px-2 py-1 text-gray-300 text-sm"
          >
            {K_OPTIONS.map(n => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>
        </div>
      </div>

      {/* Search bar */}
      <form onSubmit={handleSearch} className="flex gap-2 mb-4">
        <input
          type="text"
          value={query}
          onChange={e => setQuery(e.target.value)}
          placeholder="search your library..."
          className="flex-1 bg-gray-900 border border-gray-700 rounded-lg px-4 py-2.5 text-gray-200 placeholder-gray-600 focus:outline-none focus:border-blue-500 text-sm"
        />
        <button
          type="submit"
          disabled={loading || !query.trim()}
          className="px-5 py-2.5 bg-blue-600 hover:bg-blue-500 disabled:bg-gray-700 disabled:text-gray-500 text-white rounded-lg text-sm font-medium transition-colors"
        >
          {loading ? '...' : 'Search'}
        </button>
      </form>

      {/* Error */}
      {error && (
        <div className="bg-red-900/30 border border-red-700/40 rounded-lg px-4 py-3 text-red-400 text-sm mb-4">
          {error}
        </div>
      )}

      {/* Cache / timing badge */}
      {result && (
        <div className="flex items-center gap-3 text-xs text-gray-500 mb-5 font-mono">
          {result.cache_hit ? (
            <span className="text-green-400">
              cache: HIT
              <span className="text-green-600 ml-1">
                ({result.cache_hit_type === 'exact' ? 'exact match' : 'semantic match'})
              </span>
            </span>
          ) : (
            <span className="text-orange-400">cache: MISS</span>
          )}
          {!result.cache_hit && result.chunk_cache_hits > 0 && (
            <span className="text-blue-400">
              {result.chunk_cache_hits}/{result.chunks_returned} from chunk cache
            </span>
          )}
          <span>retrieved in {result.retrieval_ms}ms</span>
          <span>{result.total_chunks_available} chunks total</span>
        </div>
      )}

      {/* Results */}
      {result && result.chunks?.length > 0 && (
        <>
          <div className="text-xs text-gray-600 mb-3 uppercase tracking-wider">
            {result.chunks.length} results
          </div>
          <div className="flex flex-col gap-3">
            {result.chunks.map((chunk, i) => (
              <ChunkCard key={chunk.id || i} chunk={chunk} rank={i + 1} />
            ))}
          </div>
          <div className="mt-4 pt-4 border-t border-gray-800 text-sm text-gray-500">
            Total tokens in these chunks:{' '}
            <span className="text-gray-300 font-mono">{totalTokens}</span>
            {' '}— this is what would go into an LLM prompt
          </div>
        </>
      )}

      {result && result.chunks?.length === 0 && (
        <div className="text-gray-500 text-sm">No results found.</div>
      )}
    </div>
  )
}
