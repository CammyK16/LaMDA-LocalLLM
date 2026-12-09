"""Focused tests for ResBench prompt rendering and response validation."""

import csv
import json
import os
import sys
from types import SimpleNamespace

import pytest

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
sys.path.insert(0, PROJECT_ROOT)

from Evaluation.ResBench import Run
from Evaluation.ResBench.Analysis.ResBenchAnalysis import (
    PostProcessor,
    ResultsLogger,
)


VALID_RESPONSE = """// Start Design name
demo
// End Design name
// Start Verilog Design
module demo(input wire in, output wire out);
    assign out = in;
endmodule
// End Verilog Design
"""


def _pipeline(use_templates=True):
    pipeline = Run.ResBenchPipeline.__new__(Run.ResBenchPipeline)
    pipeline.args = SimpleNamespace(
        use_prompt_templates=use_templates,
        fpga_part="xc7z020clg400-1",
        verbose=False,
        max_tokens=3000,
        temperature=1.0,
        top_p=1.0,
    )
    return pipeline


def test_template_prompt_contains_task_and_part_but_not_sidecar_data():
    task_context = (
        "module: demo\n"
        "Problem: Implement the supplied behavior.\n"
        "Module header: module demo(input wire in, output wire out);"
    )
    pipeline = _pipeline()

    prompt = pipeline._build_design_prompt(task_context)

    assert task_context in prompt
    assert "xc7z020clg400-1" in prompt
    assert "5.000 ns (200 MHz)" in prompt
    assert "Optimize for low LUT usage and low critical-path delay" in prompt
    assert "not hard limits" in prompt
    assert "Do not use comments as a scratchpad" in prompt
    assert "at most" not in prompt
    assert "maximum delay must not exceed" not in prompt
    assert "REFERENCE_TESTBENCH_SENTINEL" not in prompt
    assert "REFERENCE_XDC_SENTINEL" not in prompt


def test_default_preprocessed_dataset_has_only_the_secda_clock_target():
    dataset_path = os.path.join(
        Run.DATASET_DIR, Run.DATASET_FILES["constrained"]
    )
    with open(dataset_path, encoding="utf-8") as dataset_file:
        data = json.load(dataset_file)
    designs = [design for group in data.values() for design in group]

    assert designs
    assert all("LUTmin" not in design for design in designs)
    assert all(design.get("DelayMax [ns]") is None for design in designs)
    clock_constraints = [
        design["Clock Constraint"]
        for design in designs
        if design.get("Clock Constraint")
    ]
    assert clock_constraints
    assert set(clock_constraints) == {
        "create_clock -period 5.000 [get_ports clk]"
    }


def test_legacy_prompt_is_selected_without_concatenating_template():
    pipeline = _pipeline(use_templates=False)
    task_context = "module: demo\nProblem: Do the task."

    prompt = pipeline._build_design_prompt(task_context)

    assert prompt == f"{task_context}\n\n{Run.DESIGN_PROMPT}"
    assert "Target FPGA part:" not in prompt
    assert "Do not put reasoning" in prompt


@pytest.mark.parametrize(
    ("environment", "cli_args", "expected"),
    [
        (None, [], True),
        ("false", [], False),
        ("false", ["--use-prompt-templates"], True),
        ("true", ["--no-prompt-templates"], False),
    ],
)
def test_template_toggle_defaults_and_cli_precedence(
    monkeypatch, environment, cli_args, expected
):
    if environment is None:
        monkeypatch.delenv("LAMDA_USE_PROMPT_TEMPLATES", raising=False)
    else:
        monkeypatch.setenv("LAMDA_USE_PROMPT_TEMPLATES", environment)
    monkeypatch.setattr(
        sys, "argv", ["Run.py", "--design_id", "1", *cli_args]
    )

    assert Run.parse_arguments().use_prompt_templates is expected


def test_explicit_cli_toggle_overrides_invalid_environment(monkeypatch):
    monkeypatch.setenv("LAMDA_USE_PROMPT_TEMPLATES", "sometimes")
    monkeypatch.setattr(
        sys, "argv", ["Run.py", "--design_id", "1", "--use-prompt-templates"]
    )

    assert Run.parse_arguments().use_prompt_templates is True


@pytest.mark.parametrize(
    ("environment", "cli_args", "expected"),
    [
        (None, [], 30000),
        ("60000", [], 60000),
        ("60000", ["--max_tokens", "8192"], 8192),
    ],
)
def test_max_tokens_default_environment_and_cli_precedence(
    monkeypatch, environment, cli_args, expected
):
    if environment is None:
        monkeypatch.delenv("MAX_TOKENS", raising=False)
    else:
        monkeypatch.setenv("MAX_TOKENS", environment)
    monkeypatch.setattr(
        sys,
        "argv",
        ["Run.py", "--design_id", "1", "--use-prompt-templates", *cli_args],
    )

    assert Run.parse_arguments().max_tokens == expected


