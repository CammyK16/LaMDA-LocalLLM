# ResBench Prompt Template Implementation Plan

## Purpose

Add reusable, versioned prompts to the ResBench RTL-generation stage, following the template approach already used by `Tests`. The change should improve prompt clarity without altering the benchmark data, reference testbench, constraints, or evaluation semantics.

## Current ResBench behavior

`Evaluation/ResBench/Run.py` has one LLM-generation stage: `_generate_design()` reads a prompt file exported for the selected dataset record, appends the shared `DESIGN_PROMPT`, and makes one LLM request. The response is parsed for the design name and RTL using the existing markers in `utils.py`.

The preprocessor writes three fields into that prompt file:

- `module`
- `Problem`
- `Module header`

It exports the dataset's reference testbench and XDC into separate files in the design-files directory. Vivado later consumes those companion files. They are not currently passed to the LLM and must remain excluded from its prompt; in particular, exposing the reference testbench could leak benchmark verification details.

ResBench therefore needs one RTL-generation template, not the five generation-stage templates used by `Tests`.

## Recommended design decisions

1. **One template for all ResBench problems.** Add `Evaluation/ResBench/templates/design_v1.txt`. The dataset record, rather than a per-design template, supplies each problem's module name, interface, behavioral specification, and any objective text.
2. **Preserve the current dataset contract.** Use the exported prompt content as one clearly delimited authoritative task-data field and pass `--fpga_part` as a separate template value. Preserve all text from `Problem` and `Module header`, including LUT and timing objectives for the constrained dataset variant.
3. **Keep the reference testbench and XDC out of the LLM request.** They remain companion artifacts used by the existing Vivado flow.
4. **Preserve the existing response markers.** Require the exact `// Start Design name`, `// End Design name`, `// Start Verilog Design`, and `// End Verilog Design` lines. The design name and top-level module must match the dataset module identifier.
5. **Use one prompt per request.** Reuse the Tests behavior: template mode renders the template; legacy mode sends the existing inline `DESIGN_PROMPT` with the exported task text. The model never receives both alternatives in the same request.
6. **Keep the initial benchmark protocol deterministic.** Do not add automatic LLM repair/retry in this first rollout. A later repair loop would change call counts, latency, and pass rates; if added, it should be versioned and applied consistently to template and baseline runs.

## Template contract

The template should instruct the model to:

- Produce one self-contained, synthesizable Verilog module for the supplied ResBench task.
- Treat the dataset module name and module header as authoritative. Preserve top-level port names, directions, widths, signedness, parameters, and behavior; do not add, remove, or rename interface signals.
- Preserve the complete `Problem` requirements and numeric objectives. Do not trade away functional behavior to satisfy a resource or timing objective.
- Respect the supplied FPGA part without inventing pins, clocks, resets, or device-specific primitives.
- Use the language subset expected by the current Vivado flow and avoid testbench code, file I/O, delays, or simulation-only behavior in the design.
- Return only the two exact marked sections for design name and RTL, with no Markdown fences or surrounding prose.

Template fields:

| Field | Source | Use |
|---|---|---|
| `task_context` | Existing exported prompt file | Preserve `module`, `Problem`, and `Module header` as authoritative dataset input. |
| `fpga_part` | `args.fpga_part` | State the implementation target without changing the dataset record. |

The runner should also derive the expected module identifier from the exported `module:` field for validation. Prefer a small, tested helper tied to the existing export format rather than asking the model to choose a new module name.

## Implementation work by component

### 1. Shared template rendering

- Extract a pure renderer from `Tests/Run_Test.py` into a shared helper in `utils.py` or a small prompt-template module.
- The helper should accept a template path, values, and required fields; fail clearly for missing fields, missing values, or unresolved placeholders.
- Keep each pipeline's template directory and field contract separate.
- Make the Tests renderer call the shared helper so ResBench does not copy a second renderer implementation. Do not import `Tests/Run_Test.py` from ResBench; it is a pytest runner with unrelated EDA/test imports.

### 2. ResBench template and runner

