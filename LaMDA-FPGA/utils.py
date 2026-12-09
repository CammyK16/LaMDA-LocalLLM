"""
Common utilities for LaMDA-FPGA project.
Shared functions and constants used across testing and evaluation pipelines.
"""

import os
import re
import shutil
import time
import tempfile
from datetime import datetime


# Common prompt templates
SYSTEM_PROMPT = (
    "You are an expert in FPGA design, Verilog coding, and Python coding. "
    "Be precise on syntax and semantics. Follow the request without asking questions. "
    "When generating code, do not include reasoning, self-talk, TODOs, or progress updates "
    "in comments or code; return only the requested artifact."
)

DEFAULT_FPGA_PART = "xc7z020clg400-1"
DEFAULT_CLOCK_PERIOD_NS = 5.0

DESIGN_PROMPT = (
    "Design the Verilog code of the provided module, following the reported information. "
    "Optimize for low LUT usage and low critical-path delay without compromising correctness. "
    "Treat these as optimization objectives, not hard limits unless the specification sets a limit. "
    f"For a clocked design with no specified clock period, target a {DEFAULT_CLOCK_PERIOD_NS:.3f} ns period (200 MHz). "
    "Provide these outputs, using these markers in the response: "
    "1. Design name: start marker '// Start Design name', end marker  '// End Design name', "
    "2. Verilog design: start marker '// Start Verilog Design', end marker '// End Verilog Design'. "
    "Top module name must be the same as the design name. "
    "Declare all inputs and outputs in the top module. Use complete begin/end blocks. "
    "Do not put reasoning, self-talk, TODOs, alternatives, or progress updates in Verilog comments. "
    "Do not add explanatory comments to the RTL; use comments only when required by the specification. "
    "Return only the requested marker-delimited output."
)

_PROMPT_PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")


def render_prompt_template(template_path, values, required_fields=()):
    """Render a text prompt template, requiring declared fields and supplied values."""
    template_name = os.path.basename(template_path)
    with open(template_path, "r", encoding="utf-8") as template_file:
        template = template_file.read()

    placeholders = set(_PROMPT_PLACEHOLDER.findall(template))
    absent_fields = set(required_fields) - placeholders
    if absent_fields:
        raise ValueError(
            f"Prompt template {template_name} is missing required fields: "
            f"{', '.join(sorted(absent_fields))}"
        )

    missing_values = placeholders - values.keys()
    if missing_values:
        raise ValueError(
            f"Prompt template {template_name} has no values for: "
            f"{', '.join(sorted(missing_values))}"
        )

    rendered = _PROMPT_PLACEHOLDER.sub(
        lambda match: str(values[match.group(1)]), template
    ).strip()
    unresolved = set(_PROMPT_PLACEHOLDER.findall(rendered))
    if unresolved:
        raise ValueError(
            f"Prompt template {template_name} has unresolved placeholders: "
            f"{', '.join(sorted(unresolved))}"
        )
    return rendered


def create_outputs_folder(*directories):
    """
    Create necessary output directories.
    
    Args:
        *directories: Variable number of directory paths to create
    """
    for directory in directories:
        os.makedirs(directory, exist_ok=True)


def _strip_markdown_fences(content):
    """Remove common Markdown code-fence wrappers from extracted code."""
    lines = content.strip().splitlines()
    if lines and lines[0].strip().startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip().startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _extract_between_markers(content, start_marker, end_marker):
    """Extract text between markers while tolerating minor formatting differences."""
    start_candidates = [start_marker, start_marker.strip()]
    end_candidates = [end_marker, end_marker.strip()]

    start_index = -1
    matched_start = None
    for candidate in start_candidates:
        start_index = content.find(candidate)
        if start_index != -1:
            matched_start = candidate
            break

    if start_index == -1:
        return None

    start_index += len(matched_start)

    end_index = -1
    for candidate in end_candidates:
        end_index = content.find(candidate, start_index)
        if end_index != -1:
            break

    if end_index == -1:
        return None

    return content[start_index:end_index].strip()


def _fallback_extract_verilog(content):
    """Fallback extraction for Verilog when markers are missing."""
    start = content.find("module ")
    if start == -1:
        return None

    end = content.rfind("endmodule")
    if end == -1 or end < start:
        return None

    return content[start:end + len("endmodule")].strip()