def test_response_validation_requires_exact_markers_and_expected_module():
    name, rtl = Run._validate_and_extract_response(VALID_RESPONSE, "demo")

    assert name == "demo"
    assert "module demo" in rtl

    with pytest.raises(ValueError, match="exact marker line"):
        Run._validate_and_extract_response(
            VALID_RESPONSE.replace("// Start Design name", "//Start Design name"),
            "demo",
        )
    with pytest.raises(ValueError, match="must exactly match dataset module"):
        Run._validate_and_extract_response(
            VALID_RESPONSE.replace("\ndemo\n", "\nother\n"), "demo"
        )
    with pytest.raises(ValueError, match="declare exactly one module named demo"):
        Run._validate_and_extract_response(
            VALID_RESPONSE.replace("module demo", "module other"), "demo"
        )


def test_generated_prompt_only_uses_exported_task_file_and_writes_validated_rtl(
    monkeypatch, tmp_path
):
    task_file = tmp_path / "prompt.txt"
    task_file.write_text(
        "module: demo\n"
        "Problem: Implement the supplied behavior.\n"
        "Module header: module demo(input wire in, output wire out);",
        encoding="utf-8",
    )
    (tmp_path / "demo_tb.v").write_text(
        "REFERENCE_TESTBENCH_SENTINEL", encoding="utf-8"
    )
    (tmp_path / "demo.xdc").write_text(
        "REFERENCE_XDC_SENTINEL", encoding="utf-8"
    )
    output_dir = tmp_path / "designs"
    output_dir.mkdir()
    monkeypatch.setattr(Run, "DESIGN_FILES_DIR", str(output_dir))

    class FakeLLM:
        def generate_content(self, **kwargs):
            self.request = kwargs
            self.prompt = kwargs["prompt"]
            kwargs["reasoning_callback"]("fake reasoning")
            return VALID_RESPONSE, 20

    pipeline = _pipeline()
    pipeline.args.verbose = True
    pipeline.llm_client = FakeLLM()
    pipeline.total_tokens = 0
    pipeline.total_llm_time = 0.0
    pipeline.design_name = None
    pipeline.generation_passed = False
    pipeline.generated_design_path = None

    pipeline._generate_design(str(task_file))

    assert "REFERENCE_TESTBENCH_SENTINEL" not in pipeline.llm_client.prompt
    assert "REFERENCE_XDC_SENTINEL" not in pipeline.llm_client.prompt
    assert pipeline.llm_client.request["max_tokens"] == pipeline.args.max_tokens
    assert pipeline.llm_client.request["verbose"] is True
    assert pipeline.llm_client.request["force_generation_on_repetition"] is True
    assert pipeline.generation_passed is True
    assert (output_dir / "llm_reasoning.txt").read_text(
        encoding="utf-8"
    ) == "fake reasoning"
    assert (output_dir / "demo.v").read_text(encoding="utf-8") == (
        "module demo(input wire in, output wire out);\n"
        "    assign out = in;\n"
        "endmodule"
    )


def test_each_run_gets_separate_output_directories(monkeypatch, tmp_path):
    outputs_dir = tmp_path / "Outputs"
    monkeypatch.setattr(Run, "OUTPUTS_DIR", str(outputs_dir))

    first = Run.ResBenchPipeline.__new__(Run.ResBenchPipeline)
    first.args = SimpleNamespace(design_id=1)
    first._configure_output_paths()
    Run.create_output_directories(first.run_output_dir)
    artifact = os.path.join(first.design_files_dir, "kept.v")
    with open(artifact, "w", encoding="utf-8") as output_file:
        output_file.write("preserve")

    second = Run.ResBenchPipeline.__new__(Run.ResBenchPipeline)
    second.args = SimpleNamespace(design_id=1)
    second._configure_output_paths()
    Run.create_output_directories(second.run_output_dir)

    assert first.run_output_dir != second.run_output_dir
    with open(artifact, encoding="utf-8") as output_file:
        assert output_file.read() == "preserve"


def test_raw_llm_response_is_saved_before_validation(tmp_path):
    task_file = tmp_path / "prompt.txt"
    task_file.write_text("module: demo\nProblem: Implement the behavior.")
    raw_response = "This response does not contain the required markers."

    class FakeLLM:
        def generate_content(self, **kwargs):
            return raw_response, 20

    pipeline = _pipeline()
    pipeline.llm_client = FakeLLM()
    pipeline.total_tokens = 0
    pipeline.total_llm_time = 0.0
    pipeline.run_output_dir = str(tmp_path)
    pipeline.design_files_dir = str(tmp_path / "Design_Files")

    with pytest.raises(ValueError, match="exact marker line"):
        pipeline._generate_design(str(task_file))

    assert (tmp_path / "llm_response.txt").read_text() == raw_response


