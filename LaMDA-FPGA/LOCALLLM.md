# Local LLM Setup (Ollama)

LaMDA-FPGA supports local models through Ollama's OpenAI-compatible API (`/v1/chat/completions`), with no API key required.

---

## 1. Prerequisites

1. **Install and start Ollama** listening on port `11434`:
   ```bash
   ollama serve
   ```
2. **Pull a model** (for example `qwen3.6:35b-a3b` or `gemma4:12b`):
   ```bash
   ollama pull qwen3.6:35b-a3b
   ```
3. **Set context length (recommended for reasoning/RTL models):**
   Ollama defaults to a 4096-token context window, which can truncate reasoning before any Verilog is emitted. Set `OLLAMA_CONTEXT_LENGTH=65536` on the Ollama service (for example via `sudo systemctl edit ollama`) and restart Ollama:
   ```ini
   [Service]
   Environment="OLLAMA_CONTEXT_LENGTH=65536"
   ```

---

## 2. Check Installed Models

List models currently installed on the configured Ollama server using Make:

```bash
cd LaMDA-FPGA
make list_ollama_models
```

Or directly via the Ollama CLI:

```bash
ollama list
```

---

## 3. Configure `.env`

Add your Ollama settings to `LaMDA-FPGA/.env`:

```bash
export LLM_PROVIDER="ollama"
export LLM_MODEL="qwen3.6:35b-a3b"
export OLLAMA_BASE_URL="http://127.0.0.1:11434/v1"
export OLLAMA_THINK="${OLLAMA_THINK:-true}"
export OLLAMA_THINK_LEVEL="${OLLAMA_THINK_LEVEL:-low}"
```

Load `.env` and activate the virtual environment:

```bash
cd LaMDA-FPGA
source activate.sh
make check_env
```

> **Note:** `LLMClient.py` also auto-detects Ollama when a model name is prefixed with `ollama/` or `ollama:` (e.g. `ollama/qwen3.6:35b-a3b`), even without `LLM_PROVIDER=ollama`. `OLLAMA_BASE_URL` (or `LLM_BASE_URL`) is automatically normalized to end with `/v1`.

---

## 4. Running Pipelines with Ollama

### Using `.env` defaults
```bash
cd Tests && make run_test
cd ../Evaluation/Custom && make run_custom
cd ../ResBench && make run_llm_eda_resbench DESIGN_ID=1
```

### Specifying or overriding the model via `make`
Like cloud models, pass `MODEL=<model-name>` to any `make` target:

```bash
make -C Tests MODEL=gemma4:12b run_test
make -C Evaluation/Custom MODEL=qwen3.6:35b-a3b run_custom
make -C Evaluation/ResBench MODEL=qwen3.6:35b-a3b ID_START=1 ID_END=1 run_llm_eda_resbench
```

The `Tests` pipeline uses its stage-specific prompt templates by default. To compare with the legacy inline prompts, set `LAMDA_USE_PROMPT_TEMPLATES=0` or pass `USE_PROMPT_TEMPLATES=0` to its Makefile. The direct `Tests/Run_Test.py` runner accepts `--no-prompt-templates`; `--use-prompt-templates` explicitly enables them and overrides the environment setting.

### Direct Python execution
```bash
python -B Tests/Run_Test.py --model qwen3.6:35b-a3b
python -B Tests/Run_Test.py --model qwen3.6:35b-a3b --no-prompt-templates
python -B Evaluation/Custom/Run.py --model qwen3.6:35b-a3b
python -B Evaluation/ResBench/Run.py --design_id 1 --model qwen3.6:35b-a3b
```

---

## 5. Thinking / Reasoning Models

For thinking-capable models (e.g. Qwen3/3.6), `LLMClient.py` maps `OLLAMA_THINK` to `reasoning_effort` (`OLLAMA_THINK_LEVEL`, default `"low"`, when enabled; `"none"` when disabled). ResBench's Makefile exports these settings to each `Run.py` process. Confirm that the selected level is supported by the model's `/api/show` `thinking.values`:

```bash
# Disable reasoning for faster runs
export OLLAMA_THINK="false"
make -C Tests MAX_TOKENS=60000 run_test
```

See [CONFIGURATION.md](CONFIGURATION.md) for all environment variables, CLI flags, and Make parameters.
