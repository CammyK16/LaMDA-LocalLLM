# Makefile for LaMDA-FPGA

# Python configuration
VENV_DIR ?= venv
PYTHON ?= $(shell if [ -x "$(abspath $(VENV_DIR))/bin/python" ]; then echo "$(abspath $(VENV_DIR))/bin/python"; elif [ -x "$(ROOT_DIR)/$(VENV_DIR)/bin/python" ]; then echo "$(ROOT_DIR)/$(VENV_DIR)/bin/python"; elif command -v python3 >/dev/null 2>&1; then command -v python3; else command -v python; fi)
REQ_FILE ?= requirements.txt

.PHONY: freeze_deps clean_env check_env list_ollama_models help_root

# Check if required environment variables are set
# Usage: make check_env
check_env:
	@echo "============================================================"
	@echo "Checking environment variables"
	@echo "============================================================"
	@echo "VIVADO_PATH: $${VIVADO_PATH:-❌ Not set}"
	@echo "XILINXD_LICENSE_FILE: $${XILINXD_LICENSE_FILE:-❌ Not set}"
	@echo "OPENAI_API_KEY: $${OPENAI_API_KEY:+✅ Set}$${OPENAI_API_KEY:-❌ Not set}"
	@echo "GEMINI_API_KEY: $${GEMINI_API_KEY:+✅ Set}$${GEMINI_API_KEY:-❌ Not set}"
	@echo "OPENROUTER_API_KEY: $${OPENROUTER_API_KEY:+✅ Set}$${OPENROUTER_API_KEY:-❌ Not set}"
	@echo "LLM_PROVIDER: $${LLM_PROVIDER:-auto}"
	@echo "LLM_MODEL: $${LLM_MODEL:-$${TEST_MODEL:-gpt-4o fallback}}"
	@echo "OLLAMA_BASE_URL: $${OLLAMA_BASE_URL:-http://127.0.0.1:11434/v1 (default)}"
	@echo "OLLAMA_THINK: $${OLLAMA_THINK:-true (default)}"
	@echo "OLLAMA_THINK_LEVEL: $${OLLAMA_THINK_LEVEL:-low (default)}"
	@echo "LAMDA_DEBUG: $${LAMDA_DEBUG:-0 (disabled)}"
	@echo ""
	@if [ -z "$${VIVADO_PATH}" ]; then \
		echo "⚠️  VIVADO_PATH is not set"; \
	fi
	@if [ "$${LLM_PROVIDER}" != "ollama" ] && [ "$${LLM_PROVIDER}" != "local" ] && [ -z "$${OPENAI_API_KEY}" ] && [ -z "$${GEMINI_API_KEY}" ] && [ -z "$${OPENROUTER_API_KEY}" ]; then \
		echo "⚠️  No API keys set. Set OPENAI_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY, or use LLM_PROVIDER=ollama"; \
	fi
	@echo "============================================================"

# List models currently installed on the Ollama server
# Usage: make list_ollama_models
list_ollama_models:
	@$(PYTHON) -c "import json, os, urllib.request; url=(os.getenv('OLLAMA_BASE_URL') or os.getenv('LLM_BASE_URL') or 'http://127.0.0.1:11434').strip().rstrip('/'); url=url[:-3] if url.endswith('/v1') else url; data=json.loads(urllib.request.urlopen(url+'/api/tags', timeout=5).read().decode()); models=data.get('models', []); print(f'Ollama models at {url} ({len(models)} installed):'); [print(f\"  - {m['name']} ({m.get('details', {}).get('parameter_size', '?')}, {m.get('details', {}).get('quantization_level', '?')}, {m.get('size', 0)/1e9:.2f} GB)\") for m in models]" 2>/dev/null || ollama list

# Freeze current dependencies to requirements.txt
# Usage: make freeze_deps
freeze_deps:
	@echo "============================================================"
	@echo "Freezing dependencies to $(REQ_FILE)"
	@echo "============================================================"
	@. $(VENV_DIR)/bin/activate && pip freeze > $(REQ_FILE)
	@echo "✅ Dependencies frozen to $(REQ_FILE)"

# Clean Python virtual environment
# Usage: make clean_env
clean_env:
	@echo "Cleaning virtual environment..."
	@rm -rf $(VENV_DIR)
	@echo "✅ Virtual environment removed!"

# Display help
help_root:
	@echo "============================================================"
	@echo "LaMDA-FPGA Root Makefile"
	@echo "============================================================"
	@echo ""
	@echo "Available targets:"
	@echo "  check_env          - Check if required environment variables are set"
	@echo "                       Usage: make check_env"
	@echo ""
	@echo "  list_ollama_models - List models installed on the Ollama server"
	@echo "                       Usage: make list_ollama_models"
	@echo ""
	@echo "  freeze_deps   - Freeze current dependencies to requirements.txt"
	@echo "                  Usage: make freeze_deps"
	@echo ""
	@echo "  clean_env     - Remove Python virtual environment"
	@echo "                  Usage: make clean_env"
	@echo ""
	@echo "  help_root     - Display this help message"
	@echo ""
	@echo "Parameters:"
	@echo "  VENV_DIR      - Virtual environment directory (default: venv)"
	@echo "  REQ_FILE      - Requirements file (default: requirements.txt)"
	@echo ""
	@echo "Setup (handled by activate.sh, not make):"
	@echo "  source activate.sh      # First-time setup + activate venv + load .env"
	@echo ""
	@echo "Environment Setup:"
	@echo "  1. Create .env file:     cp .env.example .env"
	@echo "  2. Edit with your keys:  set OPENAI_API_KEY, GEMINI_API_KEY, or OPENROUTER_API_KEY"
	@echo "  3. Check variables:      make check_env"
	@echo ""
	@echo "Examples:"
	@echo "  make check_env"
	@echo "  make freeze_deps"
	@echo "  make clean_env"
	@echo "============================================================"