# Local LLM and FPGA Pipeline Findings

## Scope and summary

This note traces the current local-model request path and how LLM outputs are consumed by the `Tests` and `Evaluation` pipelines. It assumes the selected model is `qwen3.6:35b-a3b`.

The local model is reached through Ollama's OpenAI-compatible chat-completions API. The client sends one system message and one user message, streams the response, and returns generated text to pipeline-specific extraction code. The `Tests` pipeline renders stage-specific prompts from `Tests/templates/`, while ResBench renders its RTL prompt from a versioned template; both retain an explicit legacy-prompt mode.

The model name alone does not select local Ollama: configure `LLM_PROVIDER=ollama` (or use an `ollama/` or `ollama:` model prefix). The repository's [local LLM setup guide](../LOCALLLM.md) uses the explicit provider setting.

## Local model connection

### Provider and request path

1. `LLMClient` selects a provider from `LLM_PROVIDER`, or infers it from the model name. An unprefixed Qwen name falls through to the OpenRouter provider unless the provider is explicitly set. (`LLMClient.py`, provider resolution: [lines 32-57](../LLM_Interface/LLMClient.py#L32))
2. Ollama mode uses `OLLAMA_BASE_URL`, then `LLM_BASE_URL`, then `http://127.0.0.1:11434/v1`; the client appends `/v1` if needed and supplies `"ollama"` as the default placeholder API key. (`LLMClient.py`, [lines 93-112](../LLM_Interface/LLMClient.py#L93))
3. Generation uses OpenAI-compatible chat completions with `system` and `user` messages, streaming enabled, and the caller's `max_tokens`, `temperature`, and `top_p`. (`LLMClient.py`, [lines 124-148](../LLM_Interface/LLMClient.py#L124))
4. With Ollama, `OLLAMA_THINK` selects `reasoning_effort="medium"` or `"none"`. Reasoning deltas are recorded separately from `delta.content`; pipeline artifact extraction operates on the content text. The reported token count for this API path is a whitespace-word count, not the model tokenizer's count. (`LLMClient.py`, [lines 143-171](../LLM_Interface/LLMClient.py#L143))

The local setup guide warns that Ollama's default context length may be too small for reasoning and RTL generation, recommends configuring a larger service context, and notes that `max_tokens` includes reasoning. Context capacity is an Ollama service setting; it is not set by the prompt template itself. See [LOCALLLM.md](../LOCALLLM.md).

### Prompt and extraction contract

The shared system prompt asks the model to act as an FPGA/Verilog/Python expert and prioritize precise syntax and semantics. The legacy shared design prompt asks for a design name and Verilog body between literal markers, requires the top module name to match the design name, and includes a short block-formatting example. Tests templates provide stage-specific contracts, while the ResBench template provides the benchmark-specific RTL contract. Both use the shared renderer in [utils.py](../utils.py); see the [Tests design template](../Tests/templates/design_v1.txt) and [ResBench design template](../Evaluation/ResBench/templates/design_v1.txt).

The pipelines rely on response markers as a machine-readable contract:

| Generated item | Required markers |
|---|---|
| Design name | `// Start Design name` / `// End Design name` |
| RTL | `// Start Verilog Design` / `// End Verilog Design` |
| Testbench | `// Start Verilog Testbench` / `// End Verilog Testbench` |
| Python checker | `// Start Python Checker` / `// End Python Checker` |
| XDC constraints | `// Start Constraints` / `// End Constraints` |
| Recommendations | `// Start Recommendation` / `// End Recommendation` |

`extract_script` extracts between markers, strips outer Markdown code fences, and has a fallback for Verilog that searches from the first `module ` through the last `endmodule`. The fallback applies to `.v` and `.sv` output files, not checker or XDC files. Design-name parsing expects the name on the line after its start marker. Missing required markers therefore remain a failure mode even when the code itself is valid. ([utils.py](../utils.py#L57), [lines 87-144](../utils.py#L87))

## Pipeline flow

### `Tests`

`Tests/Run_Test.py` is a pytest-based staged pipeline. It uses five stage-specific files under [Tests/templates/](../Tests/templates/) by default; `LAMDA_USE_PROMPT_TEMPLATES` or the `--use-prompt-templates` / `--no-prompt-templates` CLI flags choose between these files and the legacy inline prompt strings. The CLI overrides the environment variable. The Makefile passes the selected mode through as a CLI flag. The class tests cover:

1. Generate RTL from `Tests/example_prompt.txt`, using `design_v1.txt` or the legacy `DESIGN_PROMPT`. In template mode the response must contain the name and RTL markers. The design step makes up to two attempts while looking for the expected response structure, then validates that the extracted module name agrees with the design-name marker.
2. Generate a self-checking testbench from the RTL and original specification, using `testbench_v1.txt` or the legacy prompt.
3. Generate a Python checker from the testbench, design, and original specification, using `checker_v1.txt` or the legacy prompt. The generated Python is syntax-parsed before it is accepted.
4. Generate XDC constraints from the RTL and original specification, using `constraints_v1.txt` or the legacy prompt.
5. Run Vivado behavioral simulation and require `All tests passed` in its log.
6. Run synthesis.
7. Run implementation.
8. Parse implementation reports and Vivado logs.
9. Generate recommendations from parsed report JSON, using `recommendations_v1.txt` or the legacy prompt.

See the staged flow in [Tests/Run_Test.py](../Tests/Run_Test.py#L208) and the CLI/pytest entry point at [line 488](../Tests/Run_Test.py#L488).

The testbench template specifies `1ns/1ps`, a testbench top named `<design_name>_tb`, input/output logging to `logic_sim.txt` in hex, a finite stimulus process, and no VCD generation. It also requires self-checks and the exact simulation success text. The checker template specifies a `<design_name>_checker` function accepting the simulator text file and `verbose`, handling pipeline-cycle alignment, hex, overflow/underflow, and simulator X values. The constraints template requests only clock information present in the original specification. ([Tests/templates/testbench_v1.txt](../Tests/templates/testbench_v1.txt), [checker template](../Tests/templates/checker_v1.txt), [constraints template](../Tests/templates/constraints_v1.txt))

The checker is generated and saved, but the staged pipeline does not call it as part of the listed simulation steps. Simulation acceptance is based on the Vivado log check for `All tests passed`. The testbench must therefore drive the simulation and produce that success indication. The tests also record prompt/response artifacts and reasoning when debug logging is enabled. ([Tests/Run_Test.py](../Tests/Run_Test.py#L118), [simulation check](../Tests/Run_Test.py#L315), [PipelineLogger](../utils.py#L264))

There was a concrete prompt/harness gap: the legacy inline testbench prompt requested finite stimulus and hex logging but did not explicitly require printing `All tests passed`, while [`check_simulation_passed`](../utils.py#L202) searches for that exact phrase. The new testbench template now states this runner contract. Both checker prompts currently ask to replace output `X` values with zero; that may conceal invalid DUT outputs, so any stricter unknown-state policy should be an intentional, separately evaluated behavior change.

Vivado simulation uses the generated design name as the project/top RTL name and `<design_name>_tb` as the simulation top. It adds an XDC file if one exists. Synthesis and implementation then operate on the design/project and emit reports. ([Vivado.py](../EDA_Interface/Vivado.py#L62), [lines 101-167](../EDA_Interface/Vivado.py#L101))

### `Evaluation/Custom`

The custom pipeline takes a user prompt from `Evaluation/Custom/example_prompt.txt` and uses the same shared design prompt and the same general four LLM-generated artifacts as `Tests`: RTL, testbench, checker, and constraints. It then runs simulation, synthesis, implementation, parses reports/logs, and asks the model for recommendations. ([Evaluation/Custom/Run.py](../Evaluation/Custom/Run.py#L38), [design generation](../Evaluation/Custom/Run.py#L169), [stage orchestration](../Evaluation/Custom/Run.py#L108))

Unlike the `Tests` pytest flow, this runner is a single orchestration method and proceeds to synthesis and implementation after simulation whether or not its simulation check passes. Its generation prompts and marker extraction are embedded in `Run.py`, rather than imported from a central prompt-template facility. ([Evaluation/Custom/Run.py](../Evaluation/Custom/Run.py#L108), [EDA stages](../Evaluation/Custom/Run.py#L301))

### `Evaluation/ResBench`

ResBench generates RTL only. The preprocessor exports the dataset's `module`, `Problem`, and `Module header` fields into the LLM prompt file, and exports any testbench and clock constraint to separate companion files. The runner inserts only the prompt file and FPGA part into `design_v1.txt`; it does not include either companion artifact in the LLM request. The `LAMDA_USE_PROMPT_TEMPLATES` environment variable or the `--use-prompt-templates` / `--no-prompt-templates` CLI flags select template mode, enabled by default. ([ResBenchPreprocessing.py](../Evaluation/ResBench/Dataset/Preprocessed/ResBenchPreprocessing.py#L205), [prompt export](../Evaluation/ResBench/Dataset/Preprocessed/ResBenchPreprocessing.py#L227), [template](../Evaluation/ResBench/templates/design_v1.txt))

The runner validates the four exact response-marker lines and requires both the design name and sole top-level module to match the dataset module identifier before writing RTL or launching Vivado. Invalid generation is recorded as a generation-stage failure. Synthesis and implementation are attempted only if simulation passes; each JSON result records prompt mode and template version alongside the existing model, token, timing, EDA, and constraint metrics. The legacy prompt remains available explicitly for baseline comparisons. ([Evaluation/ResBench/Run.py](../Evaluation/ResBench/Run.py), [results logging](../Evaluation/ResBench/Analysis/ResBenchAnalysis.py))

ResBench prompt data can include a module interface, natural-language behavior and objectives, and timing/resource constraints. The preprocessing code can append LUT and timing objectives to the `Problem` text, so a reusable template must preserve these as task data rather than overwrite or paraphrase away their exact thresholds. ([ResBenchPreprocessing.py](../Evaluation/ResBench/Dataset/Preprocessed/ResBenchPreprocessing.py#L145))

## Implications for template design

- Templates must preserve each runner's artifact markers and naming assumptions; syntactically valid code with absent markers can still fail extraction.
- The RTL template should treat the module header and explicit port contract as authoritative. The actual generated name must agree with the extracted design name and downstream Vivado filenames/tops.
- Behavioral details such as cycle latency, reset/clock behavior, signedness, and overflow need explicit slots because they affect both RTL correctness and the testbench/checker.
- Testbench, checker, XDC, and recommendation generation are distinct tasks with different output languages and contracts; they should not share one monolithic “write the whole project” prompt.
- Keep copied prompt contracts synchronized: the test and custom-evaluation paths define similar prompts independently, and currently the testbench success-text requirement is not stated in the prompt.
- ResBench's existing testbench and constraints are exported separately from the design prompt. Its template preserves that separation and avoids leaking reference answers into the model prompt.
- Qwen receives ordinary system/user chat messages through the current client. Both pipelines render plain text into those existing messages; no special model-side template syntax is required by this code path. Custom Evaluation remains on its current inline prompts.

See [Qwen Template Proposal](qwen-template-proposal.md) for implementation options, recommended rollout, and the full template-content checklist.

## Source map

- Local model setup and context length: [LOCALLLM.md](../LOCALLLM.md)
- Provider selection and Ollama request construction: [LLMClient.py](../LLM_Interface/LLMClient.py)
- Shared prompts, extraction, simulation check, and debug logging: [utils.py](../utils.py)
- Staged test generation and validation: [Tests/Run_Test.py](../Tests/Run_Test.py)
- Custom prompt-to-EDA pipeline: [Evaluation/Custom/Run.py](../Evaluation/Custom/Run.py)
- ResBench export, generation, and metrics: [ResBenchPreprocessing.py](../Evaluation/ResBench/Dataset/Preprocessed/ResBenchPreprocessing.py), [Run.py](../Evaluation/ResBench/Run.py)
- Vivado project and simulation/synthesis/implementation flow: [Vivado.py](../EDA_Interface/Vivado.py)
