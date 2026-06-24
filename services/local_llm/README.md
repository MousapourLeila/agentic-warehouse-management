# Local LLM Proxy

Minimal OpenAI-compatible HTTP endpoint backed by [Ollama](https://ollama.ai).

## Setup

```bash
pip install fastapi uvicorn requests
# or: pip install -e "../..[local-llm]"

ollama pull qwen2.5-coder:7b
python server.py
```

## Usage

```bash
LLM_PROVIDER=local warehouse-agent
```

Environment variables:
- `OLLAMA_URL` (default: `http://localhost:11434/api/chat`)
- `OLLAMA_MODEL` (default: `qwen2.5-coder:7b`)

The proxy listens on `http://127.0.0.1:8001/v1/chat/completions`.
