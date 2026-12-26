"""Host durable worker launcher using the local Compose .env."""
import os
from scripts.seed_dashboard import env
import services.api.app  # Initialize shared API dependencies before jobs import.
from services.api.jobs import main

env()
os.environ.setdefault("OPTITRACE_MODEL_PROVIDER","ollama")
os.environ.setdefault("OPTITRACE_MODEL_NAME","qwen3:14b")
os.environ.setdefault("OPTITRACE_MODEL_ENDPOINT","http://127.0.0.1:11434/api/chat")
main()
