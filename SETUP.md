# Pacific Library — Setup Guide

## Prerequisites

- Python 3.10+
- Node.js 18+
- A free [Google AI Studio](https://aistudio.google.com/app/apikey) account for the Gemini API key (used for LLM answers only — embeddings run locally, no API key needed)

---

## 1. Set up environment variables

```bash
cp .env.example .env
```

Open `.env` and fill in your Gemini API key:

```
GEMINI_API_KEY=YOUR_GEMINI_API_KEY
```

The key is only used by the web backend to generate answers in the **Ask AI** tab.
Semantic search and the MCP server work without it.

---

## 2. Install Python dependencies

```bash
pip install google-genai pypdf python-docx numpy fastapi uvicorn python-dotenv mcp watchdog sentence-transformers
```

> On first run, `sentence-transformers` will download the `all-MiniLM-L6-v2` model (~90MB). This is a one-time download.

---

## 3. Install frontend dependencies

```bash
cd frontend
npm install
```

---

## 4. Add files to the library

Drop any `.txt`, `.md`, `.pdf`, or `.docx` files into:

- `library/public/` — visible to all users
- `library/private/` — visible to admin role only

The repo includes example files in both folders to get you started.

---

## 5. Start the backend

Run from the project root:

```bash
uvicorn backend.api:app --reload --port 8000
```

On startup the backend will:
1. Ingest any new or changed files in `library/` automatically
2. Start watching `library/` for changes — any file you save, add, or delete is ingested within 1 second with no manual step needed

---

## 6. Start the frontend

```bash
cd frontend
npm run dev
```

The app will be available at [http://localhost:5173](http://localhost:5173).

---

## Usage

| Tab | What it does |
|---|---|
| **Search** | Semantic search over your library. Shows individual chunk scores and cache hit type. |
| **Ask AI** | Ask a question — the agent fetches only the chunks needed to answer. Click **+ Add more context** if the answer feels incomplete. Shows tokens saved vs sending the full library. |
| **Dashboard** | Live query feed, cache hit rate, retrieval latency, document access counts. |

### Header buttons

| Button | What it does |
|---|---|
| **Manage Library** | View all ingested files, add new files via drag-and-drop, change public/private permission, delete files, preview file content. |
| **Clear cache** | Wipes all in-memory and persistent query caches. |

### Roles

Queries run as either **Public** or **Admin**:
- `public` — sees only files in `library/public/`
- `admin` — sees all files including `library/private/`

Switch roles using the toggle in the Search and Ask AI tabs.

---

## Project structure

```
PacificLibrary/
├── library/
│   ├── public/          # files accessible to public + admin
│   └── private/         # files accessible to admin only
├── mcp_server/
│   ├── server.py        # MCP entry point
│   ├── embeddings.py    # local sentence-transformers model
│   ├── ingest.py        # parse → chunk → embed
│   ├── store.py         # SQLite read/write
│   ├── search.py        # cosine similarity search
│   └── cache.py         # exact + semantic + chunk cache
├── backend/
│   └── api.py           # FastAPI backend
├── frontend/
│   └── src/             # React frontend
├── ingest.py            # standalone ingest script
├── .env.example         # copy to .env and fill in key
└── SETUP.md             # this file
```

---

## Connecting AI tools via MCP

The MCP server runs standalone — no backend or frontend needed. It talks directly to `library.db` and auto-ingests any library changes on startup.

> **Important:** use the full absolute path to the Python binary that has your dependencies installed.
> Find it by running `which python` in your terminal.

### Cursor

Open **Settings → MCP → Edit MCP Settings** and add:

```json
{
  "mcpServers": {
    "pacific-library": {
      "command": "/FULL/PATH/TO/YOUR/PYTHON/BINARY",
      "args": ["/FULL/PATH/TO/PacificLibrary/mcp_server/server.py"],
      "env": {
        "LIBRARY_ROLE": "admin",
        "LIBRARY_CLIENT_NAME": "YOUR_CLIENT_NAME"
      }
    }
  }
}
```

Use `"LIBRARY_ROLE": "public"` to restrict access to public files only.

### MCP tools available

| Tool | What it does |
|---|---|
| `search` | Semantic search — returns the most relevant chunks for a query |
| `list_documents` | Lists all documents visible to the current role |
| `add_document` | Adds a new document to the library (public role cannot add private documents) |
| `get_audit_log` | Returns recent search activity |
