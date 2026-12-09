"""
ResBench Evaluation Pipeline.
Orchestrates the complete LaMDA-FPGA workflow for FPGA design generation and evaluation.
"""

import os
import re
import sys
import time
import argparse

# Add parent directories to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from LLM_Interface.LLMClient import LLMClient
from EDA_Interface.Vivado import VivadoInterface
from Evaluation.ResBench.Dataset.Preprocessed.ResBenchPreprocessing import get_design_from_dataset
from Evaluation.ResBench.Analysis.ResBenchAnalysis import log_results
from utils import (
    DEFAULT_CLOCK_PERIOD_NS,
    DEFAULT_FPGA_PART,
    SYSTEM_PROMPT,
    DESIGN_PROMPT,
    create_outputs_folder,
    check_simulation_passed,
    render_prompt_template,
)


# Directory paths - use absolute paths to avoid issues
RESBENCH_DIR = os.path.dirname(os.path.abspath(__file__))
DATASET_DIR = os.path.join(RESBENCH_DIR, "Dataset", "Preprocessed")
ANALYSIS_DIR = os.path.join(RESBENCH_DIR, "Analysis")
OUTPUTS_DIR = os.path.join(RESBENCH_DIR, "Outputs")
DESIGN_FILES_DIR = os.path.join(OUTPUTS_DIR, "Design_Files")
VIVADO_PROJECT_DIR = os.path.join(OUTPUTS_DIR, "vivado_project")
VIVADO_LOGS_DIR = os.path.join(OUTPUTS_DIR, "vivado_logs")
VIVADO_REPORTS_DIR = os.path.join(VIVADO_PROJECT_DIR, "reports")
TCL_DIR = os.path.join(RESBENCH_DIR, "..", "..", "EDA_Interface", "Vivado")
TCL_DIR = os.path.abspath(TCL_DIR)
DATASET_FILES = {
    "constrained": "problems_preprocessed.json",
    "noconstraints": "problems_preprocessed_noconstraints.json",
}
PROMPT_TEMPLATE_DIR = os.path.join(RESBENCH_DIR, "templates")
PROMPT_TEMPLATE_NAME = "design_v1.txt"
PROMPT_TEMPLATE_VERSION = "design_v1"
PROMPT_TEMPLATE_FIELDS = {
    "task_context",
    "fpga_part",
    "default_clock_period_ns",
}
PROMPT_MARKERS = (
    "// Start Design name",
    "// End Design name",
    "// Start Verilog Design",
    "// End Verilog Design",
)


def _parse_prompt_templates_toggle(value, source):
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(
        f"{source} must be one of: 1, 0, true, false, yes, no, on, off."
    )


def _extract_expected_module(task_context):
    matches = re.findall(
        r"(?m)^module:\s*([A-Za-z_][A-Za-z0-9_$]*)\s*$", task_context
    )
    if len(matches) != 1:
        raise ValueError(
            "ResBench task context must contain exactly one valid `module:` field."
        )
    return matches[0]


def _validate_and_extract_response(content, expected_module):
    if not isinstance(content, str):
        raise ValueError("RTL design response must be text.")

    lines = content.splitlines()
    marker_positions = {}
    for marker in PROMPT_MARKERS:
        positions = [index for index, line in enumerate(lines) if line == marker]
        if len(positions) != 1:
            raise ValueError(
                f"RTL design response must contain the exact marker line "
                f"{marker!r} exactly once."
            )
        marker_positions[marker] = positions[0]

    ordered_positions = [marker_positions[marker] for marker in PROMPT_MARKERS]
    if ordered_positions != sorted(ordered_positions):
        raise ValueError("RTL design response markers are out of order.")

    name_lines = [
        line.strip()
        for line in lines[
            marker_positions["// Start Design name"] + 1:
            marker_positions["// End Design name"]
        ]
        if line.strip()
    ]
    if len(name_lines) != 1 or name_lines[0] != expected_module:
        received_name = "\n".join(name_lines) if name_lines else "<empty>"
        raise ValueError(
            f"Generated design name must exactly match dataset module "
            f"{expected_module!r}; received {received_name!r}."
        )

    rtl_lines = lines[
        marker_positions["// Start Verilog Design"] + 1:
        marker_positions["// End Verilog Design"]
    ]
    if rtl_lines and rtl_lines[0].strip().startswith("```"):
        rtl_lines = rtl_lines[1:]
    if rtl_lines and rtl_lines[-1].strip().startswith("```"):
        rtl_lines = rtl_lines[:-1]
    rtl = "\n".join(rtl_lines).strip()

    source_without_comments = re.sub(r"/\*.*?\*/", "", rtl, flags=re.DOTALL)
    source_without_comments = re.sub(
        r"(?m)//.*?$", "", source_without_comments
    )
    declared_modules = re.findall(
        r"(?m)^\s*module\s+(?:automatic\s+)?([A-Za-z_][A-Za-z0-9_$]*)\b",
        source_without_comments,
    )
    if declared_modules != [expected_module]:
        raise ValueError(
            f"RTL must declare exactly one module named {expected_module}; "
            f"found: {', '.join(declared_modules) or 'none'}."
        )
    return expected_module, rtl


