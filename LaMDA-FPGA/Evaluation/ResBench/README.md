# ResBench Evaluation

ResBench provides a standardized benchmark for evaluating LLM performance on hardware design tasks. It consists of 56 curated FPGA design problems across 12 categories.

---

## 🗂️ Dataset

### Categories (56 Problems)

| # | Category | Problems |
|---|----------|----------|
| 1 | Combinatorial Logic | 8 |
| 2 | Finite State Machines | 4 |
| 3 | Mathematical Functions | 5 |
| 4 | Basic Arithmetic | 5 |
| 5 | Bitwise & Logical Ops | 4 |
| 6 | Pipelining | 5 |
| 7 | Polynomial Evaluation | 5 |
| 8 | Machine Learning | 5 |
| 9 | Financial Computing | 4 |
| 10 | Encryption | 3 |
| 11 | Physics | 4 |
| 12 | Climate | 4 |

Each problem includes:
- **Problem Description**: Natural language specification
- **Module Header**: Verilog interface definition
- **Testbench**: Pre-written verification testbench
- **Constraints**: a 200 MHz clock target for clocked designs; optional legacy per-design LUT and maximum-delay targets
- **Reference Metrics**: Expected resource utilization

### Preprocessing

Before running evaluations, preprocess one of the dataset variants:

```bash
# Default SECDA-DSE target: 200 MHz for clocked designs, no LUT/delay limits
make preprocess_dataset

# No timing constraints or hard resource/delay limits
make preprocess_dataset_noconstraints

# Deterministic paired preprocessing for A/B comparison
make PREPROCESS_SEED=123 preprocess_dataset
make PREPROCESS_SEED=123 preprocess_dataset_noconstraints
```

This reads `Dataset/Original/problems.json` and writes:
- `Dataset/Preprocessed/problems_preprocessed.json` (5 ns clock constraint where a clock exists; no hard LUT or standalone delay limits)
- `Dataset/Preprocessed/problems_preprocessed_noconstraints.json` (no clock, LUT, or delay limits)

The model prompt asks for low LUT usage and low critical-path delay as
optimization objectives, without numeric resource or delay cutoffs. The default
clock period for clocked designs is 5.000 ns (200 MHz).

Legacy hard limits can be explicitly regenerated with
`--include_lut_constraints` and/or `--include_delay_constraints`; they are not
part of the standard preprocessing target.

---

## 📊 Evaluation Metrics

#### LLM Metrics
- **Token Count**: Total tokens generated
- **LLM Time**: Time spent in LLM generation (seconds)
- **EDA Time**: Time spent in Vivado (seconds)

#### Verification Metrics
- **Functional Verification**: PASS/FAIL (testbench simulation)
- **Synthesis**: PASS/FAIL (synthesis completion)
- **Implementation**: PASS/FAIL (place & route completion)

#### Resource Metrics
- **LUTs**, **Registers**, **BRAMs**, **DSPs**, **I/O**

#### Timing Metrics
- **Slack**, **Data Path Delay**, **Logic Delay**, **Route Delay** (ns)

#### Power Metrics
- **Total Power**, **Dynamic Power**, **Static Power** (W)

#### Constraint Metrics
- **LUT Constraint**: PASS/FAIL only when a LUT limit is present; otherwise `NOT ENFORCED`
- **Delay Constraint**: PASS/FAIL against a clock target or explicit maximum delay; otherwise `NOT ENFORCED`

### Example Result Entry

```json
{
  "ID": 1,
  "module": "parity_8bit",
  "llm_model": "gpt-4o",
  "Generation": "PASS",
  "prompt_mode": "template",
  "prompt_template_version": "design_v1",
  "token_count": 1247,
  "llm_time [s]": 3.42,
  "eda_time [s]": 47.15,
  "Functional Verification": "PASS",
  "Synthesis": "PASS",
  "Implementation": "PASS",
  "LUTs": 8,
  "Registers": 0,
  "BRAMs": 0,
  "DSPs": 0,
  "Slack [ns]": 8.234,
  "Data Path Delay [ns]": 1.766,
  "Total Power [W]": 0.085,
  "LUTConstraint": "NOT ENFORCED",
  "DelayConstraint": "NOT ENFORCED"
}
```

---

## 🔨 Makefile Automation

### Available Targets

| Target | Description | Usage |
|--------|-------------|-------|
| `preprocess_dataset` | Preprocess ResBench dataset with constraints in Problem text | `make preprocess_dataset` |
| `preprocess_dataset_noconstraints` | Preprocess dataset without constraints in Problem text | `make preprocess_dataset_noconstraints` |
| `run_llm_eda_resbench` | Run evaluation on ResBench problems | `make MODEL=gpt-4o run_llm_eda_resbench` |
| `json_to_csv` | Convert JSON results to full CSV | `make JSON_FILE=exp.json json_to_csv` |
| `compress_csv` | Compress full CSV to summary | `make compress_csv INPUT_CSV=full_results.csv OUTPUT_CSV=summary_results.csv` |
| `generate_csv` | Generate both full and summary CSV | `make JSON_FILE=exp.json generate_csv` |
| `reorganize_results` | Reorganize experiment results | `make JSON_FILE=exp.json reorganize_results` |
| `clean_experiments_log` | Clean experiment log files | `make clean_experiments_log` |
| `help` | Display help message | `make help` |

