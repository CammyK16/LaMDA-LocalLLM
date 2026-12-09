"""Lightweight pytest pipeline tests with one test item per pipeline step."""

import argparse
import ast
from contextlib import contextmanager
import glob as glob_mod
import json
import os
import re
import sys
import tempfile
import time

import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from EDA_Interface.Vivado import VivadoInterface
from Evaluation.ResBench.Analysis.ResBenchAnalysis import ReportParser
from LLM_Interface.LLMClient import LLMClient
from utils import (
    DEFAULT_FPGA_PART,
    SYSTEM_PROMPT,
    DESIGN_PROMPT,
    PipelineLogger,
    check_simulation_passed,
    create_outputs_folder,
    extract_design_info,
    extract_script,
    render_prompt_template,
    resolve_debug_dir,
)


TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROMPT_TEMPLATE_DIR = os.path.join(TESTS_DIR, "templates")
PROMPT_TEMPLATE_FIELDS = {
    "design_v1.txt": {"problem_spec", "fpga_part"},
    "testbench_v1.txt": {"problem_spec", "design_name", "design_content"},
    "checker_v1.txt": {"problem_spec", "design_name", "design_content", "testbench_content"},
    "constraints_v1.txt": {"problem_spec", "design_name", "design_content", "fpga_part"},
    "recommendations_v1.txt": {"parsed_reports"},
}
PROMPT_PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")

TESTBENCH_PROMPT = (
    "Considering the input design, provide these outputs, using these markers in the response: "
    "Verilog testbench: start marker '// Start Verilog Testbench', end marker '// End Verilog Testbench'. "
    "Please add timescale 1ns/1ps at the beginning of the testbench. "
    "Top module name must be the same as the design name + '_tb'. "
    "For each test case, save inputs and outputs in a text file named 'logic_sim.txt' as hex values. "
    "Stop the simulation after the last test case. "
    "Declare every variable, expected value, and loop counter at module scope; use integer i; "
    "for (i = 0; ...) rather than for (int i = 0; ...). For 1-bit values use 1'b0 or 1'b1; "
    "never use zero-width literals such as 0'b0. "
    "Compute expected outputs with declared, correctly sized variables; derive carry from the widened result, "
    "not the whole sum. Use + and %h formatting, not invented $add or $hex functions. "
    "Store the single $fopen result in an integer file handle and pass it to $fdisplay/$fclose. "
    "Use only Verilog file system tasks: $fopen, $fdisplay or $fwrite, and $fclose. Use $fdisplay for one row per test vector; "
    "never use C-style file I/O or $fprintf, which is not a Verilog system task. "
    "The runner compiles .v as Verilog, not SystemVerilog: use reg for procedurally driven testbench "
    "signals and wire for DUT outputs; never use SystemVerilog-only logic or string types. "
    "Keep each stimulus within its input's width and signedness, using explicitly sized literals. "
    "For example, a 4-bit unsigned input accepts 0-15; do not drive 20 (5'h14) into it. "
    "Use valid in-range values to test boundary behavior. Declare every variable at module scope, "
    "before procedural blocks; do not declare variables inside initial, always, or nested blocks. "
    "For every vector, compute expected outputs from the specification and compare directly against "
    "the DUT outputs with case inequality (!==), so X/Z outputs fail. Do not reopen, parse, or count "
    "logic_sim.txt to claim verification; it is only an output log. Print 'All tests passed' only "
    "when every actual output comparison succeeds. "
    "Do not use dump .vcd file generation. "
    "Define variables outside processes. Run clock only during the stimuli process, not forever "
    "The syntax of the top module is module module_name_tb();"
)

CHECKER_PROMPT = (
    "Considering the input testbench, provide these outputs, using these markers in the response: "
    "Python checker: start marker '// Start Python Checker', end marker '// End Python Checker'. "
    "These are immutable literal delimiter lines: copy them exactly with the // prefixes. Do not use "
    "# comments instead, change the marker text, or insert the design name into a marker. Put only "
    "the checker function between the exact markers; no Markdown fences or surrounding prose. "
    "Python has to manage any delay from registers (for example, if there is a pipeline stage, the results "
    "associated to the i-th input appear at i+1-th clock cycle). "
    "Data from the simulator are in hex format. "
    "Please manage overflow and underflow of the data. "
    "Python has to manage X states from the simulator properly to avoid data conflicts: "
    "If an 'X' state is found in the output, replace it with 0. "
    "Do the checks and report the results in the console if 'verbose' is set to True. "
    "If a computing error is found, do not interrupt the execution of the checker. "
    "Count mismatches and uncheckable rows as failures; never report overall success if any row was not checked. "
    "The function name must be the same as the design name + '_checker'. "
    "This function take two arguments: first is the text file and second is the argument 'verbose'. "
    "Please do not include any main in this python file."
)

