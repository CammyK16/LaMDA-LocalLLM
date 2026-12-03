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
    assert "REFERENCE_TESTBENCH_SENTINEL" not in prompt
    assert "REFERENCE_XDC_SENTINEL" not in prompt


def test_legacy_prompt_is_selected_without_concatenating_template():
    pipeline = _pipeline(use_templates=False)
    task_context = "module: demo\nProblem: Do the task."

    prompt = pipeline._build_design_prompt(task_context)

    assert prompt == f"{task_context}\n\n{Run.DESIGN_PROMPT}"
    assert "Target FPGA part:" not in prompt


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
            self.prompt = kwargs["prompt"]
            return VALID_RESPONSE, 20

    pipeline = _pipeline()
    pipeline.llm_client = FakeLLM()
    pipeline.total_tokens = 0
    pipeline.total_llm_time = 0.0
    pipeline.design_name = None
    pipeline.generation_passed = False
    pipeline.generated_design_path = None

    pipeline._generate_design(str(task_file))

    assert "REFERENCE_TESTBENCH_SENTINEL" not in pipeline.llm_client.prompt
    assert "REFERENCE_XDC_SENTINEL" not in pipeline.llm_client.prompt
    assert pipeline.generation_passed is True
    assert (output_dir / "demo.v").read_text(encoding="utf-8") == (
        "module demo(input wire in, output wire out);\n"
        "    assign out = in;\n"
        "endmodule"
    )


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
    monkeypatch.setattr(Run, "create_output_directories", lambda: None)
    monkeypatch.setattr(
        Run, "get_design_from_dataset", lambda *args, **kwargs: "task.txt"
    )

    assert pipeline.run() == 0
    assert logged["sim_passed"] is False
    assert logged["eda_time"] == 0.0
    assert pipeline.pipeline_error_stage == "generation"
    assert vivado_called is False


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
    )

    assert result["Generation"] == "FAIL"
    assert result["prompt_mode"] == "template"
    assert result["prompt_template_version"] == "design_v1"
    assert result["pipeline_error_stage"] == "generation"
    assert result["VerificationError"][0].startswith("Generation stage failed:")

    csv_path = tmp_path / "results.csv"
    PostProcessor.json_to_csv(str(results_path), str(csv_path))
    with csv_path.open(newline="", encoding="utf-8") as csv_file:
        row = next(csv.DictReader(csv_file))
    assert row["prompt_mode"] == "template"
    assert row["prompt_template_version"] == "design_v1"