def extract_script(input_filename, output_filename, start_marker, end_marker, verbose=False):
    """
    Extract code section from file between markers.
    
    Args:
        input_filename: Path to input file containing marked content
        output_filename: Path to output file where extracted content will be saved
        start_marker: String marker indicating start of content to extract
        end_marker: String marker indicating end of content to extract
        verbose: If True, print status messages
    """
    with open(input_filename, 'r') as file:
        content = file.read()

    extracted_content = _extract_between_markers(content, start_marker, end_marker)

    if extracted_content is None and output_filename.lower().endswith((".v", ".sv")):
        extracted_content = _fallback_extract_verilog(content)

    if extracted_content is None:
        raise ValueError(
            f"Could not extract content for {output_filename}: markers not found and no fallback matched."
        )

    extracted_content = _strip_markdown_fences(extracted_content)

    with open(output_filename, 'w') as output_file:
        output_file.write(extracted_content)
        if verbose:
            print(f"Extracted content saved to {output_filename}")


def extract_design_info(chat_filename, design_name_marker='// Start Design name'):
    """
    Extract design name from LLM response file.
    
    Args:
        chat_filename: Path to file containing LLM response
        design_name_marker: Marker indicating start of design name
        
    Returns:
        str: The extracted design name
        
    Raises:
        ValueError: If design name could not be found
    """
    design_name = None
    with open(chat_filename, 'r') as f:
        lines = f.readlines()
    for i, line in enumerate(lines):
        if design_name_marker in line and i + 1 < len(lines):
            design_name = lines[i + 1].strip()
    if design_name is None:
        raise ValueError("Could not find design name.")
    return design_name


def generate_llm_content_and_extract(llm_client, prompt, system_prompt, design_files_dir,
                                     output_filename, start_marker, end_marker,
                                     max_tokens=3000, temperature=1.0, top_p=1.0, verbose=False):
    """
    Generate content from LLM and extract specific section.
    
    Args:
        llm_client: LLMClient instance
        prompt: User prompt for the LLM
        system_prompt: System prompt for the LLM
        design_files_dir: Directory where output file will be saved
        output_filename: Name of the output file
        start_marker: Marker for start of content to extract
        end_marker: Marker for end of content to extract
        max_tokens: Maximum tokens for LLM generation
        temperature: Temperature for LLM sampling
        top_p: Top-p for LLM sampling
        verbose: If True, print status messages
        
    Returns:
        tuple: (tokens_used, execution_time)
    """
    start_time = time.time()
    content, tokens = llm_client.generate_content(
        prompt=prompt,
        system_prompt=system_prompt,
        max_tokens=max_tokens,
        temperature=temperature,
        top_p=top_p
    )
    exec_time = time.time() - start_time
    
    with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.txt') as tmp:
        tmp.write(content)
        tmp_path = tmp.name
    
    try:
        output_path = os.path.join(design_files_dir, output_filename)
        extract_script(tmp_path, output_path, start_marker, end_marker, verbose=verbose)
    finally:
        os.unlink(tmp_path)
    
    return tokens, exec_time


def check_simulation_passed(sim_log_path, verbose=False):
    """
    Check if simulation passed by examining log file.
    
    Args:
        sim_log_path: Path to simulation log file
        verbose: If True, print status messages
        
    Returns:
        bool: True if simulation passed, False otherwise
    """
    if os.path.exists(sim_log_path):
        with open(sim_log_path, 'r') as f:
            content = f.read()
            if 'All tests passed' in content:
                if verbose:
                    print("Simulation PASSED")
                return True
            else:
                if verbose:
                    print("Simulation FAILED")
                return False
    return False


def resolve_debug_dir(base_dir, env_var="LAMDA_DEBUG", cli_override=None):
    """Resolve debug directory from CLI override or environment variable, or None if disabled."""
    raw = cli_override if cli_override is not None else os.getenv(env_var, "")
    val = str(raw).strip().strip('"').strip("'")
    if not val or val.lower() in {"0", "false", "no", "n", "off"}:
        return None
    if val.lower() in {"1", "true", "yes", "y", "on"}:
        return os.path.join(base_dir, "debug")
    return val if os.path.isabs(val) else os.path.abspath(os.path.join(base_dir, val))