- Add `Evaluation/ResBench/templates/design_v1.txt` with the contract above.
- Add a prompt-building method to `ResBenchPipeline` that renders `task_context` and `fpga_part` in template mode and uses the existing `DESIGN_PROMPT` in legacy mode.
- Keep the existing LLM client and generation parameters unchanged.
- Before writing a design file or launching Vivado:
  - Require all four literal response markers.
  - Extract the design name and require it to match the dataset's expected module identifier.
  - Extract the RTL and verify it declares the expected top module exactly once.
  - Surface a generation/extraction failure as a generation-stage failure; do not let an invalid response proceed to simulation.
- Keep the existing testbench and XDC export/loading behavior unchanged.

### 3. Toggle and Makefile

- Add mutually exclusive `--use-prompt-templates` and `--no-prompt-templates` options to `Evaluation/ResBench/Run.py`.
- Reuse `LAMDA_USE_PROMPT_TEMPLATES` as the environment default, with the explicit CLI option taking precedence. Default to enabled, consistent with `Tests`.
- Add a validated `USE_PROMPT_TEMPLATES` Make variable to `Evaluation/ResBench/Makefile` and forward the selected mode to each `Run.py` invocation in the design/iteration loops.
- Keep the existing legacy prompt available only as an explicit baseline option. Do not copy the full template wording into a second inline prompt.

### 4. Experiment provenance and documentation

- Record prompt mode and template version in every result entry in the ResBench experiment JSON. Extend the result logger additively and ensure JSON-to-CSV/reorganization workflows preserve the new fields.
- Update `Evaluation/ResBench/README.md` with the template location, toggle behavior, and an example invocation.
- Update `CONFIGURATION.md` to describe the shared environment variable and ResBench CLI/Make options.
- Once implemented, update the `.agents` pipeline findings and template proposal to reflect ResBench support.

## Validation plan

### Unit tests

Add focused tests for:

- Required placeholder rendering and failures for missing/unresolved values.
- CLI-over-environment precedence and default-enabled behavior.
- The rendered prompt containing the exact exported task context and target FPGA part.
- The prompt not containing the companion reference testbench or XDC contents.
- Response-marker checks, module-name agreement with the dataset, and top-module validation.
- Result metadata recording the template mode/version.

Mock the LLM and Vivado in these tests; prompt tests must not invoke an EDA tool or make network requests.

### Smoke and benchmark comparison

1. Run a small, representative design in both constrained and no-constraints dataset variants.
2. Keep model, sampling parameters, dataset version/seed, and FPGA part fixed between template and legacy-baseline runs.
3. Confirm the RTL is extracted under the expected module name, the reference testbench/XDC are still selected by Vivado, and the normal simulation-to-synthesis/implementation gating is unchanged.
4. Compare extraction/compile success, functional verification, synthesis/implementation outcomes, resource/timing constraints, token count, and LLM time.
5. Only after the smoke comparison passes, evaluate a larger fixed ID range and multiple iterations. Store template version in results so later comparisons remain attributable.

## Acceptance criteria

- ResBench uses the new template by default and the legacy prompt only when explicitly selected.
- The LLM receives task data and the target part, but not the dataset's reference testbench or XDC.
- Missing markers, a mismatched design name, or a mismatched top module fail before Vivado runs and are reported as generation failures.
- Existing dataset variants, reference verification assets, result calculations, and EDA stage gates retain their behavior.
- Template mode/version is present in results and the documented toggle works through both direct CLI and Makefile invocations.
- Unit tests and the smoke run pass without making external LLM requests in the automated test suite.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Template loses a dataset objective or changes the interface | Insert the full exported task context unchanged; validate the generated name/top module against the dataset record. |
| Reference testbench leaks into the prompt | Pass only the exported prompt content and FPGA part; add a test asserting sidecar contents are absent. |
| Template and legacy prompt drift | Keep legacy mode as a baseline only, use the existing shared `DESIGN_PROMPT`, and record which mode/version produced every result. |
| Different retry behavior skews benchmark comparisons | Keep one generation attempt in the initial rollout; version any future repair policy. |
| Shared renderer refactor changes Tests behavior | Preserve its existing required-field contracts and run the current prompt-template tests after extraction. |
| Additional result fields disrupt CSV tooling | Add fields compatibly and test JSON conversion/reorganization with old and new result entries. |