CONSTRAINTS_PROMPT = (
    "Considering the input design, provide these outputs, using these markers in the response: "
    "Constraints file (.xdc): start marker '// Start Constraints', end marker '// End Constraints'. "
    "Only clock information. No comments in the constraints file. "
    "Use the specified period when available; otherwise constrain an existing clock to 5.000 ns (200 MHz). "
    "If the design has no clock port, return an empty constraints section. Do not invent a clock."
)

RECOMMENDATION_PROMPT = (
    "Considering the implementation reports, summarize key insights and provide possible optimization suggestions. "
    "start marker '// Start Recommendation', end marker '// End Recommendation'. "
    "Please summarize the timing, utilization, power and log status. "
    "If any problems are found (e.g. negative slack, critical warnings), suggest fixes."
)


def _parse_bool_env(name, default=False):
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def _parse_prompt_templates_toggle(value, source):
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(
        f"{source} must be one of: 1, 0, true, false, yes, no, on, off."
    )


def _prompt_templates_default():
    raw = os.getenv("LAMDA_USE_PROMPT_TEMPLATES")
    if raw is None:
        return True
    return _parse_prompt_templates_toggle(raw, "LAMDA_USE_PROMPT_TEMPLATES")


def _render_prompt_template(template_name, **values):
    required_fields = PROMPT_TEMPLATE_FIELDS.get(template_name)
    if required_fields is None:
        raise ValueError(f"Unknown prompt template: {template_name}")

    template_path = os.path.join(PROMPT_TEMPLATE_DIR, template_name)
    return render_prompt_template(template_path, values, required_fields)


def _require_response_markers(content, markers, artifact_name):
    missing_markers = [marker for marker in markers if marker not in content]
    if missing_markers:
        raise ValueError(
            f"{artifact_name} response is missing required markers: "
            f"{', '.join(missing_markers)}"
        )


def _validate_verilog_module(source, expected_module, artifact_name):
    module_names = re.findall(
        r"(?m)^\s*module\s+([A-Za-z_][A-Za-z0-9_$]*)\b", source
    )
    if module_names.count(expected_module) != 1:
        raise ValueError(
            f"{artifact_name} must declare exactly one module named "
            f"{expected_module}; found: {', '.join(module_names) or 'none'}"
        )


def _validate_verilog_file(path, expected_module, artifact_name):
    with open(path, "r", encoding="utf-8") as verilog_file:
        _validate_verilog_module(
            verilog_file.read(), expected_module, artifact_name
        )


def _validate_python_file(path):
    with open(path, "r", encoding="utf-8") as python_file:
        source = python_file.read()
    try:
        ast.parse(source, filename=path)
    except SyntaxError as exc:
        raise ValueError(
            f"Generated Python checker has invalid syntax at line {exc.lineno}: {exc.msg}"
        ) from exc


def _build_stage_prompt(template_name, use_templates, legacy_prompt, **values):
    if use_templates:
        return _render_prompt_template(template_name, **values)
    return legacy_prompt


def _runtime_config():
    return {
        "model": os.getenv("TEST_MODEL") or os.getenv("LLM_MODEL", "gpt-4o"),
        "max_tokens": int(os.getenv("TEST_MAX_TOKENS", "30000")),
        "temperature": float(os.getenv("TEST_TEMPERATURE", "1.0")),
        "top_p": float(os.getenv("TEST_TOP_P", "1.0")),
        "fpga_part": os.getenv("TEST_FPGA_PART", DEFAULT_FPGA_PART),
        "verbose": _parse_bool_env("TEST_VERBOSE", default=False),
        "debug_dir": resolve_debug_dir(TESTS_DIR, "LAMDA_DEBUG"),
        "use_prompt_templates": _parse_prompt_templates_toggle(
            os.getenv("TEST_USE_PROMPT_TEMPLATES", os.getenv("LAMDA_USE_PROMPT_TEMPLATES", "1")),
            "TEST_USE_PROMPT_TEMPLATES or LAMDA_USE_PROMPT_TEMPLATES",
        ),
    }


