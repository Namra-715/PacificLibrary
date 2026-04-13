import { useState } from 'react'
import Search from './Search'
import Demo from './Demo'
import Dashboard from './Dashboard'
import ManageLibraryModal from './ManageLibraryModal'

const TABS = [
  { id: 'search', label: 'Search' },
  { id: 'demo', label: 'Ask AI' },
  { id: 'dashboard', label: 'Dashboard' },
]

export default function App() {
  const [tab, setTab] = useState('search')
  const [clearing, setClearing] = useState(false)
  const [clearMsg, setClearMsg] = useState(null)
  const [showManageLibrary, setShowManageLibrary] = useState(false)

  async function handleClearCache() {
    setClearing(true)
    setClearMsg(null)
    try {
      const res = await fetch('/cache/clear', { method: 'POST' })
      if (res.ok) {
        setClearMsg('cleared')
      } else {
        setClearMsg('error')
      }
    } catch {
      setClearMsg('error')
    } finally {
      setClearing(false)
      setTimeout(() => setClearMsg(null), 2000)
    }
  }

  return (
    <div className="min-h-screen bg-gray-950 text-gray-100">
      {/* Header */}
      <header className="border-b border-gray-800 px-6 py-4 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <span className="text-blue-400 text-xl font-bold tracking-tight">Pacific Library</span>
          <span className="text-gray-600 text-sm">personal knowledge library</span>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={() => setShowManageLibrary(true)}
            className="px-3 py-1.5 rounded text-xs font-mono border border-gray-700 text-gray-500 hover:text-gray-300 hover:border-gray-600 transition-colors"
          >
            manage library
          </button>
          <button
            onClick={handleClearCache}
            disabled={clearing}
            className={`px-3 py-1.5 rounded text-xs font-mono border transition-colors ${
              clearMsg === 'cleared'
                ? 'border-green-700/50 text-green-400 bg-green-900/20'
                : clearMsg === 'error'
                ? 'border-red-700/50 text-red-400 bg-red-900/20'
                : 'border-gray-700 text-gray-500 hover:text-gray-300 hover:border-gray-600'
            }`}
          >
            {clearing ? 'clearing…' : clearMsg === 'cleared' ? 'cache cleared' : clearMsg === 'error' ? 'error' : 'clear cache'}
          </button>
          <nav className="flex gap-1">
            {TABS.map(t => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`px-4 py-1.5 rounded text-sm font-medium transition-colors ${
                  tab === t.id
                    ? 'bg-blue-600 text-white'
                    : 'text-gray-400 hover:text-gray-200 hover:bg-gray-800'
                }`}
              >
                {t.label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      {/* Content */}
      <main className="px-6 py-8 max-w-6xl mx-auto">
        {tab === 'search' && <Search />}
        {tab === 'demo' && <Demo />}
        {tab === 'dashboard' && <Dashboard />}
      </main>

      {showManageLibrary && (
        <ManageLibraryModal onClose={() => setShowManageLibrary(false)} />
      )}
    </div>
  )
}
