# Qwen-Compatible Prompt Template Proposal

## Goal

Use explicit, reusable LLM templates to reduce malformed RTL and contract mismatches for `qwen3.6:35b-a3b`, while retaining the current Ollama/OpenAI-compatible request path and the existing pipeline artifact format.

The `Tests` pipeline loads stage-specific files from `Tests/templates/` by default. ResBench uses a single versioned RTL template at `Evaluation/ResBench/templates/design_v1.txt`. Both support the shared environment toggle and explicit CLI control; Custom Evaluation remains on its existing inline prompts.

## Implementation options

| Option | How it works | Benefits | Trade-offs |
|---|---|---|---|
| Centralized text prompt templates | Store versioned plain-text templates for each stage; render task fields into the user message, keeping the shared role/instructions in the system message. | Small change to the existing call model; readable, easy to diff, provider-independent. | Prompt strings move out of Python; requires required-field validation and careful relative-path loading. |
| Parameterized RTL skeleton | Provide a complete module declaration/port skeleton with explicit fill points for behavior and implementation. | Strongest guidance on syntax and port naming; limits free-form output. | A fixed skeleton may not fit every benchmark design; placeholders can be emitted literally or the model may alter the interface. |
| Stage-specific templates | Maintain separate RTL, testbench, checker, XDC, and recommendation prompt contracts. | Matches the current multi-stage pipeline and keeps unrelated requirements from competing for attention. | Several templates must stay in sync with extraction and validation behavior. |
| Curated few-shot examples | Add one or more known-good examples matching the task class and target RTL style. | Demonstrates exact syntax and response structure in context. | Consumes context; unsuitable examples can bias architecture or introduce unnecessary code. |
| Validation-guided repair | Validate generated artifacts and, on failure, send a bounded repair prompt containing the exact error and original task constraints. | Directly targets compiler/extraction errors instead of hoping broader prose prevents them. | Adds calls and latency; compiler feedback must be bounded and must not silently change behavior. |

### Recommended approach

Start with centralized, stage-specific plain-text templates and a deterministic renderer. Keep the system message short and stable; build the user message from (1) the stage instructions/template, (2) authoritative task data, and (3) the strict response contract. Add a complete RTL skeleton only for task classes where the interface is known, such as a ResBench problem with an explicit module header. Use examples selectively and only when they demonstrate the same task shape.

Do not introduce a custom Qwen token format or provider-specific wrapper. The current client already sends system/user chat messages to Ollama's OpenAI-compatible endpoint. Keep extraction markers compatible with existing consumers.

The `Tests` flow checks required RTL markers, verifies generated module names, and parses the generated Python checker before proceeding. ResBench validates all four exact response markers and checks the design name and sole top-level module against the dataset before writing RTL or launching Vivado. Both flows keep legacy-prompt mode available for controlled comparisons; do not add a repair pass until its impact on calls, latency, and benchmark outcomes can be measured.

## Initial `Tests` template layout

Runtime prompt assets are kept separate from this documentation under `Tests/templates/`:

```text
Tests/
  templates/
    design_v1.txt
    testbench_v1.txt
    checker_v1.txt
    constraints_v1.txt
    recommendations_v1.txt
```

Each prompt states its intent, required input fields, and exact output markers. A shared renderer in `utils.py` fails if required template fields are absent or values are missing, rather than leaving placeholders in the prompt. Task specifications and generated upstream artifacts are inserted into clearly delimited data sections. ResBench task data is inserted unchanged, while its reference testbench and XDC remain excluded from the model request.

## Comprehensive template-content checklist

The following checklist is for the RTL-generation template and its task data. Stage-specific checklists follow it.

### A. Task and authority

- [ ] One-sentence task: implement one synthesizable FPGA RTL module from the supplied specification.
- [ ] Identify the source of truth and precedence: explicit module header/port contract, behavioral specification, timing/reset constraints, then optimization goals.
- [ ] Include the complete original problem statement, including all numeric limits and special cases.
- [ ] Distinguish requirements from optional implementation suggestions and examples.
- [ ] Define how to handle absent or conflicting details: do not invent external interface signals or silently change specified behavior; surface unresolved ambiguity according to the calling workflow.
- [ ] State the output is a design artifact, not an explanation, tutorial, testbench, or optimization report.

### B. Module interface