@contextmanager
def _stage(ctx, stage_label):
    _start(stage_label)
    logger = ctx["logger"]
    logger.record_stage(stage_label, "FAILED")
    stage_started_at = time.perf_counter()
    try:
        yield logger
    except pytest.skip.Exception as exc:
        logger.record_stage(stage_label, "SKIPPED", str(exc))
        raise
    else:
        logger.record_stage(stage_label, "PASSED")
        _passed(stage_label)
    finally:
        logger.record_stage_duration(
            stage_label, time.perf_counter() - stage_started_at
        )


def _start(step_name):
    print(f"[RUNNING] {step_name}")


def _passed(step_name):
    print(f"[PASSED] {step_name}")


def _generate_content_with_metrics(llm_client, logger, stage_label, **request):
    started_at = time.perf_counter()
    token_count = 0
    try:
        content, token_count = llm_client.generate_content(**request)
        return content, token_count
    finally:
        if logger and stage_label:
            logger.record_llm_attempt(
                stage_label, time.perf_counter() - started_at, token_count
            )


def _generate_and_extract(
    llm_client,
    prompt,
    output_file,
    start_marker,
    end_marker,
    logger=None,
    stage_label=None,
    validator=None,
):
    cfg = _runtime_config()

    for attempt in range(2):
        content, _ = _generate_content_with_metrics(
            llm_client,
            logger,
            stage_label,
            prompt=prompt,
            system_prompt=SYSTEM_PROMPT,
            max_tokens=cfg["max_tokens"],
            temperature=cfg["temperature"],
            top_p=cfg["top_p"],
        )
        if logger and stage_label:
            logger.log_llm(
                stage_label, attempt + 1, prompt, content, llm_client
            )

        with tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".txt") as tmp:
            tmp.write(content)
            tmp_path = tmp.name

        try:
            extract_script(tmp_path, output_file, start_marker, end_marker, verbose=False)
            if validator:
                validator(output_file)
            if logger and stage_label:
                logger.log_files(stage_label, [output_file])
            return
        except ValueError:
            if attempt == 1:
                raise
        finally:
            os.unlink(tmp_path)


def _get_llm_client(ctx):
    if "llm_client" in ctx:
        return ctx["llm_client"]
    try:
        cfg = _runtime_config()
        ctx["llm_client"] = LLMClient(cfg["model"])
    except Exception as exc:
        pytest.skip(f"LLM setup unavailable: {exc}")
    return ctx["llm_client"]


def _get_vivado(ctx):
    if "vivado" in ctx:
        return ctx["vivado"]
    try:
        ctx["vivado"] = VivadoInterface()
    except Exception as exc:
        pytest.skip(f"Vivado unavailable: {exc}")
    return ctx["vivado"]


