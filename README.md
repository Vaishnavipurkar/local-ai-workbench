# Local AI Workbench

A small local-first demo of two AI workflows:

- **Assistant:** searches a sample application catalog and answers with source references.
- **Workbench:** asks a local model to draft an entity-description change, then requires explicit approval before the change is applied.

This is an independent portfolio project. It uses fictional sample data and is not a copy of any employer's proprietary implementation.

## How it works

```text
Assistant:  question -> search catalog -> local model answers from retrieved context -> answer + sources
Workbench:  request  -> local model drafts change -> proposal (pending)
                                                          |
                                         human approves -> approved
                                                          |
                                     checks nothing changed -> applied
```

## Features

- Runs fully locally with [Ollama](https://ollama.com/), so no paid API is needed.
- Answers are grounded in the sample catalog and return the sources used.
- Model output is treated as untrusted and validated before it becomes a proposal.
- A proposal cannot be applied until it has been approved.
- Applying a proposal fails if the entity changed after the proposal was created.
- Catalog writes use a temporary file, then replace the original.

## Requirements

- Python 3.10 or later
- Ollama running locally

## Setup (PowerShell)

```powershell
ollama pull qwen2.5-coder:7b
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

Optional: copy `.env.example` to `.env` and adjust the values. Then set the matching environment variables in your shell, because the app does not load `.env` by itself. The defaults work with a standard local Ollama install.

## Run

```powershell
uvicorn portfolio_ai.app:app --app-dir src --reload --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/docs> for the interactive API.

## Try it

Use a second PowerShell window while the server is running.

### 1. Ask the Assistant

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/assistant/ask `
  -ContentType "application/json" `
  -Body '{"question":"What fields does a customer have?"}'
```

The response contains an `answer` and the `sources` used.

### 2. Create a proposal

```powershell
$proposal = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/workbench/proposals `
  -ContentType "application/json" `
  -Body '{"entity_id":"customer","request":"Make the description clearer about who a customer can be."}'

$proposal
```

Review the `before` and `after` values. The status is `pending`, and nothing has been written yet.

### 3. Approve, then apply

```powershell
$id = $proposal.id

Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/workbench/proposals/$id/approve"

Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/workbench/proposals/$id/apply"
```

Trying to apply before approving returns HTTP 409.

## API

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Health check |
| POST | `/assistant/ask` | Ask a question about the catalog |
| POST | `/workbench/proposals` | Create a change proposal |
| GET | `/workbench/proposals/{id}` | Read a proposal |
| POST | `/workbench/proposals/{id}/approve` | Approve a pending proposal |
| POST | `/workbench/proposals/{id}/apply` | Apply an approved proposal |

## Configuration

| Variable | Default | Meaning |
|----------|---------|---------|
| `OLLAMA_URL` | `http://localhost:11434` | Ollama base URL |
| `OLLAMA_MODEL` | `qwen2.5-coder:7b` | Model used for answers and drafts |
| `CATALOG_PATH` | `data/catalog.json` | Catalog file the demo reads and writes |

## Project structure

```text
data/catalog.json              Sample fictional catalog
src/portfolio_ai/app.py        API, retrieval, Ollama client, approval workflow
tests/test_workbench.py        Tests for approval, stale-change protection, search
pyproject.toml                 Dependencies and tooling
```

## Run tests

```powershell
pytest
```

The tests cover:

- A proposal cannot be applied before approval.
- An approved proposal can be applied.
- A stale proposal is rejected.
- Search returns the matching entity.

## Design decisions

- **Human approval gate:** the model can only propose a change. A person must approve it before it is written.
- **Narrow write scope:** the only writable operation is changing an entity description.
- **Stale-change protection:** the proposal records the original description and refuses to overwrite a different one.
- **Local-first:** a local model keeps the demo free to run and keeps data on the machine.

## Limitations

- Retrieval is a small keyword-based demo, not production vector search.
- Proposal state is in memory and is lost when the process restarts.
- There is no authentication, so keep it bound to loopback for local use.
- It has not been tested with models other than the default.
- Do not expose it publicly without adding authentication, durable storage, audit logging, and stronger input and output validation.

## Possible next steps

- Embedding-based retrieval
- Persistent proposals with an audit trail
- A small web UI that shows a before/after diff
- A model-output evaluation set
- A read-only MCP server exposing allow-listed catalog tools