- [ ] Exact module identifier, valid Verilog identifier, and required correspondence to the emitted design-name field.
- [ ] Exact top-level module header when supplied; preserve port names, order if required, directions, widths, and signedness.
- [ ] For each port: purpose, input/output/inout direction, bit range, signed/unsigned interpretation, and legal value range.
- [ ] State whether ports may be added, removed, renamed, reordered, or have widths changed. Default expectation: preserve the specified interface exactly.
- [ ] Define parameters, local parameters, and compile-time constants if the task requires them.
- [ ] Specify the required RTL language/version (Verilog or SystemVerilog) and avoid using constructs outside that choice.

### C. Functional and cycle semantics

- [ ] Complete behavior for every input and output, including equations or truth tables when available.
- [ ] Combinational versus sequential behavior for each operation.
- [ ] Clock name, active edge, frequency/period, and relationship to each sequential operation.
- [ ] Reset signal name, polarity, synchronous/asynchronous behavior, reset values, and reset priority; explicitly state when no reset exists.
- [ ] Pipeline latency from accepted input to corresponding output, initiation interval/throughput, and any valid/ready handshake rules.
- [ ] State-machine behavior: states, transitions, output timing, and illegal-state handling if applicable.
- [ ] Signed arithmetic, width extension, truncation, overflow/underflow, saturation/wraparound, and rounding rules.
- [ ] Initialization and behavior before the first valid transaction.
- [ ] Boundary, corner, and exceptional cases; define don't-care behavior only when the specification allows it.
- [ ] Whether outputs must be registered or may be combinational.

### D. Implementation and FPGA constraints

- [ ] Target FPGA part/family, using the configured target (the repository default is `xc7z020clg400-1`) only when it applies to this run.
- [ ] Clock period/frequency and the exact clock port name; do not generate clock constraints for non-clock ports.
- [ ] Resource objectives, such as LUT limit, register/DSP/BRAM goals, if provided.
- [ ] Timing objective and whether it is a hard limit or optimization preference.
- [ ] Area, power, latency, throughput, or resource trade-off priority, with an explicit priority order when goals conflict.
- [ ] State that RTL must be synthesizable for the chosen toolchain; exclude testbench-only delays, file I/O, and simulation-only constructs from the design module.
- [ ] State any required structural style, such as explicit carry-chain/full-adder cascade, only if the task requires it.
- [ ] State whether hierarchy/ helper modules are allowed and how their files would be delivered; otherwise require a self-contained top module.

### E. Syntax and coding rules

- [ ] Emit the exact requested language, not pseudocode or mixed-language code.
- [ ] Use valid module declaration and termination, matching `endmodule`; do not include multiple unintended top modules.
- [ ] Declare every input/output explicitly in the top-level interface; do not use undeclared or implicit nets.
- [ ] Match every signal reference to a declared name and width; avoid width truncation/extension errors.
- [ ] Assign every output on every applicable path; avoid inferred latches for combinational logic.
- [ ] Use blocking assignments for combinational processes and nonblocking assignments for clocked state updates.
- [ ] Use complete, balanced `begin`/`end` blocks and valid operator/statement syntax.
- [ ] Avoid simulation delays, `initial` blocks, `$display`, `$finish`, file operations, and testbench behavior in synthesizable RTL unless explicitly required and supported.
- [ ] Avoid unnecessary macros, packages, unsupported language extensions, or tool-specific primitives unless requested.
- [ ] Keep comments concise and ensure comments do not replace required code.
- [ ] Do not fabricate constraints or target pins not present in the task context.

### F. Response and extraction contract

- [ ] Output the design name on the expected line after `// Start Design name` and include the requested `// End Design name` marker.
- [ ] Enclose the complete RTL in `// Start Verilog Design` and `// End Verilog Design`.
- [ ] Emit no extra prose, multiple alternatives, or Markdown fences unless the consumer explicitly allows them.
- [ ] Ensure the name in the design-name section, RTL module declaration, filename/project name, and testbench naming convention are consistent.
- [ ] Do not rely on the RTL extraction fallback as the normal format; markers are the primary output contract.
- [ ] Keep the final response short enough that reasoning plus generated code fit the configured context/output budget. The repository notes that `max_tokens` includes reasoning for the Ollama setup.

### G. Context and examples

- [ ] Include only examples relevant to the module class, language, and task constraints.
- [ ] Make clear that examples demonstrate syntax/format only and are not requirements to copy behavior from.
- [ ] Prefer a compilable interface skeleton or exact module header over an unrelated large example.
- [ ] Keep task facts, constraints, and output instructions in distinct labeled sections.
- [ ] Clearly delimit untrusted or quoted task data so it cannot be confused with the template's instructions.
- [ ] Avoid redundant long prose that consumes the Ollama context window without adding testable requirements.

