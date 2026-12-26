"""Host FastAPI launcher using the local Compose .env for database settings."""
import os
import uvicorn
from scripts.seed_dashboard import env

env()
os.environ.setdefault("OPTITRACE_MODEL_PROVIDER","ollama")
os.environ.setdefault("OPTITRACE_MODEL_NAME","qwen3:14b")
os.environ.setdefault("OPTITRACE_MODEL_ENDPOINT","http://127.0.0.1:11434/api/chat")
uvicorn.run("services.api.app:app",host="127.0.0.1",port=8000)
