# Makefile for ResBench Evaluation

# Import variables from root Makefile
ROOT_DIR := $(abspath ../..)
include $(ROOT_DIR)/Makefile

# ResBench configuration
RESBENCH_ROOT ?= $(ROOT_DIR)/Evaluation/ResBench
ANALYSIS_DIR ?= $(RESBENCH_ROOT)/Analysis

# Experiment parameters
ID_START ?= 1
ID_END ?= 5
ITER ?= 1
MODEL ?= $(if $(LLM_MODEL),$(LLM_MODEL),gpt-4o)
MAX_TOKENS ?= 30000
M_TOKENS ?= $(MAX_TOKENS)
TEMPERATURE ?= 1.5
TOP_P ?= 0.75
FPGA_PART ?= xc7z020clg400-1
DATASET_VARIANT ?= constrained
PREPROCESS_SEED ?=
USE_PROMPT_TEMPLATES ?= $(if $(LAMDA_USE_PROMPT_TEMPLATES),$(LAMDA_USE_PROMPT_TEMPLATES),1)
CLEAN_OUTPUTS ?= 0
OLLAMA_THINK ?= true
OLLAMA_THINK_LEVEL ?= low
export OLLAMA_THINK OLLAMA_THINK_LEVEL

VALID_PROMPT_TEMPLATE_VALUES := 1 0 true false yes no on off True False Yes No On Off TRUE FALSE YES NO ON OFF
PROMPT_TEMPLATE_TRUE_VALUES := 1 true yes on True Yes On TRUE YES ON
ifneq ($(filter $(USE_PROMPT_TEMPLATES),$(VALID_PROMPT_TEMPLATE_VALUES)),$(USE_PROMPT_TEMPLATES))
$(error USE_PROMPT_TEMPLATES must be one of: 1, 0, true, false, yes, no, on, off)
endif
ifneq ($(filter $(USE_PROMPT_TEMPLATES),$(PROMPT_TEMPLATE_TRUE_VALUES)),)
PROMPT_TEMPLATE_FLAG := --use-prompt-templates
else
PROMPT_TEMPLATE_FLAG := --no-prompt-templates
endif

VALID_CLEAN_OUTPUTS_VALUES := 1 0 true false yes no on off True False Yes No On Off TRUE FALSE YES NO ON OFF
CLEAN_OUTPUTS_TRUE_VALUES := 1 true yes on True Yes On TRUE YES ON
ifneq ($(filter $(CLEAN_OUTPUTS),$(VALID_CLEAN_OUTPUTS_VALUES)),$(CLEAN_OUTPUTS))
$(error CLEAN_OUTPUTS must be one of: 1, 0, true, false, yes, no, on, off)
endif
ifneq ($(filter $(CLEAN_OUTPUTS),$(CLEAN_OUTPUTS_TRUE_VALUES)),)
CLEAN_OUTPUTS_ENABLED := 1
else
CLEAN_OUTPUTS_ENABLED := 0
endif

# CSV processing parameters
JSON_FILE ?= exp_results.json
INPUT_CSV ?= full_results.csv
OUTPUT_CSV ?= summary_results.csv

.PHONY: preprocess_dataset preprocess_dataset_noconstraints run_llm_eda_resbench clean_experiments_log json_to_csv compress_csv generate_csv reorganize_results help

# Preprocess ResBench with the SECDA-DSE clock target and no hard resource limits
# Usage: make preprocess_dataset
preprocess_dataset:
	@echo "============================================================"
	@echo "Preprocessing ResBench Dataset"
	@echo "============================================================"
	@( \
		$(PYTHON) -B $(RESBENCH_ROOT)/Dataset/Preprocessed/ResBenchPreprocessing.py \
			--freq_min_mhz 200.0 \
			--freq_max_mhz 200.0 \
			$(if $(PREPROCESS_SEED),--seed $(PREPROCESS_SEED),) \
			--exclude_constraints_in_problem \
			--output_json_name problems_preprocessed.json \
	)
	@echo "✅ Dataset preprocessing completed!"

# Preprocess ResBench without clock constraints or hard resource limits
# Usage: make preprocess_dataset_noconstraints
preprocess_dataset_noconstraints:
	@echo "============================================================"
	@echo "Preprocessing ResBench Dataset (No Constraints in Problem)"
	@echo "============================================================"
	@( \
		$(PYTHON) -B $(RESBENCH_ROOT)/Dataset/Preprocessed/ResBenchPreprocessing.py \
			--freq_min_mhz 200.0 \
			--freq_max_mhz 200.0 \
			$(if $(PREPROCESS_SEED),--seed $(PREPROCESS_SEED),) \
			--exclude_constraints_in_problem \
			--exclude_timing_constraints \
			--output_json_name problems_preprocessed_noconstraints.json \
	)
	@echo "✅ No-constraints dataset preprocessing completed!"