def create_output_directories(output_dir=OUTPUTS_DIR):
    """Create necessary output directories for one ResBench run."""
    design_files_dir = os.path.join(output_dir, "Design_Files")
    vivado_project_dir = os.path.join(output_dir, "vivado_project")
    vivado_logs_dir = os.path.join(output_dir, "vivado_logs")
    vivado_reports_dir = os.path.join(vivado_project_dir, "reports")
    create_outputs_folder(
        design_files_dir,
        vivado_project_dir,
        vivado_logs_dir,
        os.path.join(vivado_reports_dir, "Synthesis"),
        os.path.join(vivado_reports_dir, "Implementation")
    )


class ResBenchPipeline:
    """Main pipeline orchestrator for ResBench evaluation."""
    
    def __init__(self, args):
        self.args = args
        self.llm_client = LLMClient(args.model)
        self.vivado = VivadoInterface()
        self.design_name = None
        self.total_tokens = 0
        self.total_llm_time = 0.0
        self.pipeline_error = None
        self.pipeline_error_stage = None
        self.generation_passed = False
        self.generated_design_path = None
        self._configure_output_paths()
        self.dataset_path = self._resolve_dataset_path()

    def _configure_output_paths(self):
        run_id = f"design_{self.args.design_id}_{time.time_ns()}"
        self.run_output_dir = os.path.join(OUTPUTS_DIR, run_id)
        self.design_files_dir = os.path.join(self.run_output_dir, "Design_Files")
        self.vivado_project_dir = os.path.join(self.run_output_dir, "vivado_project")
        self.vivado_logs_dir = os.path.join(self.run_output_dir, "vivado_logs")
        self.vivado_reports_dir = os.path.join(self.vivado_project_dir, "reports")

    def _resolve_dataset_path(self):
        """Resolve dataset path from explicit file or variant selection."""
        if self.args.dataset_file:
            if os.path.isabs(self.args.dataset_file):
                return self.args.dataset_file
            return os.path.join(DATASET_DIR, self.args.dataset_file)

        dataset_name = DATASET_FILES[self.args.dataset_variant]
        return os.path.join(DATASET_DIR, dataset_name)
    
    def run(self):
        """Execute the complete ResBench evaluation pipeline."""
        try:
            if not hasattr(self, "run_output_dir"):
                self._configure_output_paths()
            create_output_directories(self.run_output_dir)
            print(f"Run artifacts: {self.run_output_dir}")

            prompt_file = get_design_from_dataset(
                self.dataset_path,
                self.design_files_dir,
                self.args.design_id, 
                self.args.verbose
            )
            
            if not prompt_file:
                print(f"Failed to load design ID {self.args.design_id}")
                return 0
            
            if self.args.verbose:
                print("\n=== Generating Verilog Design ===")
            try:
                self._generate_design(prompt_file)
            except KeyboardInterrupt:
                self.pipeline_error_stage = "generation"
                self.pipeline_error = "Generation interrupted by user."
                print("Generation interrupted; saving partial generation metrics.")
                self._log_results(
                    sim_passed=False,
                    eda_time=0.0,
                    pipeline_error=self.pipeline_error,
                )
                return 0
            except Exception as e:
                self.pipeline_error_stage = "generation"
                self.pipeline_error = str(e)
                print(f"Generation stage failed with error: {e}")
                self._log_results(
                    sim_passed=False,
                    eda_time=0.0,
                    pipeline_error=self.pipeline_error,
                )
                return 0

            sim_passed = False
            eda_start_time = time.time()

            if self.args.verbose:
                print("\n=== Running Simulation ===")
            try:
                sim_passed = self._run_simulation()
            except Exception as e:
                # Keep the run loggable in JSON even if Vivado exits non-zero.
                self.pipeline_error_stage = "simulation"
                self.pipeline_error = str(e)
                sim_passed = False
                print(f"Simulation stage failed with error: {e}")

            if sim_passed and not self.pipeline_error:
                if self.args.verbose:
                    print("\n=== Running Synthesis ===")
                try:
                    self._run_synthesis()
                except Exception as e:
                    self.pipeline_error_stage = "synthesis"
                    self.pipeline_error = str(e)
                    print(f"Synthesis stage failed with error: {e}")

                if not self.pipeline_error:
                    if self.args.verbose:
                        print("\n=== Running Implementation ===")
                    try:
                        self._run_implementation()
                    except Exception as e:
                        self.pipeline_error_stage = "implementation"
                        self.pipeline_error = str(e)
                        print(f"Implementation stage failed with error: {e}")
            else:
                if self.args.verbose:
                    print("\nSimulation failed. Skipping synthesis and implementation.")
            
            eda_time = time.time() - eda_start_time
            
            if self.args.verbose:
                print("\n=== Logging Results ===")
            self._log_results(sim_passed, eda_time, self.pipeline_error)
            
            if self.pipeline_error:
                print(f"Pipeline completed with stage failure in {self.pipeline_error_stage}.")
                return 0

            if self.args.verbose:
                print("\n=== Pipeline Completed Successfully ===")
            
            return 1
            
        except Exception as e:
            print(f"Pipeline failed with error: {e}")
            import traceback
            traceback.print_exc()
            return 0
    
    def _generate_design(self, prompt_file):
        """Generate Verilog design from dataset prompt."""
        with open(prompt_file, "r", encoding="utf-8") as prompt_file_handle:
            prompt_content = prompt_file_handle.read()

        expected_module = _extract_expected_module(prompt_content)
        full_prompt = self._build_design_prompt(prompt_content)
        start_time = time.time()
        generation_completed = False
        run_output_dir = getattr(self, "run_output_dir", DESIGN_FILES_DIR)
        reasoning_path = os.path.join(run_output_dir, "llm_reasoning.txt")
        try:
            with open(reasoning_path, "w", encoding="utf-8") as reasoning_file:
                def save_reasoning_chunk(chunk):
                    reasoning_file.write(chunk)
                    reasoning_file.flush()

                content, tokens = self.llm_client.generate_content(
                    prompt=full_prompt,
                    system_prompt=SYSTEM_PROMPT,
                    max_tokens=self.args.max_tokens,
                    temperature=self.args.temperature,
                    top_p=self.args.top_p,
                    verbose=self.args.verbose,
                    reasoning_callback=save_reasoning_chunk,
                    force_generation_on_repetition=True,
                )
            generation_completed = True
        finally:
            exec_time = time.time() - start_time
            self.total_llm_time += exec_time
            if generation_completed:
                self.total_tokens += tokens
            else:
                self.total_tokens += getattr(
                    self.llm_client, "last_token_count", 0
                )

        response_path = os.path.join(run_output_dir, "llm_response.txt")
        with open(response_path, "w", encoding="utf-8") as response_file:
            response_file.write(content if isinstance(content, str) else repr(content))

        self.design_name, rtl = _validate_and_extract_response(
            content, expected_module
        )
        design_files_dir = getattr(self, "design_files_dir", DESIGN_FILES_DIR)
        self.generated_design_path = os.path.join(
            design_files_dir, f"{self.design_name}.v"
        )
        with open(self.generated_design_path, "w", encoding="utf-8") as design_file:
            design_file.write(rtl)
        self.generation_passed = True

        if self.args.verbose:
            print(f"Design '{self.design_name}' generated ({tokens} tokens, {exec_time:.2f}s)")

    def _build_design_prompt(self, task_context):
        """Build the single user prompt for the selected ResBench prompt mode."""
        if self.args.use_prompt_templates:
            template_path = os.path.join(
                PROMPT_TEMPLATE_DIR, PROMPT_TEMPLATE_NAME
            )
            return render_prompt_template(
                template_path,
                {
                    "task_context": task_context,
                    "fpga_part": self.args.fpga_part,
                    "default_clock_period_ns": f"{DEFAULT_CLOCK_PERIOD_NS:.3f}",
                },
                PROMPT_TEMPLATE_FIELDS,
            )
        return f"{task_context}\n\n{DESIGN_PROMPT}"
    
    def _run_simulation(self):
        """Run Vivado simulation."""
        vivado_project_dir = getattr(self, "vivado_project_dir", VIVADO_PROJECT_DIR)
        vivado_logs_dir = getattr(self, "vivado_logs_dir", VIVADO_LOGS_DIR)
        design_files_dir = getattr(self, "design_files_dir", DESIGN_FILES_DIR)
        self.vivado.run_vivado(
            project_name=self.design_name,
            project_dir=vivado_project_dir,
            log_path=vivado_logs_dir,
            design_files_dir=design_files_dir,
            fpga_part=self.args.fpga_part,
            mode='sim',
            verbose=self.args.verbose
        )
        
        sim_log = os.path.join(
            vivado_project_dir,
            f"{self.design_name}.sim",
            "sim_1",
            "behav",
            "xsim",
            "simulate.log",
        )
        return check_simulation_passed(sim_log, verbose=self.args.verbose)
    
    def _run_synthesis(self):
        """Run Vivado synthesis."""
        vivado_project_dir = getattr(self, "vivado_project_dir", VIVADO_PROJECT_DIR)
        vivado_logs_dir = getattr(self, "vivado_logs_dir", VIVADO_LOGS_DIR)
        design_files_dir = getattr(self, "design_files_dir", DESIGN_FILES_DIR)
        self.vivado.run_vivado(
            project_name=self.design_name,
            project_dir=vivado_project_dir,
            log_path=vivado_logs_dir,
            design_files_dir=design_files_dir,
            fpga_part=self.args.fpga_part,
            mode='synth',
            verbose=self.args.verbose
        )
    
    def _run_implementation(self):
        """Run Vivado implementation."""
        vivado_project_dir = getattr(self, "vivado_project_dir", VIVADO_PROJECT_DIR)
        vivado_logs_dir = getattr(self, "vivado_logs_dir", VIVADO_LOGS_DIR)
        design_files_dir = getattr(self, "design_files_dir", DESIGN_FILES_DIR)
        self.vivado.run_vivado(
            project_name=self.design_name,
            project_dir=vivado_project_dir,
            log_path=vivado_logs_dir,
            design_files_dir=design_files_dir,
            fpga_part=self.args.fpga_part,
            mode='impl',
            verbose=self.args.verbose
        )
    
    def _log_results(self, sim_passed, eda_time, pipeline_error=None):
        """Log experimental results."""
        vivado_reports_dir = getattr(
            self, "vivado_reports_dir", VIVADO_REPORTS_DIR
        )
        vivado_logs_dir = getattr(self, "vivado_logs_dir", VIVADO_LOGS_DIR)
        if self.generation_passed:
            power_report = os.path.join(vivado_reports_dir, "implementation", "power_report.txt")
            utilization_report = os.path.join(vivado_reports_dir, "implementation", "utilization_report.txt")
            timing_report = os.path.join(vivado_reports_dir, "implementation", "timing_report.txt")
            simulation_log = os.path.join(vivado_logs_dir, f"{self.design_name}_sim.log")
            synthesis_log = os.path.join(vivado_logs_dir, f"{self.design_name}_synth.log")
            implementation_log = os.path.join(vivado_logs_dir, f"{self.design_name}_impl.log")
        else:
            power_report = utilization_report = timing_report = None
            simulation_log = synthesis_log = implementation_log = None
        
        if power_report and not os.path.exists(power_report):
            power_report = None
        if utilization_report and not os.path.exists(utilization_report):
            utilization_report = None
        if timing_report and not os.path.exists(timing_report):
            timing_report = None
        if simulation_log and not os.path.exists(simulation_log):
            simulation_log = None
        if synthesis_log and not os.path.exists(synthesis_log):
            synthesis_log = None
        if implementation_log and not os.path.exists(implementation_log):
            implementation_log = None
        
        output_json = os.path.join(ANALYSIS_DIR, self.args.output_json)
        prompt_mode = "template" if self.args.use_prompt_templates else "legacy"
        prompt_template_version = (
            PROMPT_TEMPLATE_VERSION if self.args.use_prompt_templates else None
        )
        
        module_info = log_results(
            llm_model=self.args.model,
            token_count=self.total_tokens,
            llm_time=self.total_llm_time,
            eda_time=eda_time,
            design_id=self.args.design_id,
            problems_json_path=self.dataset_path,
            output_json_path=output_json,
            power_report_path=power_report,
            utilization_report_path=utilization_report,
            timing_report_path=timing_report,
            simulation_log_path=simulation_log,
            synthesis_log_path=synthesis_log,
            implementation_log_path=implementation_log,
            sim_passed=sim_passed,
            simulation_error=pipeline_error,
            verilog_path=(
                self.generated_design_path if self.generation_passed else None
            ),
            prompt_mode=prompt_mode,
            prompt_template_version=prompt_template_version,
            generation_passed=self.generation_passed,
            pipeline_error_stage=self.pipeline_error_stage,
            generation_metrics=getattr(
                self.llm_client, "last_generation_metrics", None
            ),
            stopped_repetition=getattr(
                self.llm_client, "last_stopped_repetition", False
            ),
        )

        self._print_result_summary(module_info, output_json)
        
        if self.args.verbose:
            print(f"Results logged to {output_json}")

    def _print_result_summary(self, module_info, output_json):
        """Print a compact summary of the logged JSON result entry."""
        if not module_info:
            return

        summary_keys = [
            "ID",
            "module",
            "llm_model",
            "Generation",
            "stoppedRepetition",
            "prompt_mode",
            "prompt_template_version",
            "token_count",
            "llm_time [s]",
            "reasoning_time [s]",
            "response_generation_time [s]",
            "reasoning_tokens_per_second_estimate",
            "response_tokens_per_second_estimate",
            "eda_time [s]",
            "Functional Verification",
            "Synthesis",
            "Implementation",
            "LUTs",
            "Slack [ns]",
            "Data Path Delay [ns]",
            "LUTConstraint",
            "DelayConstraint",
        ]

        print("\n=== ResBench Run Summary ===")
        for key in summary_keys:
            if key in module_info:
                print(f"{key}: {module_info[key]}")
        print(f"Results JSON: {output_json}")