def test_interrupted_stream_preserves_partial_reasoning_and_usage(tmp_path):
    task_file = tmp_path / "prompt.txt"
    task_file.write_text("module: demo\nProblem: Implement the behavior.")

    class InterruptingLLM:
        last_token_count = 7
        last_generation_metrics = {"reasoning_time_s": 12.0}

        def generate_content(self, **kwargs):
            kwargs["reasoning_callback"]("partial reasoning")
            raise KeyboardInterrupt

    pipeline = _pipeline()
    pipeline.llm_client = InterruptingLLM()
    pipeline.total_tokens = 0
    pipeline.total_llm_time = 0.0
    pipeline.run_output_dir = str(tmp_path)

    with pytest.raises(KeyboardInterrupt):
        pipeline._generate_design(str(task_file))

    assert (tmp_path / "llm_reasoning.txt").read_text(
        encoding="utf-8"
    ) == "partial reasoning"
    assert pipeline.total_tokens == 7
    assert pipeline.total_llm_time > 0


def test_simulation_tcl_runs_until_testbench_finishes():
    vivado = Run.VivadoInterface.__new__(Run.VivadoInterface)

    tcl = vivado._get_simulation_tcl(
        "demo", "/tmp/project", "/tmp/designs", "xc7z020clg400-1"
    )

    runtime = "set_property xsim.simulate.runtime all [get_filesets sim_1]"
    assert runtime in tcl
    assert tcl.index(runtime) < tcl.index("launch_simulation -mode behavioral")


def test_simulation_checks_xsim_transcript(monkeypatch, tmp_path):
    pipeline = Run.ResBenchPipeline.__new__(Run.ResBenchPipeline)
    pipeline.design_name = "demo"
    pipeline.args = SimpleNamespace(fpga_part="xc7z020clg400-1", verbose=False)
    pipeline.vivado_project_dir = str(tmp_path / "vivado_project")
    pipeline.vivado_logs_dir = str(tmp_path / "vivado_logs")
    pipeline.design_files_dir = str(tmp_path / "Design_Files")

    called = {}

    class FakeVivado:
        def run_vivado(self, **kwargs):
            called["vivado"] = kwargs

    def check_simulation(path, verbose=False):
        called["sim_log"] = path
        called["verbose"] = verbose
        return True

    pipeline.vivado = FakeVivado()
    monkeypatch.setattr(Run, "check_simulation_passed", check_simulation)

    assert pipeline._run_simulation() is True
    assert called["sim_log"] == os.path.join(
        pipeline.vivado_project_dir,
        "demo.sim",
        "sim_1",
        "behav",
        "xsim",
        "simulate.log",
    )


def test_missing_resource_and_delay_targets_are_not_enforced():
    logger = ResultsLogger.__new__(ResultsLogger)
    module_info = {
        "ID": 1,
        "Functional Verification": "PASS",
        "Synthesis": "PASS",
        "Implementation": "PASS",
        "LUTs": 1000,
        "Data Path Delay [ns]": 100.0,
    }

    logger._check_constraints(module_info, {"category": [{"ID": 1}]})

    assert module_info["LUTConstraint"] == "NOT ENFORCED"
    assert module_info["DelayConstraint"] == "NOT ENFORCED"


def test_secda_clock_target_is_still_checked_without_lut_or_delay_limits():
    logger = ResultsLogger.__new__(ResultsLogger)
    module_info = {
        "ID": 1,
        "Functional Verification": "PASS",
        "Synthesis": "PASS",
        "Implementation": "PASS",
        "LUTs": 1000,
        "Clock Constraint": "create_clock -period 5.000 [get_ports clk]",
        "Clock Frequency [MHz]": 200,
        "Slack [ns]": -0.1,
    }
    data = {
        "category": [
            {
                "ID": 1,
                "Clock Constraint": "create_clock -period 5.000 [get_ports clk]",
                "Clock Frequency [MHz]": 200,
            }
        ]
    }

    logger._check_constraints(module_info, data)

    assert module_info["LUTConstraint"] == "NOT ENFORCED"
    assert module_info["DelayConstraint"] == "FAIL"