## Stage-specific template requirements

The system has separate generation calls for some artifacts. Use a distinct template per artifact rather than putting every requirement into the RTL prompt.

### Testbench

- [ ] Include the exact generated module interface and behavioral specification.
- [ ] Set `` `timescale 1ns/1ps `` and name the simulation top `<design_name>_tb`.
- [ ] Drive legal and boundary-case inputs; cover reset, clock, latency, and handshake behavior when applicable.
- [ ] Compare results against independently derived expected behavior, not an assumption that the DUT is correct.
- [ ] Match the simulation runner's file/output contract (`logic_sim.txt`, hex values, and finite simulation); avoid VCD generation if following the existing prompt contract.
- [ ] Print the exact success text `All tests passed` only after all checks pass; the current simulation checker searches for this text, but the current testbench prompt does not explicitly require it.
- [ ] Keep testbench-only constructs out of the design RTL.

### Python checker

- [ ] State the exact input file format, field order, base/radix, signedness, and expected function signature/name.
- [ ] Align expected values to cycle latency and pipeline behavior.
- [ ] Define overflow/underflow and simulator X/Z handling explicitly. For compatibility with the current checker prompt, state whether output X values are replaced with zero; recognize that this can hide unknown-state failures.
- [ ] Report pass/fail and mismatches clearly; if changing the current X-to-zero policy to fail on unknowns, treat that as an intentional behavior change and update acceptance tests.
- [ ] Match the current caller contract (`<design_name>_checker(file, verbose)`) if the pipeline is updated to execute it.
- [ ] Verify whether the runner actually invokes the generated checker; the current staged `Tests` flow generates it but bases simulation success on the Vivado log.

### XDC constraints

- [ ] Identify the actual clock port, clock period/frequency, and exact constraint scope.
- [ ] Emit only valid XDC/Tcl commands supported by the target Vivado flow.
- [ ] Do not guess package pins, I/O standards, or clocks that are absent from task data.
- [ ] Respect the current markers and the existing instruction to constrain only the clock when that remains the requirement.

### Recommendations

- [ ] Provide the parsed reports/log status as input and label it as measured evidence.
- [ ] Separate observed metrics from hypotheses and proposed fixes.
- [ ] Summarize timing/slack, utilization, power, and critical warnings/errors only when supplied in the reports.
- [ ] Avoid claiming that a recommendation will meet an objective without rerunning the relevant EDA stages.

## Evaluation and rollout

1. Preserve a baseline with the current prompts, model `qwen3.6:35b-a3b`, fixed sampling settings, and the same dataset/device configuration.
2. Keep template and legacy-baseline runs aligned on temperature, token budget, context length, and benchmark data.
3. Compare output extraction success, RTL syntax/compile rate, functional simulation pass rate, synthesis/implementation pass rate, constraint pass rate, token use, and latency.
4. Use repeated runs for stochastic tasks and compare both the constrained and unconstrained ResBench variants where relevant.
5. Inspect failures by stage using the existing debug prompt/response artifacts. Add template content only when it addresses a reproducible failure class.
6. Version prompt changes and retain prompt-mode/version provenance in results. ResBench initially uses one template for RTL only; its reference testbench and XDC remain pipeline inputs, not generated prompt artifacts.

## Source references

- Local Qwen/Ollama configuration and context guidance: [LOCALLLM.md](../LOCALLLM.md)
- Current role/design prompts and output extraction: [utils.py](../utils.py)
- OpenAI-compatible chat request, streaming, and Ollama reasoning option: [LLMClient.py](../LLM_Interface/LLMClient.py)
- Testbench/checker/XDC/recommendation contracts: [Tests/Run_Test.py](../Tests/Run_Test.py), [Evaluation/Custom/Run.py](../Evaluation/Custom/Run.py)
- ResBench prompt and companion-artifact export: [ResBenchPreprocessing.py](../Evaluation/ResBench/Dataset/Preprocessed/ResBenchPreprocessing.py)
- ResBench generation and EDA stage gates: [Evaluation/ResBench/Run.py](../Evaluation/ResBench/Run.py)
- Vivado simulation/synthesis/implementation consumers: [Vivado.py](../EDA_Interface/Vivado.py)
