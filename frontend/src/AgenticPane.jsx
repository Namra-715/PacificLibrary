export default function AgenticPane({ result, loading }) {
  if (loading) {
    return (
      <div className="flex flex-col h-full items-center justify-center gap-3 text-gray-500">
        <div className="w-6 h-6 border-2 border-gray-600 border-t-green-400 rounded-full animate-spin" />
        <span className="text-sm">Running agentic retrieval...</span>
      </div>
    )
  }

  if (!result) {
    return (
      <div className="text-gray-600 text-sm text-center mt-12">
        Enter a query to see the agentic retrieval result
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-4 h-full overflow-y-auto">
      {/* Metrics bar */}
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs font-mono">
        <span className="text-green-400">{result.total_input_tokens?.toLocaleString()} tokens</span>
        {result.cache_hit
          ? <span className="text-green-400">served from cache</span>
          : <span className="text-gray-500">{result.rounds?.length} rounds</span>
        }
        <span className="text-gray-500">{result.total_ms}ms total</span>
        {!result.cache_hit && (
          <span className="text-gray-600">({result.retrieval_ms}ms retrieval + {result.llm_ms}ms LLM)</span>
        )}
        {!result.cache_hit && result.chunk_cache_hits > 0 && (
          <span className="text-blue-400">{result.chunk_cache_hits} chunk{result.chunk_cache_hits !== 1 ? 's' : ''} from chunk cache</span>
        )}
      </div>

      {/* Answer */}
      <div className="bg-gray-900 border border-gray-800 rounded-lg p-4">
        <p className="text-gray-300 text-sm leading-relaxed whitespace-pre-wrap">{result.answer}</p>
      </div>

      {/* Cache hit banner */}
      {result.cache_hit && (
        <div className="flex items-center gap-3 px-4 py-3 rounded-lg bg-green-900/20 border border-green-700/30 text-sm">
          <span className="text-green-400 text-base">cache HIT</span>
          <span className="text-gray-400">
            Result served instantly from cache — no retrieval or LLM call needed.
          </span>
        </div>
      )}

      {/* Rounds */}
      {!result.cache_hit && result.rounds?.map((round, i) => (
        <div key={i}>
          <div className="flex items-center gap-3 text-xs text-gray-600 uppercase tracking-wider mb-2">
            <span>{round.is_extension ? 'Extended' : 'Round'} {round.round_number}</span>
            {round.chunk_cache_hits > 0 && (
              <span className="normal-case text-blue-400 font-mono">
                {round.chunk_cache_hits}/{round.chunks?.length} from chunk cache
              </span>
            )}
            {round.is_extension && (
              <span className="normal-case text-purple-400 font-mono">user requested</span>
            )}
          </div>
          <div className="flex flex-col gap-1 mb-2">
            {round.chunks?.map((chunk, j) => (
              <div key={j} className="bg-gray-900/50 border border-gray-800 rounded px-3 py-2">
                <div className="flex items-center justify-between mb-1">
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-gray-400 font-semibold">{chunk.filename}</span>
                    {chunk.from_chunk_cache && (
                      <span className="text-xs px-1 py-px rounded bg-blue-900/40 border border-blue-700/40 text-blue-400 font-mono">cached</span>
                    )}
                  </div>
                  <span className="text-xs text-green-400 font-mono">[{chunk.similarity?.toFixed(3)}]</span>
                </div>
                <p className="text-xs text-gray-500 leading-relaxed line-clamp-2">{chunk.text}</p>
              </div>
            ))}
          </div>
          {/* Decision — only for automatic rounds, not user-triggered extensions */}
          {!round.is_extension && (
            <div className={`flex items-start gap-2 text-xs px-3 py-2 rounded border ${
              round.decision?.sufficient
                ? 'bg-green-900/20 border-green-700/40 text-green-400'
                : 'bg-orange-900/20 border-orange-700/40 text-orange-400'
            }`}>
              <span>{round.decision?.sufficient ? 'sufficient' : 'need more'}</span>
              {round.decision?.missing && (
                <span className="text-gray-500">— {round.decision.missing}</span>
              )}
              {round.decision?.sufficient && <span className="ml-auto">done</span>}
            </div>
          )}
        </div>
      ))}

      {/* Summary */}
      {!result.cache_hit && result.rounds && (
        <div className="text-xs text-gray-500 border-t border-gray-800 pt-3">
          {result.rounds.reduce((sum, r) => sum + (r.chunks?.length || 0), 0)} chunks retrieved
          {' · '}{result.total_input_tokens?.toLocaleString()} total tokens
        </div>
      )}
    </div>
  )
}