def parse_arguments():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Run ResBench evaluation pipeline for FPGA design with LLMs",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    
    parser.add_argument("--design_id", type=int, required=True,
                       help="Design ID from ResBench dataset (1-56)")
    
    parser.add_argument("--model", type=str, default=os.getenv("LLM_MODEL", "gpt-4o"),
                       help="LLM model name (e.g., gpt-4o, gemini-2.0-flash-exp)")
    parser.add_argument(
        "--max_tokens",
        type=int,
        default=int(os.getenv("MAX_TOKENS", "30000")),
        help="Maximum generated tokens, including reasoning",
    )
    parser.add_argument("--temperature", type=float, default=1.0,
                       help="Temperature for LLM sampling")
    parser.add_argument("--top_p", type=float, default=1.0,
                       help="Top-p for LLM sampling")
    
    parser.add_argument("--fpga_part", type=str, default=DEFAULT_FPGA_PART,
                       help="FPGA part number for Vivado")
    
    parser.add_argument("--output_json", type=str, default="exp_results.json",
                       help="Output JSON filename for results")
    parser.add_argument(
        "--dataset_variant",
        type=str,
        choices=["constrained", "noconstraints"],
        default="constrained",
        help="Dataset variant to use from Dataset/Preprocessed"
    )
    parser.add_argument(
        "--dataset_file",
        type=str,
        default=None,
        help="Optional explicit dataset filename or absolute path (overrides --dataset_variant)"
    )
    parser.add_argument("--verbose", action="store_true",
                       help="Enable verbose logging")
    template_group = parser.add_mutually_exclusive_group()
    template_group.add_argument(
        "--use-prompt-templates",
        dest="use_prompt_templates",
        action="store_true",
        help="Use Evaluation/ResBench/templates/design_v1.txt.",
    )
    template_group.add_argument(
        "--no-prompt-templates",
        dest="use_prompt_templates",
        action="store_false",
        help="Use the legacy inline design prompt as a baseline.",
    )
    parser.set_defaults(use_prompt_templates=None)

    args = parser.parse_args()
    if args.use_prompt_templates is None:
        try:
            args.use_prompt_templates = _parse_prompt_templates_toggle(
                os.getenv("LAMDA_USE_PROMPT_TEMPLATES", "1"),
                "LAMDA_USE_PROMPT_TEMPLATES",
            )
        except ValueError as exc:
            parser.error(str(exc))
    return args


def main():
    """Main entry point for the ResBench evaluation pipeline."""
    args = parse_arguments()
    
    print("=" * 60)
    print("ResBench Evaluation Pipeline")
    print("=" * 60)
    print(f"Design ID: {args.design_id}")
    print(f"Model: {args.model}")
    print(f"FPGA Part: {args.fpga_part}")
    print(f"Dataset Variant: {args.dataset_variant}")
    print(f"Prompt Mode: {'template' if args.use_prompt_templates else 'legacy'}")
    if args.dataset_file:
        print(f"Dataset File Override: {args.dataset_file}")
    print("=" * 60)
    
    pipeline = ResBenchPipeline(args)
    result = pipeline.run()
    
    return result


if __name__ == "__main__":
    exit(0 if main() else 1)