### Parameters

- `MODEL` - **Required** for `run_llm_eda_resbench`. LLM model name
- `MAX_TOKENS` - Maximum generated tokens, including reasoning (default: `30000`). `M_TOKENS` remains a compatibility alias.
- `ID_START` - Starting design ID (default: `1`)
- `ID_END` - Ending design ID (default: `56`)
- `ITER` - Number of iterations per design (default: `1`)
- `DATASET_VARIANT` - `constrained` or `noconstraints` (default: `constrained`)
- `USE_PROMPT_TEMPLATES` - `1`/`true`/`yes`/`on` or `0`/`false`/`no`/`off`; defaults to `LAMDA_USE_PROMPT_TEMPLATES`, then enabled
- `OLLAMA_THINK` - Enable Ollama thinking (default: `true`)
- `OLLAMA_THINK_LEVEL` - Ollama reasoning level (default: `low`; must be supported by the model)
- `CLEAN_OUTPUTS` - `1`/`true`/`yes`/`on` deletes `Evaluation/ResBench/Outputs/` after each iteration; `0`/`false`/`no`/`off` keeps outputs (default: `0`)
- `PREPROCESS_SEED` - Integer seed for deterministic preprocessing (optional)
- `JSON_FILE` - JSON results filename (default: `exp_results.json`)
- `INPUT_CSV` - Input CSV filename (default: `full_results.csv`)
- `OUTPUT_CSV` - Output CSV filename (default: `summary_results.csv`)

### Run artifacts

Each `Run.py` invocation writes its artifacts into a unique
`Outputs/design_<ID>_<timestamp>/` directory, with separate `Design_Files`,
`vivado_project`, and `vivado_logs` subdirectories. The raw LLM response is
saved as `llm_response.txt` before response validation, so malformed responses
are available for debugging too. By default, artifacts from earlier attempts
are kept. Setting `CLEAN_OUTPUTS=1` on the Makefile command explicitly deletes
the entire ResBench `Outputs/` directory after each iteration.

With `--verbose`, ResBench prints streamed reasoning and response text as they
arrive. Reasoning traces can be very long. Reasoning is also flushed
incrementally to `llm_reasoning.txt` beside `llm_response.txt`; the response
file is saved after generation completes.

The experiment JSON includes reasoning/response phase durations and estimated
token counts and tokens-per-second for each phase. Counts are whitespace-based
estimates, not tokenizer-exact counts. Reasoning time runs from request start
to the first response chunk; response generation time runs from that first
chunk to stream completion. If the provider doesn't expose a separate
reasoning stream, reasoning metrics are zero/null and response time covers the
full request. If generation is interrupted with Ctrl+C, ResBench saves the
partial reasoning and generation metrics to the run artifacts and JSON summary.
For OpenAI-compatible providers, ResBench checks the reasoning stream when
available and the generated response for three consecutive copies of the same
6-32-word sequence. The first detection makes one forced design-generation
attempt; that attempt is also guarded and is stopped rather than retried again
if it repeats. The Ollama recovery request disables further reasoning. The
`stoppedRepetition` result field records whether either stream triggered the
guard.

## SECDA-DSE Hardware Reference

The default Vivado part `xc7z020clg400-1` is the canonical Vivado spelling of
the paper's Zynq-7000 `xc7z020-clg400-1`. SECDA-DSE used Vivado HLS 2019.2, a
5.00 ns (200 MHz) clock constraint, and reported a 3.950 ns estimated critical
path for its evaluated accelerator. That delay, its utilization
(BRAM_18K 6/280, DSP48E 3/220, FF 993/106,400, LUT 1,113/53,200), and its
0–2,060-cycle latency/II are reference results from that accelerator, not
general hard limits for ResBench.

Behavioral simulation runs until the testbench calls `$finish`, and ResBench
checks the XSim `simulate.log` for the final `All tests passed` marker. This
allows longer exhaustive testbenches, such as ID 5's 256 input pairs, to finish.

### Examples