# Run LLM-EDA pipeline on ResBench dataset
# Usage: make MODEL=gpt-4o run_llm_eda_resbench
# Usage: make MODEL=gemini-2.0-flash-exp ID_START=1 ID_END=10 ITER=5 run_llm_eda_resbench
run_llm_eda_resbench:
	@if [ -z "$(MODEL)" ]; then \
		echo "❌ Error: MODEL parameter is required. Usage: make MODEL=gpt-4o run_llm_eda_resbench"; \
		exit 1; \
	fi
	@echo "============================================================"
	@echo "Running ResBench Evaluation Pipeline"
	@echo "Model: $(MODEL)"
	@echo "Max tokens: $(M_TOKENS)"
	@echo "Design IDs: $(ID_START) to $(ID_END)"
	@echo "Iterations per design: $(ITER)"
	@echo "Dataset Variant: $(DATASET_VARIANT)"
	@echo "Prompt templates: $(USE_PROMPT_TEMPLATES)"
	@echo "Ollama thinking: $(OLLAMA_THINK) (level: $(OLLAMA_THINK_LEVEL))"
	@echo "Clean outputs after each iteration: $(CLEAN_OUTPUTS_ENABLED)"
	@echo "============================================================"
	@( \
		set -e; \
		timestamp=$$(date +"%Y%m%d_%H%M%S"); \
		for exp_id in $(shell seq $(ID_START) $(ID_END)); do \
			for iter in $(shell seq 1 $(ITER)); do \
				echo ""; \
				echo "▶ Iteration $$iter/$(ITER) for Design ID $$exp_id using $(MODEL)"; \
				cd $(ROOT_DIR) && $(PYTHON) -B Evaluation/ResBench/Run.py \
					--design_id $$exp_id \
					--model "$(MODEL)" \
					--max_tokens $(M_TOKENS) \
					--temperature $(TEMPERATURE) \
					--top_p $(TOP_P) \
					--fpga_part "$(FPGA_PART)" \
					--dataset_variant "$(DATASET_VARIANT)" \
					$(PROMPT_TEMPLATE_FLAG) \
					--output_json "exp_$(MODEL)_$(DATASET_VARIANT)_$${timestamp}.json" \
					--verbose; \
				if [ "$(CLEAN_OUTPUTS_ENABLED)" = "1" ]; then \
					rm -rf "$(ROOT_DIR)/Evaluation/ResBench/Outputs/"; \
				fi; \
			done \
		done \
	)
	@echo "✅ ResBench evaluation pipeline completed!"

# Convert JSON experiment results to full CSV
# Usage: make json_to_csv JSON_FILE=exp_results.json
json_to_csv:
	@if [ ! -f "$(ANALYSIS_DIR)/$(JSON_FILE)" ]; then \
		echo "❌ Error: JSON file $(ANALYSIS_DIR)/$(JSON_FILE) not found"; \
		exit 1; \
	fi
	@echo "============================================================"
	@echo "Converting JSON to CSV"
	@echo "Input: $(JSON_FILE)"
	@echo "Output: $(INPUT_CSV)"
	@echo "============================================================"
	@$(PYTHON) -c "from Analysis.ResBenchAnalysis import json_to_csv; \
		json_to_csv('$(ANALYSIS_DIR)/$(JSON_FILE)', '$(ANALYSIS_DIR)/$(INPUT_CSV)')"
	@echo "✅ CSV file generated at $(ANALYSIS_DIR)/$(INPUT_CSV)"

# Compress full CSV to summary CSV
# Usage: make compress_csv INPUT_CSV=full_results.csv OUTPUT_CSV=summary_results.csv
compress_csv:
	@if [ ! -f "$(ANALYSIS_DIR)/$(INPUT_CSV)" ]; then \
		echo "❌ Error: CSV file $(ANALYSIS_DIR)/$(INPUT_CSV) not found"; \
		exit 1; \
	fi
	@echo "============================================================"
	@echo "Compressing CSV"
	@echo "Input: $(INPUT_CSV)"
	@echo "Output: $(OUTPUT_CSV)"
	@echo "============================================================"
	@$(PYTHON) -c "from Analysis.ResBenchAnalysis import compress_csv; \
		compress_csv('$(ANALYSIS_DIR)/$(INPUT_CSV)', '$(ANALYSIS_DIR)/$(OUTPUT_CSV)')"
	@echo "✅ Compressed CSV file generated at $(ANALYSIS_DIR)/$(OUTPUT_CSV)"

# Generate both full and summary CSV from JSON (runs both steps)
# Usage: make generate_csv JSON_FILE=exp_results.json
generate_csv: json_to_csv
	@$(MAKE) compress_csv INPUT_CSV=$(INPUT_CSV) OUTPUT_CSV=$(OUTPUT_CSV)
	@echo "============================================================"
	@echo "✅ CSV generation complete!"
	@echo "   Full results: $(ANALYSIS_DIR)/$(INPUT_CSV)"
	@echo "   Summary: $(ANALYSIS_DIR)/$(OUTPUT_CSV)"
	@echo "============================================================"

