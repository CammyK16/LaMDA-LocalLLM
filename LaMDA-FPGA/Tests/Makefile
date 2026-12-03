# Makefile for LaMDA-FPGA Tests

# Import variables from root Makefile
ROOT_DIR := $(abspath ..)
include $(ROOT_DIR)/Makefile

TESTS_ROOT ?= $(ROOT_DIR)/Tests

# Default parameters
MODEL ?= $(if $(LLM_MODEL),$(LLM_MODEL),gpt-4o)
MAX_TOKENS ?= 30000
TEMPERATURE ?= 1.0
TOP_P ?= 1.0
FPGA_PART ?= xc7z020clg400-1
VERBOSE ?= 0
DEBUG ?= $(LAMDA_DEBUG)
USE_PROMPT_TEMPLATES ?= $(if $(LAMDA_USE_PROMPT_TEMPLATES),$(LAMDA_USE_PROMPT_TEMPLATES),1)

PROMPT_TEMPLATES_VALUE := $(filter 1 true TRUE yes YES on ON 0 false FALSE no NO off OFF,$(strip $(USE_PROMPT_TEMPLATES)))
ifneq ($(PROMPT_TEMPLATES_VALUE),$(strip $(USE_PROMPT_TEMPLATES)))
$(error USE_PROMPT_TEMPLATES must be one of 1, 0, true, false, yes, no, on, off)
endif
ifneq ($(words $(PROMPT_TEMPLATES_VALUE)),1)
$(error USE_PROMPT_TEMPLATES must be one of 1, 0, true, false, yes, no, on, off)
endif
PROMPT_TEMPLATES_ENABLED := $(filter 1 true TRUE yes YES on ON,$(PROMPT_TEMPLATES_VALUE))
PROMPT_TEMPLATES_FLAG = $(if $(PROMPT_TEMPLATES_ENABLED),--use-prompt-templates,--no-prompt-templates)

.PHONY: run_test help

# Run test pipeline with default parameters
# Usage: make run_test
# Usage: make MODEL=gemini-2.5-pro run_test
run_test:
	@echo "============================================================"
	@echo "Running test pipeline"
	@echo "Model: $(MODEL)"
	@echo "============================================================"
	@( \
		cd $(ROOT_DIR) && $(PYTHON) -B Tests/Run_Test.py \
			--model "$(MODEL)" \
			--max_tokens $(MAX_TOKENS) \
			--temperature $(TEMPERATURE) \
			--top_p $(TOP_P) \
			--fpga_part "$(FPGA_PART)" \
			$(PROMPT_TEMPLATES_FLAG) \
			$(if $(filter 1 true TRUE yes YES,$(VERBOSE)),--verbose,) \
			$(if $(filter 0 false FALSE no NO,$(DEBUG)),--no-debug,$(if $(filter 1 true TRUE yes YES,$(DEBUG)),--debug,$(if $(strip $(DEBUG)),--debug "$(DEBUG)",))) \
	)
	@echo "✅ Test pipeline completed!"

# Display help
help:
	@echo "============================================================"
	@echo "LaMDA-FPGA Tests Makefile"
	@echo "============================================================"
	@echo ""
	@echo "Available targets:"
	@echo "  run_test         - Run the test pipeline"
	@echo "                     Usage: make MODEL=gpt-4o run_test"
	@echo ""
	@echo "  help             - Display this help message"
	@echo ""
	@echo "Parameters:"
	@echo "  MODEL        - LLM model (default: gpt-4o)"
	@echo "  MAX_TOKENS   - Maximum tokens, including reasoning (default: 30000)"
	@echo "  TEMPERATURE  - Sampling temperature (default: 1.0)"
	@echo "  TOP_P        - Top-p value (default: 1.0)"
	@echo "  FPGA_PART    - Target FPGA part (default: xc7z020clg400-1)"
	@echo "  VERBOSE      - Verbose mode for runner (0/1, default: 0)"
	@echo "  DEBUG        - Stage debug logging in Tests/debug (0/1 or path, default: LAMDA_DEBUG)"
	@echo "  USE_PROMPT_TEMPLATES - Use stage prompt files (0/1, default: LAMDA_USE_PROMPT_TEMPLATES or 1)"
	@echo ""
	@echo "Examples:"
	@echo "  make run_test"
	@echo "  make MODEL=gemini-2.5-pro run_test"
	@echo "  make VERBOSE=1 run_test"
	@echo "  make USE_PROMPT_TEMPLATES=0 run_test"
	@echo "  make MODEL=gpt-4o MAX_TOKENS=4000 TEMPERATURE=0.7 TOP_P=0.95 run_test"
	@echo "============================================================"