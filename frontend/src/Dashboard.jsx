import { useState, useEffect } from 'react'

function Bar({ value, max, color = 'bg-blue-500' }) {
  const pct = max > 0 ? Math.min(100, Math.round((value / max) * 100)) : 0
  return (
    <div className="flex items-center gap-3">
      <div className="flex-1 h-2 bg-gray-800 rounded-full overflow-hidden">
        <div className={`h-full ${color} rounded-full transition-all`} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs font-mono text-gray-400 w-8 text-right">{value}</span>
    </div>
  )
}

function Section({ title, children }) {
  return (
    <div className="mb-8">
      <h2 className="text-xs uppercase tracking-widest text-gray-600 mb-3 border-b border-gray-800 pb-2">
        {title}
      </h2>
      {children}
    </div>
  )
}

function CacheHitBadge({ hit }) {
  if (hit) return <span className="text-green-400 text-xs font-mono">HIT</span>
  return <span className="text-orange-400 text-xs font-mono">MISS</span>
}

export default function Dashboard() {
  const [data, setData] = useState(null)
  const [metrics, setMetrics] = useState(null)
  const [lastRefresh, setLastRefresh] = useState(null)
  const [resetting, setResetting] = useState(false)
  const [confirmReset, setConfirmReset] = useState(false)

  async function refresh() {
    try {
      const [dashRes, metricsRes] = await Promise.all([
        fetch('/dashboard'),
        fetch('/metrics'),
      ])
      const [dash, met] = await Promise.all([dashRes.json(), metricsRes.json()])
      setData(dash)
      setMetrics(met)
      setLastRefresh(new Date())
    } catch (e) {
      console.error('Dashboard refresh failed:', e)
    }
  }

  async function handleReset() {
    if (!confirmReset) { setConfirmReset(true); return }
    setResetting(true)
    setConfirmReset(false)
    try {
      await fetch('/dashboard/reset', { method: 'POST' })
      await refresh()
    } catch {}
    setResetting(false)
  }

  useEffect(() => {
    refresh()
    const id = setInterval(refresh, 10000)
    return () => clearInterval(id)
  }, [])

  if (!data || !metrics) {
    return (
      <div className="flex items-center justify-center h-64 text-gray-500 text-sm">
        Loading dashboard...
      </div>
    )
  }

  const { summary, recent_queries, document_access_counts, tool_stats, cache_stats } = data
  const { retrieval_latency, cache_performance } = metrics
  const maxDocAccess = Math.max(...(document_access_counts?.map(d => d.access_count) || [1]), 1)
  const maxCacheHits = Math.max(...(cache_stats?.top_cached?.map(c => c.hits) || [1]), 1)

  return (
    <div className="max-w-4xl">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-lg font-semibold text-gray-200">Dashboard</h1>
        <div className="flex items-center gap-3">
          <span className="text-xs text-gray-600">
            {lastRefresh ? `refreshed ${lastRefresh.toLocaleTimeString()}` : ''} · auto-refreshes every 10s
          </span>
          <button
            onClick={handleReset}
            disabled={resetting}
            onBlur={() => setConfirmReset(false)}
            className={`px-3 py-1.5 rounded text-xs font-mono border transition-colors ${
              confirmReset
                ? 'border-red-700/50 text-red-400 bg-red-900/20'
                : 'border-gray-700 text-gray-500 hover:text-gray-300 hover:border-gray-600'
            }`}
          >
            {resetting ? 'resetting…' : confirmReset ? 'sure?' : 'reset'}
          </button>
        </div>
      </div>

      {/* Summary cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-8">
        {[
          { label: 'queries today', value: summary.total_queries_today, color: 'text-blue-400' },
          { label: 'tools connected', value: summary.tools_connected?.length, color: 'text-purple-400' },
          { label: 'docs accessed', value: summary.documents_accessed_today, color: 'text-cyan-400' },
          { label: 'cache hit rate', value: `${Math.round((summary.cache_hit_rate_today || 0) * 100)}%`, color: 'text-green-400' },
        ].map(card => (
          <div key={card.label} className="bg-gray-900 border border-gray-800 rounded-xl p-4">
            <div className={`text-2xl font-bold font-mono ${card.color}`}>{card.value ?? 0}</div>
            <div className="text-xs text-gray-500 mt-1">{card.label}</div>
          </div>
        ))}
      </div>

      {/* Retrieval speed */}
      <Section title="Retrieval Speed">
        <div className="space-y-3">
          {(() => {
            const maxMs = Math.max(summary.avg_retrieval_ms_cached || 0, summary.avg_retrieval_ms_uncached || 0, 1)
            const cachedPct = Math.round(((summary.avg_retrieval_ms_cached || 0) / maxMs) * 100)
            const uncachedPct = Math.round(((summary.avg_retrieval_ms_uncached || 0) / maxMs) * 100)
            return <>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <span className="text-xs text-gray-400 w-28">Cache hit</span>
              <div className="w-48 h-2 bg-gray-800 rounded-full overflow-hidden">
                <div className="h-full bg-green-500 rounded-full" style={{ width: `${cachedPct}%` }} />
              </div>
              <span className="text-xs font-mono text-green-400">{summary.avg_retrieval_ms_cached}ms avg</span>
            </div>
            <span className="text-xs text-gray-600">
              ({Math.round((summary.cache_hit_rate_today || 0) * 100)}% of queries)
            </span>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-xs text-gray-400 w-28">Cache miss</span>
            <div className="w-48 h-2 bg-gray-800 rounded-full overflow-hidden">
              <div className="h-full bg-orange-500 rounded-full" style={{ width: `${uncachedPct}%` }} />
            </div>
            <span className="text-xs font-mono text-orange-400">{summary.avg_retrieval_ms_uncached}ms avg</span>
          </div>
            </>
          })()}
          {retrieval_latency.speedup_factor > 0 && (
            <div className="text-sm text-gray-400 mt-2">
              <span className="text-green-400 font-bold">{retrieval_latency.speedup_factor}x</span> faster when cached
            </div>
          )}
        </div>
      </Section>


      {/* Cache performance */}
      <Section title="Cache Performance">
        <div className="flex items-center gap-6 mb-4">
          <div>
            <div className="text-xl font-bold text-blue-400 font-mono">
              {Math.round((cache_performance.hit_rate || 0) * 100)}%
            </div>
            <div className="text-xs text-gray-500">hit rate</div>
          </div>
          <div>
            <div className="text-xl font-bold text-green-400 font-mono">{cache_performance.hits_today}</div>
            <div className="text-xs text-gray-500">hits today</div>
          </div>
          <div>
            <div className="text-xl font-bold text-orange-400 font-mono">{cache_performance.misses_today}</div>
            <div className="text-xs text-gray-500">misses today</div>
          </div>
          <div>
            <div className="text-xl font-bold text-purple-400 font-mono">{cache_performance.api_calls_saved}</div>
            <div className="text-xs text-gray-500">API calls saved</div>
          </div>
        </div>

        {/* Hit rate bar */}
        <div className="mb-4">
          <div className="flex justify-between text-xs text-gray-600 mb-1">
            <span>hit rate</span>
            <span>{Math.round((cache_performance.hit_rate || 0) * 100)}%</span>
          </div>
          <div className="h-2 bg-gray-800 rounded-full overflow-hidden">
            <div
              className="h-full bg-blue-500 rounded-full"
              style={{ width: `${Math.round((cache_performance.hit_rate || 0) * 100)}%` }}
            />
          </div>
        </div>

        {/* Top cached queries */}
        {cache_stats?.top_cached?.length > 0 && (
          <div>
            <div className="text-xs text-gray-600 mb-2">Top cached queries</div>
            <div className="space-y-2">
              {cache_stats.top_cached.map((q, i) => (
                <div key={i}>
                  <div className="flex justify-between text-xs text-gray-400 mb-1">
                    <span className="truncate max-w-xs">{q.query}</span>
                    <span className="font-mono ml-2 shrink-0">{q.hits} hits</span>
                  </div>
                  <Bar value={q.hits} max={maxCacheHits} color="bg-blue-600" />
                </div>
              ))}
            </div>
          </div>
        )}
      </Section>

      {/* Live access feed */}
      <Section title="Live Access Feed">
        {recent_queries?.length > 0 ? (
          <div className="space-y-2">
            {recent_queries.slice(0, 20).map((row, i) => (
              <div key={i} className="bg-gray-900/50 border border-gray-800 rounded-lg px-4 py-2.5 text-xs">
                <div className="flex items-center gap-3 flex-wrap">
                  <span className="text-gray-600 font-mono shrink-0">
                    {new Date(row.timestamp).toLocaleTimeString()}
                  </span>
                  <span className="text-blue-400 font-semibold shrink-0">{row.client_name}</span>
                  <span className={`shrink-0 ${row.role === 'admin' ? 'text-amber-400' : 'text-gray-400'}`}>
                    {row.role.toUpperCase()}
                  </span>
                  <span className="text-gray-300 truncate max-w-xs">"{row.query}"</span>
                  <span className="text-gray-600 shrink-0">{row.chunks_returned} chunks</span>
                  <span className="shrink-0"><CacheHitBadge hit={row.cache_hit} /></span>
                  {row.retrieval_ms != null && (
                    <span className="text-gray-600 font-mono shrink-0">{row.retrieval_ms}ms</span>
                  )}
                </div>
                {row.documents_accessed && (() => {
                  try {
                    const docs = JSON.parse(row.documents_accessed)
                    if (docs.length > 0) return (
                      <div className="mt-1 text-gray-600 pl-0">
                        {docs.join(', ')}
                      </div>
                    )
                  } catch {}
                  return null
                })()}
              </div>
            ))}
          </div>
        ) : (
          <div className="text-gray-600 text-sm">No queries yet — run a search or demo query to see activity here.</div>
        )}
      </Section>

      {/* Documents accessed */}
      {document_access_counts?.length > 0 && (
        <Section title="Documents Accessed">
          <div className="space-y-3">
            {document_access_counts.map((doc, i) => (
              <div key={i}>
                <div className="flex justify-between text-xs text-gray-400 mb-1">
                  <span>{doc.filename}</span>
                  <span className="font-mono">{doc.access_count} accesses</span>
                </div>
                <Bar value={doc.access_count} max={maxDocAccess} color="bg-cyan-600" />
              </div>
            ))}
          </div>
        </Section>
      )}

      {/* Tools connected */}
      <Section title="Tools Connected">
        {tool_stats?.length > 0 ? (
          <div className="space-y-2">
            {tool_stats.map((tool, i) => (
              <div key={i} className="flex items-center justify-between text-xs bg-gray-900/50 border border-gray-800 rounded-lg px-4 py-2.5">
                <div className="flex items-center gap-3">
                  <span className="text-gray-300 font-semibold">{tool.client_name}</span>
                  <span className={tool.role === 'admin' ? 'text-amber-400' : 'text-gray-500'}>
                    {tool.role.toUpperCase()}
                  </span>
                </div>
                <div className="flex items-center gap-4 text-gray-500">
                  <span>{tool.query_count} queries</span>
                  <span>last: {new Date(tool.last_seen).toLocaleTimeString()}</span>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-gray-600 text-sm">No tools connected yet.</div>
        )}
      </Section>

    </div>
  )
}