# Reorganize experiment results into proper directory structure
# Usage: make reorganize_results JSON_FILE=exp_gpt-4o_20260113_113910.json
reorganize_results:
	@if [ -z "$(JSON_FILE)" ]; then \
		echo "❌ Error: JSON_FILE parameter is required."; \
		echo "Usage: make JSON_FILE=exp_gpt-4o_20260113_113910.json reorganize_results"; \
		exit 1; \
	fi
	@echo "============================================================"
	@echo "Reorganizing Experiment Results"
	@echo "JSON File: $(JSON_FILE)"
	@echo "============================================================"
	@$(PYTHON) -c "from Analysis.ResBenchAnalysis import PostProcessor; \
		PostProcessor.reorganize_experiment_results('$(ANALYSIS_DIR)', '$(JSON_FILE)', '$(INPUT_CSV)', '$(OUTPUT_CSV)')"
	@echo "✅ Reorganization complete!"

# Clean experiment logs
# Usage: make clean_experiments_log
clean_experiments_log:
	@echo "Cleaning experiment logs..."
	@rm -f $(RESBENCH_ROOT)/runs/exp*.json
	@echo "✅ Experiment logs cleaned!"

# Display help
help:
	@echo "============================================================"
	@echo "ResBench Evaluation Makefile"
	@echo "============================================================"
	@echo ""
	@echo "Available targets:"
	@echo "  preprocess_dataset     - Preprocess the ResBench dataset"
	@echo "                           Usage: make preprocess_dataset"
	@echo ""
	@echo "  preprocess_dataset_noconstraints - Preprocess dataset without constraints in Problem text"
	@echo "                           Usage: make preprocess_dataset_noconstraints"
	@echo ""
	@echo "  run_llm_eda_resbench   - Run LLM-EDA pipeline on ResBench"
	@echo "                           Usage: make MODEL=gpt-4o run_llm_eda_resbench"
	@echo "                           Set CLEAN_OUTPUTS=1 to delete generated Outputs after each iteration (default: 0)"
	@echo ""
	@echo "  json_to_csv            - Convert JSON results to full CSV"
	@echo "                           Usage: make JSON_FILE=exp_results.json json_to_csv"
	@echo ""
	@echo "  compress_csv           - Compress full CSV to summary CSV"
	@echo "                           Usage: make compress_csv INPUT_CSV=full.csv OUTPUT_CSV=summary.csv"
	@echo ""
	@echo "  generate_csv           - Generate both full and summary CSV from JSON"
	@echo "                           Usage: make JSON_FILE=exp_results.json generate_csv"
	@echo ""
	@echo "  reorganize_results     - Reorganize experiment results"
	@echo "                           Usage: make JSON_FILE=exp_gpt-4o_20260318.json reorganize_results"
	@echo ""
	@echo "  clean_experiments_log  - Clean experiment log files"
	@echo "                           Usage: make clean_experiments_log"
	@echo ""
	@echo "  help                   - Display this help message"
	@echo ""
	@echo "Parameters:"
	@echo "  MODEL        - LLM model to use (required for run_llm_eda_resbench)"
	@echo "  MAX_TOKENS   - Maximum generated tokens, including reasoning (default: 30000)"
	@echo "  M_TOKENS     - Legacy alias for MAX_TOKENS"
	@echo "  ID_START     - Starting design ID (default: 1)"
	@echo "  ID_END       - Ending design ID (default: 56)"
	@echo "  ITER         - Number of iterations per design (default: 1)"
	@echo "  DATASET_VARIANT - constrained|noconstraints (default: constrained)"
	@echo "  USE_PROMPT_TEMPLATES - 1/true/yes/on or 0/false/no/off (default: LAMDA_USE_PROMPT_TEMPLATES or 1)"
	@echo "  CLEAN_OUTPUTS - 1/true/yes/on deletes generated Outputs after each iteration; default 0 keeps them"
	@echo "  PREPROCESS_SEED - Integer seed for deterministic preprocessing (optional)"
	@echo "  JSON_FILE    - Input JSON file name (default: exp_results.json)"
	@echo "  INPUT_CSV    - Input CSV file name (default: full_results.csv)"
	@echo "  OUTPUT_CSV   - Output CSV file name (default: summary_results.csv)"
	@echo ""
	@echo "Examples:"
	@echo "  make preprocess_dataset"
	@echo "  make PREPROCESS_SEED=123 preprocess_dataset"
	@echo "  make PREPROCESS_SEED=123 preprocess_dataset_noconstraints"
	@echo "  make preprocess_dataset_noconstraints"
	@echo "  make MODEL=gpt-4o run_llm_eda_resbench"
	@echo "  make MODEL=gpt-4o CLEAN_OUTPUTS=1 run_llm_eda_resbench"
	@echo "  make MODEL=gpt-4o DATASET_VARIANT=noconstraints run_llm_eda_resbench"
	@echo "  make MODEL=qwen3.6:35b-a3b USE_PROMPT_TEMPLATES=0 ID_START=1 ID_END=8 run_llm_eda_resbench"
	@echo "  make MODEL=gemini-2.0-flash-exp ID_START=1 ID_END=10 ITER=5 run_llm_eda_resbench"
	@echo "  make JSON_FILE=exp_gpt-4o_20260318.json generate_csv"
	@echo "  make JSON_FILE=exp_gpt-4o_20260318.json reorganize_results"
	@echo "============================================================"