@pytest.fixture(scope="class")
def pipeline_ctx(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("pipeline")
    outputs_dir = tmp_path / "Outputs"
    design_files_dir = outputs_dir / "Design_Files"
    vivado_project_dir = outputs_dir / "vivado_project"
    vivado_logs_dir = outputs_dir / "vivado_logs"
    vivado_reports_dir = vivado_project_dir / "reports"

    create_outputs_folder(
        str(design_files_dir),
        str(vivado_project_dir),
        str(vivado_logs_dir),
        str(vivado_reports_dir / "Synthesis"),
        str(vivado_reports_dir / "Implementation"),
    )

    cfg = _runtime_config()
    logger = PipelineLogger(TESTS_DIR, debug_dir=cfg["debug_dir"], model=cfg["model"])
    ctx = {
        "outputs_dir": str(outputs_dir),
        "design_files_dir": str(design_files_dir),
        "vivado_project_dir": str(vivado_project_dir),
        "vivado_logs_dir": str(vivado_logs_dir),
        "vivado_reports_dir": str(vivado_reports_dir),
        "design_name": None,
        "problem_spec": None,
        "design_file": None,
        "testbench_file": None,
        "checker_file": None,
        "constraints_file": None,
        "parsed_reports_file": None,
        "logger": logger,
    }
    yield ctx
    logger.write_summary(design_name=ctx["design_name"], design_file=ctx["design_file"])


class TestPipelineFlow:
    def test_01_design_generation(self, pipeline_ctx):
        with _stage(pipeline_ctx, "01_design_generation") as logger:
            prompt_file = os.path.join(TESTS_DIR, "example_prompt.txt")
            assert os.path.exists(prompt_file)
            with open(prompt_file, "r") as f:
                prompt_content = f.read()

            llm_client = _get_llm_client(pipeline_ctx)
            cfg = _runtime_config()
            pipeline_ctx["problem_spec"] = prompt_content
            for attempt in range(2):
                full_prompt = _build_stage_prompt(
                    "design_v1.txt",
                    cfg["use_prompt_templates"],
                    f"{prompt_content}\n\n{DESIGN_PROMPT}",
                    problem_spec=prompt_content,
                    fpga_part=cfg["fpga_part"],
                )
                content, _ = _generate_content_with_metrics(
                    llm_client,
                    logger,
                    "01_design_generation",
                    prompt=full_prompt,
                    system_prompt=SYSTEM_PROMPT,
                    max_tokens=cfg["max_tokens"],
                    temperature=cfg["temperature"],
                    top_p=cfg["top_p"],
                    force_generation_on_repetition=True,
                )
                logger.log_llm(
                    "01_design_generation",
                    attempt + 1,
                    full_prompt,
                    content,
                    llm_client,
                )
                has_design_markers = all(
                    marker in content
                    for marker in (
                        "// Start Design name",
                        "// End Design name",
                        "// Start Verilog Design",
                        "// End Verilog Design",
                    )
                )
                if (
                    "module " in content
                    and "endmodule" in content
                    and (not cfg["use_prompt_templates"] or has_design_markers)
                ):
                    break
            if cfg["use_prompt_templates"]:
                _require_response_markers(
                    content,
                    (
                        "// Start Design name",
                        "// End Design name",
                        "// Start Verilog Design",
                        "// End Verilog Design",
                    ),
                    "RTL design",
                )

            with tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".txt") as tmp:
                tmp.write(content)
                tmp_path = tmp.name

            try:
                design_name = extract_design_info(tmp_path)
                design_file = os.path.join(pipeline_ctx["design_files_dir"], f"{design_name}.v")
                extract_script(tmp_path, design_file, "// Start Verilog Design\n", "\n// End Verilog Design", verbose=False)
                with open(design_file, "r", encoding="utf-8") as generated_design:
                    _validate_verilog_module(
                        generated_design.read(), design_name, "RTL design"
                    )
            finally:
                os.unlink(tmp_path)

            assert os.path.exists(design_file)
            logger.log_files("01_design_generation", [design_file])
            pipeline_ctx["design_name"] = design_name
            pipeline_ctx["design_file"] = design_file

    def test_02_testbench_generation(self, pipeline_ctx):
        with _stage(pipeline_ctx, "02_testbench_generation") as logger:
            if not pipeline_ctx["design_file"]:
                pytest.skip("Step 1 not completed")

            with open(pipeline_ctx["design_file"], "r") as f:
                design_content = f.read()

            llm_client = _get_llm_client(pipeline_ctx)
            testbench_file = os.path.join(pipeline_ctx["design_files_dir"], f"{pipeline_ctx['design_name']}_tb.v")
            prompt = _build_stage_prompt(
                "testbench_v1.txt",
                _runtime_config()["use_prompt_templates"],
                f"{design_content}\n\n{TESTBENCH_PROMPT}",
                problem_spec=pipeline_ctx["problem_spec"],
                design_name=pipeline_ctx["design_name"],
                design_content=design_content,
            )
            _generate_and_extract(
                llm_client,
                prompt,
                testbench_file,
                "// Start Verilog Testbench\n",
                "\n// End Verilog Testbench",
                logger=logger,
                stage_label="02_testbench_generation",
                validator=lambda path: _validate_verilog_file(
                    path,
                    f"{pipeline_ctx['design_name']}_tb",
                    "Testbench",
                ),
            )

            assert os.path.exists(testbench_file)
            pipeline_ctx["testbench_file"] = testbench_file

    def test_03_checker_generation(self, pipeline_ctx):
        with _stage(pipeline_ctx, "03_checker_generation") as logger:
            if not pipeline_ctx["testbench_file"]:
                pytest.skip("Step 2 not completed")

            with open(pipeline_ctx["testbench_file"], "r") as f:
                testbench_content = f.read()
            with open(pipeline_ctx["design_file"], "r") as f:
                design_content = f.read()

            llm_client = _get_llm_client(pipeline_ctx)
            checker_file = os.path.join(pipeline_ctx["design_files_dir"], f"{pipeline_ctx['design_name']}_checker.py")
            prompt = _build_stage_prompt(
                "checker_v1.txt",
                _runtime_config()["use_prompt_templates"],
                f"{testbench_content}\n\n{CHECKER_PROMPT}",
                problem_spec=pipeline_ctx["problem_spec"],
                design_name=pipeline_ctx["design_name"],
                design_content=design_content,
                testbench_content=testbench_content,
            )
            _generate_and_extract(
                llm_client,
                prompt,
                checker_file,
                "// Start Python Checker\n",
                "\n// End Python Checker",
                logger=logger,
                stage_label="03_checker_generation",
                validator=_validate_python_file,
            )

            assert os.path.exists(checker_file)
            pipeline_ctx["checker_file"] = checker_file

    def test_04_constraints_generation(self, pipeline_ctx):
        with _stage(pipeline_ctx, "04_constraints_generation") as logger:
            if not pipeline_ctx["design_file"]:
                pytest.skip("Step 1 not completed")

            with open(pipeline_ctx["design_file"], "r") as f:
                design_content = f.read()

            llm_client = _get_llm_client(pipeline_ctx)
            constraints_file = os.path.join(pipeline_ctx["design_files_dir"], f"{pipeline_ctx['design_name']}.xdc")
            prompt = _build_stage_prompt(
                "constraints_v1.txt",
                _runtime_config()["use_prompt_templates"],
                f"{design_content}\n\n{CONSTRAINTS_PROMPT}",
                problem_spec=pipeline_ctx["problem_spec"],
                design_name=pipeline_ctx["design_name"],
                design_content=design_content,
                fpga_part=_runtime_config()["fpga_part"],
            )
            _generate_and_extract(
                llm_client,
                prompt,
                constraints_file,
                "// Start Constraints\n",
                "\n// End Constraints",
                logger=logger,
                stage_label="04_constraints_generation",
            )

            assert os.path.exists(constraints_file)
            pipeline_ctx["constraints_file"] = constraints_file

    def test_05_simulation(self, pipeline_ctx):
        with _stage(pipeline_ctx, "05_simulation") as logger:
            if not pipeline_ctx["design_file"] or not pipeline_ctx["testbench_file"]:
                pytest.skip("Steps 1-2 not completed")

            vivado = _get_vivado(pipeline_ctx)
            cfg = _runtime_config()
            name = pipeline_ctx["design_name"]
            try:
                vivado.run_vivado(
                    project_name=name,
                    project_dir=pipeline_ctx["vivado_project_dir"],
                    log_path=pipeline_ctx["vivado_logs_dir"],
                    design_files_dir=pipeline_ctx["design_files_dir"],
                    fpga_part=cfg["fpga_part"],
                    mode="sim",
                    verbose=cfg["verbose"],
                )
            finally:
                logger.log_files("05_simulation", [
                    os.path.join(pipeline_ctx["vivado_logs_dir"], f"vivado_sim_{name}.tcl"),
                    os.path.join(pipeline_ctx["vivado_logs_dir"], f"{name}_sim.log"),
                    os.path.join(pipeline_ctx["vivado_logs_dir"], f"{name}_sim.jou"),
                    *glob_mod.glob(os.path.join(pipeline_ctx["vivado_project_dir"], "**", "logic_sim.txt"), recursive=True),
                ])

            sim_log = os.path.join(pipeline_ctx["vivado_logs_dir"], f"{name}_sim.log")
            assert os.path.exists(sim_log)
            passed = check_simulation_passed(sim_log, verbose=cfg["verbose"])
            logger.log_text("05_simulation", "check_result.txt", f"check_simulation_passed={passed}\n")
            assert passed

    def test_06_synthesis(self, pipeline_ctx):
        with _stage(pipeline_ctx, "06_synthesis") as logger:
            if not pipeline_ctx["design_file"]:
                pytest.skip("Step 1 not completed")

            vivado = _get_vivado(pipeline_ctx)
            cfg = _runtime_config()
            name = pipeline_ctx["design_name"]
            try:
                vivado.run_vivado(
                    project_name=name,
                    project_dir=pipeline_ctx["vivado_project_dir"],
                    log_path=pipeline_ctx["vivado_logs_dir"],
                    design_files_dir=pipeline_ctx["design_files_dir"],
                    fpga_part=cfg["fpga_part"],
                    mode="synth",
                    verbose=cfg["verbose"],
                )
            finally:
                logger.log_files("06_synthesis", [
                    os.path.join(pipeline_ctx["vivado_logs_dir"], f"vivado_synth_{name}.tcl"),
                    os.path.join(pipeline_ctx["vivado_logs_dir"], f"{name}_synth.log"),
                    os.path.join(pipeline_ctx["vivado_logs_dir"], f"{name}_synth.jou"),
                    *glob_mod.glob(os.path.join(pipeline_ctx["vivado_reports_dir"], "synthesis", "*.txt")),
                ])

    def test_07_implementation(self, pipeline_ctx):
        with _stage(pipeline_ctx, "07_implementation") as logger:
            if not pipeline_ctx["design_file"]:
                pytest.skip("Step 1 not completed")
            synth_checkpoint = os.path.join(pipeline_ctx["vivado_project_dir"], "synth.dcp")
            if not os.path.exists(synth_checkpoint):
                pytest.skip("Synthesis checkpoint not available")

            vivado = _get_vivado(pipeline_ctx)
            cfg = _runtime_config()
            name = pipeline_ctx["design_name"]
            try:
                vivado.run_vivado(
                    project_name=name,
                    project_dir=pipeline_ctx["vivado_project_dir"],
                    log_path=pipeline_ctx["vivado_logs_dir"],
                    design_files_dir=pipeline_ctx["design_files_dir"],
                    fpga_part=cfg["fpga_part"],
                    mode="impl",
                    verbose=cfg["verbose"],
                )
            finally:
                logger.log_files("07_implementation", [
                    os.path.join(pipeline_ctx["vivado_logs_dir"], f"vivado_impl_{name}.tcl"),
                    os.path.join(pipeline_ctx["vivado_logs_dir"], f"{name}_impl.log"),
                    os.path.join(pipeline_ctx["vivado_logs_dir"], f"{name}_impl.jou"),
                    *glob_mod.glob(os.path.join(pipeline_ctx["vivado_reports_dir"], "implementation", "*.txt")),
                ])

    def test_08_parse_reports(self, pipeline_ctx):
        with _stage(pipeline_ctx, "08_parse_reports") as logger:
            parser = ReportParser()
            impl_reports_dir = os.path.join(pipeline_ctx["vivado_reports_dir"], "implementation")
            parsed_reports = parser.batch_parse(impl_reports_dir)
            parsed_logs = parser.batch_parse(pipeline_ctx["vivado_logs_dir"])
            parsed_all = {**parsed_reports, **parsed_logs}

            parsed_reports_file = os.path.join(pipeline_ctx["outputs_dir"], "parsed_reports.json")
            with open(parsed_reports_file, "w") as f:
                json.dump(parsed_all, f, indent=4)

            assert os.path.exists(parsed_reports_file)
            logger.log_files("08_parse_reports", [parsed_reports_file])
            pipeline_ctx["parsed_reports_file"] = parsed_reports_file

    def test_09_recommendations(self, pipeline_ctx):
        with _stage(pipeline_ctx, "09_recommendations") as logger:
            if not pipeline_ctx["parsed_reports_file"]:
                pytest.skip("Step 8 not completed")

            with open(pipeline_ctx["parsed_reports_file"], "r") as f:
                parsed_content = json.dumps(json.load(f), indent=2)

            llm_client = _get_llm_client(pipeline_ctx)
            cfg = _runtime_config()
            recommendation_prompt = _build_stage_prompt(
                "recommendations_v1.txt",
                cfg["use_prompt_templates"],
                f"Here are the parsed implementation reports:\n\n{parsed_content}\n\n{RECOMMENDATION_PROMPT}",
                parsed_reports=parsed_content,
            )
            rec_content, _ = _generate_content_with_metrics(
                llm_client,
                logger,
                "09_recommendations",
                prompt=recommendation_prompt,
                system_prompt=SYSTEM_PROMPT,
                max_tokens=cfg["max_tokens"],
                temperature=cfg["temperature"],
                top_p=cfg["top_p"],
            )
            logger.log_llm("09_recommendations", 1, recommendation_prompt, rec_content, llm_client)

            start_marker = "// Start Recommendation"
            end_marker = "// End Recommendation"
            start_index = rec_content.find(start_marker)
            end_index = rec_content.find(end_marker, start_index)
            assert start_index != -1 and end_index != -1

            recommendations = rec_content[start_index + len(start_marker):end_index].strip()
            recommendations_file = os.path.join(pipeline_ctx["outputs_dir"], "recommendations.txt")
            with open(recommendations_file, "w") as f:
                f.write(recommendations)

            assert os.path.exists(recommendations_file)
            assert len(recommendations) > 0
            logger.log_files("09_recommendations", [recommendations_file])


