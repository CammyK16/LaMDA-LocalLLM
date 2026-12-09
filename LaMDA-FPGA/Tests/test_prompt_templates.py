"""Focused tests for Tests pipeline prompt templates and runtime toggle."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import Run_Test


@pytest.mark.parametrize(
    ("template_name", "values", "expected_text"),
    [
        (
            "design_v1.txt",
            {"problem_spec": "SPEC_FOR_DESIGN", "fpga_part": "xc7z020clg400-1"},
            "SPEC_FOR_DESIGN",
        ),
        (
            "testbench_v1.txt",
            {
                "problem_spec": "SPEC_FOR_TB",
                "design_name": "demo",
                "design_content": "module demo; endmodule",
            },
            "module demo_tb",
        ),
        (
            "checker_v1.txt",
            {
                "problem_spec": "SPEC_FOR_CHECKER",
                "design_name": "demo",
                "design_content": "module demo; endmodule",
                "testbench_content": "module demo_tb; endmodule",
            },
            "demo_checker(file, verbose)",
        ),
        (
            "constraints_v1.txt",
            {
                "problem_spec": "SPEC_FOR_XDC",
                "design_name": "demo",
                "design_content": "module demo; endmodule",
                "fpga_part": "xc7z020clg400-1",
            },
            "Start Constraints",
        ),
        (
            "recommendations_v1.txt",
            {"parsed_reports": '{"Slack [ns]": 1.0}'},
            '"Slack [ns]": 1.0',
        ),
    ],
)
def test_prompt_templates_render_stage_context(template_name, values, expected_text):
    rendered = Run_Test._render_prompt_template(template_name, **values)

    assert expected_text in rendered
    assert not Run_Test.PROMPT_PLACEHOLDER.search(rendered)
    if template_name == "design_v1.txt":
        assert "Optimize for low LUT usage" in rendered
        assert "5.000 ns (200 MHz)" in rendered
        assert "Do not use comments as a scratchpad" in rendered
        assert "do not include reasoning" in Run_Test.SYSTEM_PROMPT
    if template_name == "constraints_v1.txt":
        assert "5.000 ns period (200 MHz)" in rendered


def test_prompt_template_requires_all_placeholders():
    with pytest.raises(ValueError, match="no values for"):
        Run_Test._render_prompt_template("testbench_v1.txt", design_name="demo")


def test_shared_prompt_renderer_rejects_unresolved_inserted_placeholders(tmp_path):
    template = tmp_path / "minimal.txt"
    template.write_text("Task: {{task_context}}", encoding="utf-8")

    with pytest.raises(ValueError, match="unresolved placeholders"):
        Run_Test.render_prompt_template(
            str(template),
            {"task_context": "{{missing_value}}"},
            {"task_context"},
        )


def test_template_mode_requires_design_response_markers():
    with pytest.raises(ValueError, match="missing required markers"):
        Run_Test._require_response_markers(
            "// Start Verilog Design\nmodule demo; endmodule",
            ("// Start Design name", "// End Verilog Design"),
            "RTL design",
        )


def test_verilog_preflight_checks_expected_module_name():
    with pytest.raises(ValueError, match="must declare exactly one module named demo"):
        Run_Test._validate_verilog_module(
            "module other; endmodule\n", "demo", "RTL design"
        )


def test_python_preflight_rejects_invalid_syntax(tmp_path):
    checker = tmp_path / "checker.py"
    checker.write_text("def checker(:\n", encoding="utf-8")

    with pytest.raises(ValueError, match="invalid syntax"):
        Run_Test._validate_python_file(str(checker))


def test_llm_generation_records_attempt_tokens_and_elapsed_time(tmp_path):
    class FakeLLM:
        def generate_content(self, **kwargs):
            return "generated content", 25

    logger = Run_Test.PipelineLogger(str(tmp_path), model="test-model")
    for _ in range(2):
        content, tokens = Run_Test._generate_content_with_metrics(
            FakeLLM(),
            logger,
            "01_design_generation",
            prompt="test prompt",
            system_prompt="test system",
        )

    metrics = logger.stage_metrics["01_design_generation"]
    assert content == "generated content"
    assert tokens == 25
    assert metrics["llm_attempts"] == 2
    assert metrics["llm_tokens"] == 50
    assert metrics["llm_time_seconds"] >= 0


def test_llm_generation_counts_failed_request_as_attempt(tmp_path):
    class FailingLLM:
        def generate_content(self, **kwargs):
            raise RuntimeError("request failed")

    logger = Run_Test.PipelineLogger(str(tmp_path), model="test-model")
    with pytest.raises(RuntimeError, match="request failed"):
        Run_Test._generate_content_with_metrics(
            FailingLLM(),
            logger,
            "01_design_generation",
            prompt="test prompt",
        )

    metrics = logger.stage_metrics["01_design_generation"]
    assert metrics["llm_attempts"] == 1
    assert metrics["llm_tokens"] == 0


def test_cli_metrics_are_formatted_from_pipeline_summary():
    summary = (
        "Total Pipeline Time: 3.50s\n"
        "\n"
        "Stage Results:\n"
        "  01_design_generation: PASSED | total=1.00s | attempts=1 | "
        "llm_time=0.50s | tokens=50 | tokens/s=100.00\n"
    )

    output = Run_Test._format_cli_metrics(summary)

    assert output.startswith("Pipeline Metrics:\nTotal Pipeline Time: 3.50s")
    assert "attempts=1" in output
    assert "tokens/s=100.00" in output


@pytest.mark.parametrize(("value", "expected"), [
    ("1", True),
    ("YES", True),
    ("off", False),
    ("0", False),
])
def test_prompt_template_toggle_parses_boolean_values(value, expected):
    assert Run_Test._parse_prompt_templates_toggle(value, "test") is expected


def test_prompt_template_toggle_rejects_invalid_values():
    with pytest.raises(ValueError, match="must be one of"):
        Run_Test._parse_prompt_templates_toggle("sometimes", "test")


def test_stage_prompt_uses_legacy_prompt_when_disabled():
    legacy_prompt = "legacy prompt"

    assert Run_Test._build_stage_prompt(
        "design_v1.txt",
        False,
        legacy_prompt,
        problem_spec="ignored",
        fpga_part="ignored",
    ) == legacy_prompt


def test_prompt_templates_default_to_enabled(monkeypatch):
    monkeypatch.delenv("LAMDA_USE_PROMPT_TEMPLATES", raising=False)
    monkeypatch.setattr(sys, "argv", ["Run_Test.py"])

    args, _ = Run_Test._parse_cli_args()

    assert args.use_prompt_templates is True


def test_prompt_templates_environment_setting_is_used_without_cli_override(monkeypatch):
    monkeypatch.setenv("LAMDA_USE_PROMPT_TEMPLATES", "no")
    monkeypatch.setattr(sys, "argv", ["Run_Test.py"])

    args, _ = Run_Test._parse_cli_args()

    assert args.use_prompt_templates is False


def test_cli_template_toggle_overrides_invalid_environment_setting(monkeypatch):
    monkeypatch.setenv("LAMDA_USE_PROMPT_TEMPLATES", "sometimes")
    monkeypatch.setattr(sys, "argv", ["Run_Test.py", "--use-prompt-templates"])

    args, _ = Run_Test._parse_cli_args()

    assert args.use_prompt_templates is True


def test_invalid_environment_toggle_is_rejected_without_cli_override(monkeypatch):
    monkeypatch.setenv("LAMDA_USE_PROMPT_TEMPLATES", "sometimes")
    monkeypatch.setattr(sys, "argv", ["Run_Test.py"])

    with pytest.raises(SystemExit):
        Run_Test._parse_cli_args()


def test_runtime_config_uses_template_environment_toggle(monkeypatch):
    monkeypatch.delenv("TEST_USE_PROMPT_TEMPLATES", raising=False)
    monkeypatch.setenv("LAMDA_USE_PROMPT_TEMPLATES", "off")

    assert Run_Test._runtime_config()["use_prompt_templates"] is False


@pytest.mark.parametrize(
    ("environment_value", "argument", "expected"),
    [
        ("0", "--use-prompt-templates", True),
        ("1", "--no-prompt-templates", False),
    ],
)
def test_cli_template_toggle_overrides_environment(
    monkeypatch, environment_value, argument, expected
):
    monkeypatch.setenv("LAMDA_USE_PROMPT_TEMPLATES", environment_value)
    monkeypatch.setattr(sys, "argv", ["Run_Test.py", argument])

    args, _ = Run_Test._parse_cli_args()

    assert args.use_prompt_templates is expected