```bash
cd Evaluation/ResBench

# Preprocess dataset
make preprocess_dataset
make preprocess_dataset_noconstraints
make PREPROCESS_SEED=123 preprocess_dataset
make PREPROCESS_SEED=123 preprocess_dataset_noconstraints

# Evaluate all 56 problems with GPT-4o (1 iteration each)
make MODEL=gpt-4o run_llm_eda_resbench

# Evaluate using prompts without embedded constraints
make MODEL=gpt-4o DATASET_VARIANT=noconstraints run_llm_eda_resbench

# Evaluate the first eight designs with the versioned RTL template (default)
make MODEL=qwen3.6:35b-a3b ID_START=1 ID_END=8 ITER=1 run_llm_eda_resbench

# Increase the output-token budget, including reasoning tokens
make MODEL=qwen3.6:35b-a3b MAX_TOKENS=60000 ID_START=1 ID_END=8 run_llm_eda_resbench

# Choose Ollama's lowest supported thinking level (default)
make MODEL=qwen3.6:35b-a3b OLLAMA_THINK_LEVEL=low ID_START=1 ID_END=1 run_llm_eda_resbench

# Run the same range with the legacy inline prompt as a baseline
make MODEL=qwen3.6:35b-a3b USE_PROMPT_TEMPLATES=0 ID_START=1 ID_END=8 run_llm_eda_resbench

# Evaluate a subset with multiple iterations (for statistical significance)
make MODEL=gpt-4o ID_START=1 ID_END=10 ITER=5 run_llm_eda_resbench

# Delete generated designs, Vivado logs, and reports after each iteration
make MODEL=gpt-4o ID_START=1 ID_END=8 CLEAN_OUTPUTS=1 run_llm_eda_resbench

# Evaluate a specific category (e.g., Combinatorial Logic: IDs 1-8)
make MODEL=gemini-2.0-flash-exp ID_START=1 ID_END=8 ITER=3 run_llm_eda_resbench

# Generate CSV results from experiment JSON
make JSON_FILE=exp_gpt-4o_20260318_120000.json generate_csv

# Reorganize results into proper directory structure
make JSON_FILE=exp_gpt-4o_20260318_120000.json reorganize_results
```

### RTL prompt template

ResBench uses one versioned RTL-generation prompt at `Evaluation/ResBench/templates/design_v1.txt`; the dataset supplies each problem's module name, full specification, and module header. The exported reference testbench and XDC remain separate Vivado inputs and are not included in the LLM prompt. Each JSON result records `prompt_mode` and `prompt_template_version` (`design_v1` in template mode; `null` for the legacy prompt).

The toggle can be set for a shell session with `LAMDA_USE_PROMPT_TEMPLATES=0` or overridden per run with `USE_PROMPT_TEMPLATES=0/1` in Make. Direct runner invocations accept mutually exclusive `--no-prompt-templates` and `--use-prompt-templates` flags; an explicit CLI flag takes precedence over the environment variable.

```bash
# Direct runner: use legacy prompt
LAMDA_USE_PROMPT_TEMPLATES=0 python -B Run.py \
  --design_id 1 --model qwen3.6:35b-a3b

# Direct runner: explicitly re-enable the template
python -B Run.py \
  --design_id 1 --model qwen3.6:35b-a3b --use-prompt-templates
```

### Complete Workflow

```bash
cd Evaluation/ResBench

# 1. Preprocess dataset (if constraints changed)
make preprocess_dataset
make preprocess_dataset_noconstraints
make PREPROCESS_SEED=123 preprocess_dataset
make PREPROCESS_SEED=123 preprocess_dataset_noconstraints

# 2. Run evaluation (5 iterations per run)
make MODEL=gpt-4o ID_START=1 ID_END=56 ITER=5 run_llm_eda_resbench
make MODEL=gpt-4o DATASET_VARIANT=noconstraints ID_START=1 ID_END=56 ITER=5 run_llm_eda_resbench

# 3. Convert results to CSV
make JSON_FILE=exp_gpt-4o_20260318_120000.json generate_csv

# 4. Reorganize results for archiving
make JSON_FILE=exp_gpt-4o_20260318_120000.json reorganize_results

# 5. Analyze results
cd Analysis
jupyter notebook ResBench_Plots.ipynb
```

---

## 🔍 Analyzing Results

Results are stored under `Analysis/experiments/`. Use `ResBenchAnalysis.py` to parse, aggregate, and visualize them.

```bash
cd Evaluation/ResBench/Analysis

# Convert JSON to CSV
python -c "
from ResBenchAnalysis import PostProcessor
PostProcessor.json_to_csv('exp_results.json', 'full_results.csv')
PostProcessor.compress_csv('full_results.csv', 'summary_results.csv')
"

# Generate visualizations
jupyter notebook ResBench_Plots.ipynb
```

The notebook produces category-level bar plots, box plots, and pass-rate heatmaps.

---

## 📚 References

```bibtex
@inproceedings{guo2025resbench,
  title={ResBench: A Resource-Aware Benchmark for LLM-Generated FPGA Designs},
  author={Guo, Ce and Zhao, Tong},
  booktitle={Proceedings of the 15th International Symposium on Highly Efficient Accelerators and Reconfigurable Technologies},
  pages={25--34},
  year={2025}
}
```