def _parse_cli_args():
    parser = argparse.ArgumentParser(description="Run the test pipeline with configurable runtime parameters.")
    parser.add_argument("--model", default=os.getenv("LLM_MODEL", "gpt-4o"), help="LLM model to use for generation.")
    parser.add_argument("--max_tokens", type=int, default=30000, help="Max tokens for LLM generation, including reasoning.")
    parser.add_argument("--temperature", type=float, default=1.0, help="Sampling temperature for LLM generation.")
    parser.add_argument("--top_p", type=float, default=1.0, help="Top-p value for LLM generation.")
    parser.add_argument("--fpga_part", default=DEFAULT_FPGA_PART, help="Target FPGA part number.")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose Vivado/checker logs.")
    template_group = parser.add_mutually_exclusive_group()
    template_group.add_argument(
        "--use-prompt-templates",
        dest="use_prompt_templates",
        action="store_true",
        help="Use the stage-specific prompts in Tests/templates (overrides the environment setting).",
    )
    template_group.add_argument(
        "--no-prompt-templates",
        dest="use_prompt_templates",
        action="store_false",
        help="Use the legacy inline prompts (overrides the environment setting).",
    )
    parser.set_defaults(use_prompt_templates=None)
    debug_group = parser.add_mutually_exclusive_group()
    debug_group.add_argument("--debug", metavar="DIR", nargs="?", const="1",
                             help="Enable debug logging (default: Tests/debug, or custom DIR). Overrides LAMDA_DEBUG.")
    debug_group.add_argument("--no-debug", action="store_true",
                             help="Disable debug logging. Overrides LAMDA_DEBUG.")
    args, extra_args = parser.parse_known_args()
    if args.use_prompt_templates is None:
        try:
            args.use_prompt_templates = _prompt_templates_default()
        except ValueError as exc:
            parser.error(str(exc))
    return args, extra_args


