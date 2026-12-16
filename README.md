# Local AI Workbench

A small local-first demo of two AI workflows:

- **Assistant:** searches a sample application catalog and answers with source references.
- **Workbench:** asks a local model to draft an entity-description change, then requires explicit approval before applying it.

This is an independent portfolio project. It uses fictional sample data and is not a copy of any employer's proprietary implementation.

## Requirements

- Python 3.10+
- [Ollama](https://ollama.com/) running locally

## Run locally (PowerShell)

```powershell
ollama pull qwen2.5-coder:7b
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
uvicorn portfolio_ai.app:app --app-dir src --reload --host 127.0.0.1 --port 8000