def test_generation_failure_is_logged_without_starting_vivado(monkeypatch):
    pipeline = Run.ResBenchPipeline.__new__(Run.ResBenchPipeline)
    pipeline.args = SimpleNamespace(design_id=1, verbose=False)
    pipeline.dataset_path = "dataset.json"
    pipeline.generation_passed = False
    logged = {}
    vivado_called = False

    def fail_generation(_prompt_file):
        raise ValueError("missing response marker")

    def capture_result(**kwargs):
        logged.update(kwargs)

    def fail_vivado():
        nonlocal vivado_called
        vivado_called = True

    pipeline._generate_design = fail_generation
    pipeline._log_results = capture_result
    pipeline._run_simulation = fail_vivado
    monkeypatch.setattr(Run, "create_output_directories", lambda *_args: None)
    monkeypatch.setattr(
        Run, "get_design_from_dataset", lambda *args, **kwargs: "task.txt"
    )

    assert pipeline.run() == 0
    assert logged["sim_passed"] is False
    assert logged["eda_time"] == 0.0
    assert pipeline.pipeline_error_stage == "generation"
    assert vivado_called is False


def test_interrupted_generation_logs_partial_metrics(monkeypatch, tmp_path):
    pipeline = Run.ResBenchPipeline.__new__(Run.ResBenchPipeline)
    pipeline.args = SimpleNamespace(
        design_id=1,
        verbose=False,
        model="test-model",
        output_json="results.json",
        use_prompt_templates=False,
    )
    pipeline.dataset_path = "dataset.json"
    pipeline.generation_passed = False
    pipeline.total_tokens = 7
    pipeline.total_llm_time = 12.5
    pipeline.llm_client = SimpleNamespace(
        last_generation_metrics={"reasoning_time_s": 12.0},
        last_token_count=7,
        last_stopped_repetition=True,
    )
    logged = {}

    def interrupt_generation(_prompt_file):
        raise KeyboardInterrupt

    pipeline._generate_design = interrupt_generation
    pipeline._print_result_summary = lambda *_args: None
    monkeypatch.setattr(Run, "log_results", lambda **kwargs: logged.update(kwargs))
    monkeypatch.setattr(Run, "OUTPUTS_DIR", str(tmp_path / "Outputs"))
    monkeypatch.setattr(Run, "create_output_directories", lambda *_args: None)
    monkeypatch.setattr(
        Run, "get_design_from_dataset", lambda *args, **kwargs: "task.txt"
    )

    assert pipeline.run() == 0
    assert pipeline.pipeline_error_stage == "generation"
    assert logged["generation_metrics"] == {"reasoning_time_s": 12.0}
    assert logged["token_count"] == 7
    assert logged["llm_time"] == 12.5
    assert logged["stopped_repetition"] is True


def test_result_metadata_survives_json_and_csv_logging(tmp_path):
    problems_path = tmp_path / "problems.json"
    problems_path.write_text(
        json.dumps({"category": [{"ID": 1, "module": "demo"}]}),
        encoding="utf-8",
    )
    results_path = tmp_path / "results.json"
    logger = ResultsLogger(str(problems_path), str(results_path))

    result = logger.log_results(
        llm_model="test-model",
        token_count=12,
        llm_time=0.5,
        eda_time=0.0,
        design_id=1,
        sim_passed=False,
        simulation_error="missing response marker",
        prompt_mode="template",
        prompt_template_version="design_v1",
        generation_passed=False,
        pipeline_error_stage="generation",
        stopped_repetition=True,
        generation_metrics={
            "reasoning_time_s": 12.5,
            "response_generation_time_s": 4.0,
            "reasoning_token_count_estimate": 240,
            "response_token_count_estimate": 80,
            "reasoning_tokens_per_second_estimate": 19.2,
            "response_tokens_per_second_estimate": 20.0,
        },
    )

    assert result["Generation"] == "FAIL"
    assert result["stoppedRepetition"] is True
    assert result["prompt_mode"] == "template"
    assert result["prompt_template_version"] == "design_v1"
    assert result["pipeline_error_stage"] == "generation"
    assert result["VerificationError"][0].startswith("Generation stage failed:")
    assert result["reasoning_time [s]"] == 12.5
    assert result["response_generation_time [s]"] == 4.0
    assert result["reasoning_token_count_estimate"] == 240
    assert result["response_token_count_estimate"] == 80
    assert result["reasoning_tokens_per_second_estimate"] == 19.2
    assert result["response_tokens_per_second_estimate"] == 20.0

    saved_result = json.loads(results_path.read_text(encoding="utf-8"))[0]
    assert saved_result["reasoning_tokens_per_second_estimate"] == 19.2
    assert saved_result["stoppedRepetition"] is True

    csv_path = tmp_path / "results.csv"
    PostProcessor.json_to_csv(str(results_path), str(csv_path))
    with csv_path.open(newline="", encoding="utf-8") as csv_file:
        row = next(csv.DictReader(csv_file))
    assert row["prompt_mode"] == "template"
    assert row["prompt_template_version"] == "design_v1"
    assert row["stoppedRepetition"] == "True"