def _format_cli_metrics(summary_text):
    summary_lines = summary_text.splitlines()
    total_line = next(
        (line for line in summary_lines if line.startswith("Total Pipeline Time:")),
        None,
    )
    if "Stage Results:" not in summary_lines or total_line is None:
        return None

    stage_results_index = summary_lines.index("Stage Results:")
    return "\n".join(
        ["Pipeline Metrics:", total_line, *summary_lines[stage_results_index + 1:]]
    )


if __name__ == "__main__":
    args, extra_pytest_args = _parse_cli_args()

    os.environ["TEST_MODEL"] = args.model
    os.environ["TEST_MAX_TOKENS"] = str(args.max_tokens)
    os.environ["TEST_TEMPERATURE"] = str(args.temperature)
    os.environ["TEST_TOP_P"] = str(args.top_p)
    os.environ["TEST_FPGA_PART"] = args.fpga_part
    os.environ["TEST_VERBOSE"] = "1" if args.verbose else "0"
    os.environ["TEST_USE_PROMPT_TEMPLATES"] = "1" if args.use_prompt_templates else "0"
    if args.no_debug:
        os.environ["LAMDA_DEBUG"] = "0"
    elif args.debug is not None:
        os.environ["LAMDA_DEBUG"] = args.debug

    pytest_args = [__file__, "-v"]
    if args.verbose:
        pytest_args.append("-s")
    pytest_args.extend(extra_pytest_args)
    summary_path = os.path.join(TESTS_DIR, "output", "summary.txt")
    try:
        summary_mtime_before_run = os.stat(summary_path).st_mtime_ns
    except FileNotFoundError:
        summary_mtime_before_run = None

    exit_code = pytest.main(pytest_args)

    try:
        with open(summary_path, "r", encoding="utf-8") as summary_file:
            summary_after_run = summary_file.read()
        summary_mtime_after_run = os.stat(summary_path).st_mtime_ns
    except FileNotFoundError:
        summary_after_run = None
        summary_mtime_after_run = None

    if (
        summary_after_run
        and summary_mtime_after_run != summary_mtime_before_run
    ):
        metrics_output = _format_cli_metrics(summary_after_run)
        if metrics_output:
            print(metrics_output)

    raise SystemExit(exit_code)
