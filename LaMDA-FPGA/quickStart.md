# Set up Environment
cd /home/cammy/Diss/LaMDA/LaMDA-FPGA
source activate.sh

# Test Environment
curl http://127.0.0.1:11434/api/tags
$VIVADO_PATH -version
make check_env

# Run Test
cd Tests
make MAX_TOKENS=60000 DEBUG_LLM=1 run_test