import { useState, useRef, useCallback, useEffect } from 'react'

const ACCEPTED = ['.txt', '.md', '.pdf', '.docx']
const ACCEPT_ATTR = ACCEPTED.join(',')

function TrashIcon() {
  return (
    <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="3 6 5 6 21 6" />
      <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
      <path d="M10 11v6M14 11v6" />
      <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" />
    </svg>
  )
}

export default function ManageLibraryModal({ onClose }) {
  const [files, setFiles] = useState([])
  const [loadingFiles, setLoadingFiles] = useState(true)

  // Preview
  const [selectedId, setSelectedId] = useState(null)
  const [preview, setPreview] = useState(null)
  const [previewLoading, setPreviewLoading] = useState(false)

  // Delete
  const [confirmDeleteId, setConfirmDeleteId] = useState(null)
  const [deleting, setDeleting] = useState(false)

  // Permission change
  const [togglingId, setTogglingId] = useState(null)

  // Upload
  const [dragging, setDragging] = useState(false)
  const [uploadPermission, setUploadPermission] = useState('public')
  const [uploadEntries, setUploadEntries] = useState([])
  const [uploading, setUploading] = useState(false)
  const inputRef = useRef(null)
  const entryIdRef = useRef(0)

  useEffect(() => { loadFiles() }, [])

  async function loadFiles() {
    setLoadingFiles(true)
    try {
      const res = await fetch('/library/files')
      const data = await res.json()
      setFiles(data.files || [])
    } catch {
      setFiles([])
    } finally {
      setLoadingFiles(false)
    }
  }

  // ── Preview ────────────────────────────────────────────────────────────────

  async function handleSelect(file) {
    setConfirmDeleteId(null)
    if (selectedId === file.id) {
      setSelectedId(null)
      setPreview(null)
      return
    }
    setSelectedId(file.id)
    setPreview(null)
    setPreviewLoading(true)
    try {
      const res = await fetch(`/library/preview?doc_id=${file.id}`)
      const data = await res.json()
      setPreview(data)
    } catch {
      setPreview({ filename: file.filename, text: 'Could not load file content.' })
    } finally {
      setPreviewLoading(false)
    }
  }

  function closePreview() {
    setSelectedId(null)
    setPreview(null)
  }

  // ── Permission toggle ──────────────────────────────────────────────────────

  async function handlePermissionToggle(e, file) {
    e.stopPropagation()
    setTogglingId(file.id)
    const newPerm = file.permission === 'public' ? 'private' : 'public'
    try {
      await fetch(`/library/file?doc_id=${file.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ permission: newPerm }),
      })
      await loadFiles()
    } catch {}
    setTogglingId(null)
  }

  // ── Delete ─────────────────────────────────────────────────────────────────

  async function handleDelete(e, fileId) {
    e.stopPropagation()
    if (confirmDeleteId !== fileId) {
      setConfirmDeleteId(fileId)
      return
    }
    setDeleting(true)
    try {
      await fetch(`/library/file?doc_id=${fileId}`, { method: 'DELETE' })
      if (selectedId === fileId) closePreview()
      await loadFiles()
    } catch {}
    setDeleting(false)
    setConfirmDeleteId(null)
  }

  // ── Upload ─────────────────────────────────────────────────────────────────

  function addUploadFiles(fileList) {
    const valid = Array.from(fileList).filter(f => {
      const ext = '.' + f.name.split('.').pop().toLowerCase()
      return ACCEPTED.includes(ext)
    })
    setUploadEntries(prev => [
      ...prev,
      ...valid.map(f => ({ id: ++entryIdRef.current, file: f, status: 'pending' })),
    ])
  }

  const onDrop = useCallback(e => {
    e.preventDefault()
    setDragging(false)
    addUploadFiles(e.dataTransfer.files)
  }, [])

  async function handleUpload() {
    const pending = uploadEntries.filter(e => e.status === 'pending')
    if (!pending.length) return
    setUploading(true)
    for (const entry of pending) {
      setUploadEntries(prev => prev.map(e => e.id === entry.id ? { ...e, status: 'uploading' } : e))
      try {
        const form = new FormData()
        form.append('file', entry.file)
        form.append('permission', uploadPermission)
        const res = await fetch('/upload', { method: 'POST', body: form })
        if (!res.ok) throw new Error()
        setUploadEntries(prev => prev.map(e => e.id === entry.id ? { ...e, status: 'done' } : e))
      } catch {
        setUploadEntries(prev => prev.map(e => e.id === entry.id ? { ...e, status: 'error' } : e))
      }
    }
    setUploading(false)
    await loadFiles()
    setTimeout(() => setUploadEntries([]), 1500)
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  const hasPreview = selectedId !== null
  const pendingCount = uploadEntries.filter(e => e.status === 'pending').length

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div
        className={`bg-gray-900 border border-gray-700 rounded-2xl shadow-2xl flex flex-col mx-auto transition-all duration-200 ${
          hasPreview ? 'w-full max-w-5xl' : 'w-full max-w-2xl'
        }`}
        style={{ height: '620px' }}
        onClick={() => setConfirmDeleteId(null)}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-gray-800 shrink-0">
          <h2 className="text-sm font-semibold text-gray-200">Manage Library</h2>
          <button onClick={onClose} className="text-gray-500 hover:text-gray-300 text-xl leading-none">×</button>
        </div>

        {/* Body */}
        <div className="flex flex-1 min-h-0">

          {/* Left panel */}
          <div className={`flex flex-col min-h-0 ${hasPreview ? 'w-2/5 border-r border-gray-800' : 'w-full'}`}>

            {/* Add files zone */}
            <div className="px-4 pt-3 pb-3 border-b border-gray-800 shrink-0">
              <div
                onDrop={onDrop}
                onDragOver={e => { e.preventDefault(); setDragging(true) }}
                onDragLeave={() => setDragging(false)}
                onClick={e => { e.stopPropagation(); inputRef.current?.click() }}
                className={`border border-dashed rounded-lg px-4 py-3 text-center cursor-pointer transition-colors ${
                  dragging ? 'border-blue-500 bg-blue-900/10' : 'border-gray-700 hover:border-gray-600 hover:bg-gray-800/20'
                }`}
              >
                <input ref={inputRef} type="file" multiple accept={ACCEPT_ATTR} className="hidden"
                  onChange={e => { addUploadFiles(e.target.files); e.target.value = '' }} />
                <p className="text-xs text-gray-500">
                  {dragging ? 'Drop to add' : `Drop files or click · ${ACCEPTED.join(', ')}`}
                </p>
              </div>

              {uploadEntries.length > 0 && (
                <div className="mt-2 flex flex-col gap-1.5">
                  <div className="flex items-center justify-between">
                    <div className="flex gap-1">
                      {['public', 'private'].map(p => (
                        <button key={p} onClick={e => { e.stopPropagation(); setUploadPermission(p) }}
                          className={`px-2 py-0.5 text-xs rounded border transition-colors ${
                            uploadPermission === p
                              ? p === 'private'
                                ? 'bg-amber-700/30 border-amber-600/50 text-amber-300'
                                : 'bg-blue-700/30 border-blue-600/50 text-blue-300'
                              : 'border-gray-700 text-gray-500 hover:text-gray-300'
                          }`}>{p}</button>
                      ))}
                    </div>
                    <button
                      onClick={e => { e.stopPropagation(); handleUpload() }}
                      disabled={uploading || pendingCount === 0}
                      className="px-3 py-1 bg-blue-600 hover:bg-blue-500 disabled:bg-gray-700 disabled:text-gray-500 text-white rounded text-xs font-medium transition-colors"
                    >
                      {uploading ? 'Uploading…' : `Upload ${pendingCount}`}
                    </button>
                  </div>
                  <div className="flex flex-col gap-1 max-h-20 overflow-y-auto">
                    {uploadEntries.map(e => (
                      <div key={e.id} className="flex items-center gap-2 px-2 py-1 bg-gray-800/50 rounded text-xs">
                        <span className="flex-1 text-gray-400 truncate">{e.file.name}</span>
                        {e.status === 'uploading' && (
                          <div className="w-3 h-3 border border-gray-600 border-t-blue-400 rounded-full animate-spin shrink-0" />
                        )}
                        {e.status === 'done' && <span className="text-green-400 shrink-0">✓</span>}
                        {e.status === 'error' && <span className="text-red-400 shrink-0">error</span>}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {/* File list */}
            <div className="flex-1 overflow-y-auto px-4 py-3">
              {loadingFiles ? (
                <div className="flex items-center justify-center h-full">
                  <div className="w-5 h-5 border-2 border-gray-700 border-t-gray-400 rounded-full animate-spin" />
                </div>
              ) : files.length === 0 ? (
                <p className="text-gray-600 text-sm text-center mt-8">No files ingested yet</p>
              ) : (
                <div className="flex flex-col gap-1">
                  {files.map(file => (
                    <div
                      key={file.id}
                      onClick={() => handleSelect(file)}
                      className={`flex items-center gap-2 px-3 py-2 rounded-lg cursor-pointer transition-colors group ${
                        selectedId === file.id
                          ? 'bg-blue-900/25 border border-blue-700/40'
                          : 'hover:bg-gray-800/50 border border-transparent'
                      }`}
                    >
                      {/* Filename */}
                      <span className="flex-1 text-sm text-gray-300 truncate">{file.filename}</span>

                      {/* Permission toggle */}
                      <div
                        onClick={e => e.stopPropagation()}
                        className={`shrink-0 flex rounded border overflow-hidden transition-opacity ${
                          togglingId === file.id ? 'opacity-40 pointer-events-none' : ''
                        } border-gray-700`}
                      >
                        {['public', 'private'].map(p => (
                          <button
                            key={p}
                            onClick={e => { e.stopPropagation(); if (file.permission !== p) handlePermissionToggle(e, file) }}
                            disabled={togglingId === file.id}
                            className={`px-2 py-0.5 text-xs transition-colors ${
                              file.permission === p
                                ? p === 'private'
                                  ? 'bg-amber-700/40 text-amber-300'
                                  : 'bg-blue-700/40 text-blue-300'
                                : 'text-gray-600 hover:text-gray-300 hover:bg-gray-700/50'
                            }`}
                          >
                            {p}
                          </button>
                        ))}
                      </div>

                      {/* Delete */}
                      <button
                        onClick={e => handleDelete(e, file.id)}
                        disabled={deleting}
                        className={`shrink-0 p-1 rounded transition-colors opacity-0 group-hover:opacity-100 ${
                          confirmDeleteId === file.id
                            ? 'opacity-100 text-red-400 bg-red-900/30'
                            : 'text-gray-600 hover:text-red-400'
                        }`}
                        title={confirmDeleteId === file.id ? 'Click again to confirm' : 'Delete'}
                      >
                        {confirmDeleteId === file.id
                          ? <span className="text-xs font-medium px-0.5">sure?</span>
                          : <TrashIcon />
                        }
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Right panel: preview */}
          {hasPreview && (
            <div className="flex-1 flex flex-col min-h-0">
              <div className="flex items-center justify-between px-4 py-3 border-b border-gray-800 shrink-0">
                <span className="text-sm text-gray-300 font-mono truncate">
                  {preview?.filename ?? '…'}
                </span>
                <button
                  onClick={closePreview}
                  className="text-gray-500 hover:text-gray-300 text-lg leading-none shrink-0 ml-3"
                >
                  ×
                </button>
              </div>
              <div className="flex-1 overflow-y-auto px-5 py-4">
                {previewLoading ? (
                  <div className="flex items-center justify-center h-full">
                    <div className="w-5 h-5 border-2 border-gray-700 border-t-gray-400 rounded-full animate-spin" />
                  </div>
                ) : (
                  <pre className="text-xs text-gray-400 leading-relaxed whitespace-pre-wrap font-mono">
                    {preview?.text}
                  </pre>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
