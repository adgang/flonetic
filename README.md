# Flonetic: AI Data Pipeline Co-pilot

Flonetic is an intelligent pipeline co-pilot and data flow orchestrator powered by Gemini and the Fivetran Model Context Protocol (MCP). It helps data engineers and operations teams manage, troubleshoot, and sync their ELT connectors using natural language.

## Architecture

- **Backend (`python/packages/apps/flonetic-server`):** FastAPI app that implements the Gemini agent loop (`google-genai` SDK), executes MCP tools, and runs an in-memory simulation of Fivetran pipelines.
- **Frontend (`js/packages/apps/flonetic-web`):** A React + Vite web dashboard displaying a glassmorphic visual data pipeline map alongside an interactive chat interface.
- **Fivetran MCP Server (`python/packages/libs/fivetran-mcp`):** Cloned official Fivetran MCP server that enables Gemini to inspect and manage connectors via standard stdio JSON-RPC.

---

## Setup & Running Locally

### Prerequisites

- **Python 3.11+** and **`uv`** (Python package manager).
- **NodeJS 18+** and **`pnpm`** (JS package manager).
- A **Gemini API Key** (set as `GEMINI_API_KEY` in environment or added via the dashboard settings).

### 1. Install Dependencies

Sync both the Python and JavaScript workspaces:

```bash
# In the flogent/ directory:
pnpm install
uv sync
```

### 2. Run the FastAPI Backend

Run the Python API server:

```bash
# In the flogent/ directory:
FLONETIC_PORT=8001 uv run --package flonetic-server python -m flonetic_server.main
```

The server will start on `http://<FLONETIC_HOST>:<FLONETIC_PORT>` (defaults to `http://127.0.0.1:8001`).

If the port is already in use, stop the conflicting process or restart with a new port:

```bash
FLONETIC_HOST=127.0.0.1 FLONETIC_PORT=8002 uv run --package flonetic-server python -m flonetic_server.main
```

### 3. Run the React Frontend

Start the Vite development server:

```bash
# In the flogent/ directory:
pnpm --filter flonetic-web dev
```

Open `http://localhost:5173` in your browser (or set `FLONETIC_WEB_PORT` explicitly to another value before starting Vite).

---

## Interactive Demo Features

By default, Flonetic starts in **Simulation Mode** (which requires zero setup/credentials) representing a realistic pipeline layout:

1. **Salesforce Connector (FAILED):** Explains OAuth credentials expired. Type _"Fix the Salesforce credentials"_ in the chat to repair it.
2. **Shopify Connector (WARNING):** Warns about 3 new schema columns. Select Shopify to view details and type _"Enable the new Shopify columns"_ to apply schema changes.
3. **Stripe Connector (SUCCESS):** Syncs billing records. Type _"Trigger Stripe sync"_ to run a fresh ingest.

To use actual live pipelines, click the **Live Fivetran** button and enter your API credentials in the settings overlay!