class PipelineLogger:
    """Manages per-run summary output and optional numbered stage debug artifacts."""

    def __init__(self, base_dir, debug_dir=None, model=None):
        self.base_dir = os.path.abspath(base_dir)
        self.output_dir = os.path.join(self.base_dir, "output")
        self.debug_dir = os.path.abspath(debug_dir) if debug_dir else None
        self.model = model
        self.stages = {}
        self.stage_metrics = {}
        self.started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.started_at_monotonic = time.perf_counter()
        self.total_time_seconds = None
        if self.debug_dir:
            shutil.rmtree(self.debug_dir, ignore_errors=True)
            os.makedirs(self.debug_dir, exist_ok=True)

    def stage_dir(self, stage_label):
        """Return (and create) the numbered stage debug directory when debugging is enabled."""
        if not self.debug_dir:
            return None
        path = os.path.join(self.debug_dir, stage_label)
        os.makedirs(path, exist_ok=True)
        return path

    def record_stage(self, stage_label, status, detail=None):
        """Record pass/fail/skip status for a pipeline stage."""
        self.stages[stage_label] = (status, detail)

    def record_stage_duration(self, stage_label, elapsed_seconds):
        """Record wall-clock duration for a pipeline stage."""
        metrics = self.stage_metrics.setdefault(stage_label, {})
        metrics["stage_time_seconds"] = elapsed_seconds

    def record_llm_attempt(self, stage_label, elapsed_seconds, token_count):
        """Accumulate timing and token metrics for one LLM request attempt."""
        metrics = self.stage_metrics.setdefault(stage_label, {})
        metrics["llm_attempts"] = metrics.get("llm_attempts", 0) + 1
        metrics["llm_time_seconds"] = metrics.get("llm_time_seconds", 0.0) + elapsed_seconds
        metrics["llm_tokens"] = metrics.get("llm_tokens", 0) + token_count

    def _format_stage_metrics(self, stage_label):
        metrics = self.stage_metrics.get(stage_label, {})
        stage_time = metrics.get("stage_time_seconds", 0.0)
        attempts = metrics.get("llm_attempts", 0)
        parts = [f"total={stage_time:.2f}s", f"attempts={attempts}"]

        if attempts:
            llm_time = metrics.get("llm_time_seconds", 0.0)
            tokens = metrics.get("llm_tokens", 0)
            parts.extend((f"llm_time={llm_time:.2f}s", f"tokens={tokens}"))
            if llm_time > 0:
                parts.append(f"tokens/s={tokens / llm_time:.2f}")

        return " | ".join(parts)

    def log_llm(self, stage_label, attempt, prompt, content, llm_client=None):
        """Save LLM prompt, response, and reasoning for a stage attempt."""
        sdir = self.stage_dir(stage_label)
        if not sdir:
            return
        prefix = os.path.join(sdir, f"attempt_{attempt}")
        with open(f"{prefix}_prompt.txt", "w", encoding="utf-8") as f:
            f.write(prompt or "")
        with open(f"{prefix}_response.txt", "w", encoding="utf-8") as f:
            f.write(content or "")
        reasoning = getattr(llm_client, "last_reasoning_content", "") if llm_client else ""
        if reasoning:
            with open(f"{prefix}_reasoning.txt", "w", encoding="utf-8") as f:
                f.write(reasoning)

    def log_text(self, stage_label, filename, text):
        """Write arbitrary text (e.g. check results) into the stage debug folder."""
        sdir = self.stage_dir(stage_label)
        if not sdir:
            return
        with open(os.path.join(sdir, filename), "w", encoding="utf-8") as f:
            f.write(text)

    def log_files(self, stage_label, paths):
        """Copy existing files into the stage debug folder."""
        sdir = self.stage_dir(stage_label)
        if not sdir:
            return
        for path in paths:
            if path and os.path.isfile(path):
                shutil.copy2(path, os.path.join(sdir, os.path.basename(path)))

    def write_summary(self, design_name=None, design_file=None):
        """Write brief last-run summary and final design file into output/."""
        self.total_time_seconds = time.perf_counter() - self.started_at_monotonic
        os.makedirs(self.output_dir, exist_ok=True)
        for existing in os.listdir(self.output_dir):
            if existing.endswith(".v"):
                os.remove(os.path.join(self.output_dir, existing))

        if design_file and os.path.isfile(design_file):
            dest_name = f"{design_name}.v" if design_name else os.path.basename(design_file)
            shutil.copy2(design_file, os.path.join(self.output_dir, dest_name))

        lines = [
            f"Run Timestamp : {self.started_at}",
            f"Model         : {self.model or 'unknown'}",
            f"Design Name   : {design_name or 'N/A'}",
            f"Debug Dir     : {self.debug_dir or 'disabled'}",
            f"Total Pipeline Time: {self.total_time_seconds:.2f}s",
            "",
            "Stage Results:",
        ]
        for stage, (status, detail) in self.stages.items():
            suffix = f" ({detail})" if detail else ""
            lines.append(
                f"  {stage}: {status}{suffix} | {self._format_stage_metrics(stage)}"
            )

        with open(os.path.join(self.output_dir, "summary.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
