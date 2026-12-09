# LaMDA-FPGA Configuration Reference

Complete reference for all environment variables, CLI arguments, and Makefile parameters in `LaMDA-FPGA`.

---

## 1. Environment Variables

### LLM & Provider Configuration

| Variable | Default | Allowed / Range | Description |
|---|---|---|---|
| `LLM_PROVIDER` | Auto-detected from `LLM_MODEL` | `openai`, `gemini`, `openrouter`, `ollama`, `local` (`local` aliases to `ollama`) | Explicitly selects the LLM backend provider. |
| `LLM_MODEL` | `"gpt-4o"` | Any valid model ID for the selected provider (e.g. `gpt-4o`, `gemini-2.5-pro`, `deepseek/deepseek-chat`, `qwen3.6:35b-a3b`) | Default model used when `--model` / `MODEL` is omitted. |
| `OPENAI_API_KEY` | None (required for `openai`) | Valid OpenAI API key string | API key for OpenAI models (`gpt-*`, `chatgpt-*`, `o3*`, `o4*`, `o-*`). |
| `GEMINI_API_KEY` | None (required for `gemini`) | Valid Google Gemini API key string | API key for Google Gemini models (`gemini-*`). |
| `OPENROUTER_API_KEY` | None (required for `openrouter`) | Valid OpenRouter API key string | API key for OpenRouter models (e.g. `o1`, `deepseek/*`, etc.). |
| `LLM_BASE_URL` | `https://openrouter.ai/api/v1` (OpenRouter) / `http://127.0.0.1:11434/v1` (Ollama fallback) | Valid HTTP/HTTPS URL | Custom OpenAI-compatible base URL. |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434/v1` | Valid HTTP/HTTPS URL (`/v1` appended automatically if missing) | Ollama server endpoint. Takes precedence over `LLM_BASE_URL` for Ollama. |
| `OLLAMA_API_KEY` | `"ollama"` | Any non-empty string | Placeholder or bearer key for Ollama OpenAI-compatible requests. |
| `OLLAMA_THINK` | `"true"` | `1`, `true`, `yes`, `on` (uses `OLLAMA_THINK_LEVEL`) or `0`, `false`, `no`, `off` (sets `reasoning_effort="none"`) | Enables or disables Ollama model thinking. |
| `OLLAMA_THINK_LEVEL` | `"low"` | A reasoning level supported by the model, such as `low`, `medium`, or `high` | Sets `reasoning_effort` when `OLLAMA_THINK` is enabled. Check the model's `/api/show` `thinking.values`; unsupported levels may fall back to its default. |
| `LAMDA_USE_PROMPT_TEMPLATES` | `"1"` (enabled) | `1`, `true`, `yes`, `on` or `0`, `false`, `no`, `off` | Enables prompt templates for the `Tests` and ResBench pipelines. The ResBench Make variable and explicit CLI flags override this environment default. |

### EDA / Vivado Configuration

| Variable | Default | Allowed / Range | Description |
|---|---|---|---|
| `VIVADO_PATH` | None (required for EDA steps) | Absolute path to executable `vivado` binary (e.g. `/tools/Xilinx/2026.2/Vivado/bin/vivado`) | Path to AMD Vivado executable. |
| `XILINXD_LICENSE_FILE` | None (uses Vivado default search paths) | Path to `.lic` file or `port@host` license server | Xilinx/AMD Vivado license location. |

### Logging & Debugging

| Variable | Default | Allowed / Range | Description |
|---|---|---|---|
| `LAMDA_DEBUG` | `"0"` (disabled) | `0`/`false`/`no`/`off` (disabled), `1`/`true`/`yes`/`on` (enabled, writes to `<script_dir>/debug`), or a directory path | Controls numbered stage debug logging (`01_design_generation/` … `09_recommendations/`). Overridable via `--debug` / `--no-debug`. |

> **Internal test-runner variables:** `Tests/Run_Test.py` populates `TEST_MODEL`, `TEST_MAX_TOKENS`, `TEST_TEMPERATURE`, `TEST_TOP_P`, `TEST_FPGA_PART`, `TEST_VERBOSE`, and `TEST_USE_PROMPT_TEMPLATES` from CLI flags when invoked as a script.

---

## 2. CLI Arguments

### `Tests/Run_Test.py`

| Argument | Default | Allowed / Range | Description |
|---|---|---|---|
| `--model` | `LLM_MODEL` or `"gpt-4o"` | Any supported model ID | LLM model to use for generation. |
| `--max_tokens` | `30000` | Integer `> 0` (recommended `30000`–`65536` for reasoning models) | Maximum output tokens (including reasoning). |
| `--temperature` | `1.0` | Float `0.0`–`2.0` | Sampling temperature. |
| `--top_p` | `1.0` | Float `0.0`–`1.0` | Nucleus sampling `top_p`. |
| `--fpga_part` | `"xc7z020clg400-1"` | Any valid Vivado FPGA part string | Target FPGA device part. |
| `--verbose` | `False` | Flag (`store_true`) | Enable verbose Vivado and checker console output. |
| `--use-prompt-templates` / `--no-prompt-templates` | Enabled unless overridden by `LAMDA_USE_PROMPT_TEMPLATES` | Mutually exclusive flags | Use stage-specific prompt templates in `Tests/templates/` or fall back to the legacy inline prompts. An explicit CLI flag overrides the environment variable. |
| `--debug [DIR]` | Follows `LAMDA_DEBUG` | Optional path; omitting `DIR` defaults to `Tests/debug` | Enable stage debug logging (overrides `LAMDA_DEBUG`). Mutually exclusive with `--no-debug`. |
| `--no-debug` | `False` | Flag (`store_true`) | Disable stage debug logging (overrides `LAMDA_DEBUG=1`). Mutually exclusive with `--debug`. |

*(Note: `Tests/output/` is always written at the end of every run with `summary.txt` and the final `<design_name>.v` file. The CLI and summary report total pipeline time, per-stage elapsed time and attempt counts, and LLM tokens/second for generation stages. The OpenAI-compatible streaming path estimates generated-content tokens by counting whitespace-separated words in each chunk; Gemini reports its generated-content token count.)*

### `Evaluation/Custom/Run.py`

| Argument | Default | Allowed / Range | Description |
|---|---|---|---|
| `--model` | `LLM_MODEL` or `"gpt-4o"` | Any supported model ID | LLM model to use. |
| `--max_tokens` | `3000` | Integer `> 0` | Maximum output tokens. |
| `--temperature` | `1.0` | Float `0.0`–`2.0` | Sampling temperature. |
| `--top_p` | `1.0` | Float `0.0`–`1.0` | Nucleus sampling `top_p`. |
| `--fpga_part` | `"xc7z020clg400-1"` | Any valid Vivado FPGA part string | Target FPGA device part. |
| `--verbose` | `False` | Flag (`store_true`) | Enable verbose output. |

### `Evaluation/ResBench/Run.py`

| Argument | Default | Allowed / Range | Description |
|---|---|---|---|
| `--design_id` | **Required** | Integer `1`–`56` (valid ResBench problem ID) | Design ID in the ResBench dataset. |
| `--model` | `LLM_MODEL` or `"gpt-4o"` | Any supported model ID | LLM model to use. |
| `--max_tokens` | `MAX_TOKENS` or `30000` | Integer `> 0` | Maximum generated tokens, including reasoning. |
| `--temperature` | `1.0` | Float `0.0`–`2.0` | Sampling temperature. |
| `--top_p` | `1.0` | Float `0.0`–`1.0` | Nucleus sampling `top_p`. |
| `--fpga_part` | `"xc7z020clg400-1"` | Any valid Vivado FPGA part string | Target FPGA device part. |
| `--output_json` | `"exp_results.json"` | File name or path under `Evaluation/ResBench/Analysis/` | Output JSON results file. |
| `--dataset_variant` | `"constrained"` | `constrained`, `noconstraints` | Selects preprocessed ResBench dataset variant. |
| `--dataset_file` | `None` | File name (under `Dataset/Preprocessed/`) or absolute path | Explicit preprocessed JSON path (overrides `--dataset_variant`). |
| `--use-prompt-templates` / `--no-prompt-templates` | Enabled unless overridden by `LAMDA_USE_PROMPT_TEMPLATES` | Mutually exclusive flags | Use `Evaluation/ResBench/templates/design_v1.txt` or the legacy inline prompt. An explicit CLI flag overrides the environment variable. |
| `--verbose` | `False` | Flag (`store_true`) | Enable verbose output. |

### `Evaluation/ResBench/Dataset/Preprocessed/ResBenchPreprocessing.py`

| Argument | Default | Allowed / Range | Description |
|---|---|---|---|
| `--delay_min_ns` | `6.0` | Float `> 0.0` | Minimum delay used only with `--include_delay_constraints` (ns). |
| `--delay_max_ns` | `9.0` | Float `>= delay_min_ns` | Maximum delay used only with `--include_delay_constraints` (ns). |
| `--freq_min_mhz` | `200.0` | Float `> 0.0` | Minimum clock frequency (MHz). |
| `--freq_max_mhz` | `200.0` | Float `>= freq_min_mhz` | Maximum clock frequency (MHz). |
| `--include_lut_constraints` | Disabled | Flag | Retain legacy per-design LUT limits. |
| `--include_delay_constraints` | Disabled | Flag | Generate randomized per-design maximum-delay targets. |
| `--seed` | `None` | Integer | Optional RNG seed for reproducible preprocessing. |
| `--include_constraints_in_problem` / `--exclude_constraints_in_problem` | Excluded (`False`) | Mutually exclusive flags | Whether to embed enabled constraints in the problem prompt text. |
| `--include_timing_constraints` / `--exclude_timing_constraints` | Included (`True`) | Mutually exclusive flags | Whether to generate timing constraints in the preprocessed dataset. |
| `--output_json_name` | `"problems_preprocessed.json"` | Filename | Output JSON filename in `Dataset/Preprocessed/`. |

---

## 3. Makefile Variables

| Variable | Scope | Default | Allowed / Range |
|---|---|---|---|
| `VENV_DIR` | Root | `venv` | Directory path |
| `PYTHON` | Root | `venv/bin/python` (or `python3`/`python`) | Executable path |
| `REQ_FILE` | Root | `requirements.txt` | File path |
| `MODEL` | `Tests`, `Custom`, `ResBench` | `LLM_MODEL` or `gpt-4o` | Any supported model ID |
| `MAX_TOKENS` | `Tests`, `Custom`, `ResBench` | `30000` (`Tests`, `ResBench`), `3000` (`Custom`) | Integer `> 0`; includes reasoning tokens. `M_TOKENS` is a legacy ResBench alias. |
| `TEMPERATURE` | `Tests`, `Custom`, `ResBench` | `1.0` (`Tests`, `Custom`), `1.5` (`ResBench`) | Float `0.0`–`2.0` |
| `TOP_P` | `Tests`, `Custom`, `ResBench` | `1.0` (`Tests`, `Custom`), `0.75` (`ResBench`) | Float `0.0`–`1.0` |
| `FPGA_PART` | `Tests`, `Custom`, `ResBench` | `xc7z020clg400-1` | Valid Vivado FPGA part |
| `VERBOSE` | `Tests` | `0` | `0`/`1`, `true`/`false`, `yes`/`no` |
| `DEBUG` | `Tests` | `$(LAMDA_DEBUG)` | `0`/`1`, `true`/`false`, or directory path |
| `USE_PROMPT_TEMPLATES` | `Tests`, `ResBench` | `$(LAMDA_USE_PROMPT_TEMPLATES)` or `1` | `1`/`0`, `true`/`false`, `yes`/`no`, `on`/`off` |
| `ID_START` / `ID_END` | `ResBench` | `1` / `56` | Integer `1`–`56` |
| `ITER` | `ResBench` | `1` | Integer `>= 1` |
| `DATASET_VARIANT` | `ResBench` | `constrained` | `constrained`, `noconstraints`; default dataset applies a 5 ns clock constraint only where a clock exists, with no LUT or standalone maximum-delay limits. |
| `PREPROCESS_SEED` | `ResBench` | Empty (random) | Integer |
| `JSON_FILE` / `INPUT_CSV` / `OUTPUT_CSV` | `ResBench` | `exp_results.json` / `full_results.csv` / `summary_results.csv` | Filenames in `Analysis/` |

## SECDA-DSE Reference Target

The default Vivado part string, `xc7z020clg400-1`, is Vivado's canonical
spelling for the paper's Zynq-7000 `xc7z020-clg400-1` target. The default clock
target is 5.000 ns (200 MHz). SECDA-DSE reports Vivado HLS 2019.2 and a
3.950 ns estimated critical path for its evaluated accelerator; that delay is
a reference measurement, not a hard ResBench delay limit. Its reported
utilization (BRAM_18K 6/280, DSP48E 3/220, FF 993/106,400, LUT 1,113/53,200)
and latency/II range (0–2,060 cycles) are also paper-specific results, not
universal defaults.
