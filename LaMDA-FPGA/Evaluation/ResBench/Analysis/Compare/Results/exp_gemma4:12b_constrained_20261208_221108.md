# FPGA design-generation comparison: gemma4:12b vs GPT-4o

## Result key

- `PASS`: All checks passed.
- `FAIL: Gen`: Design generation failed.
- `FAIL: FV`: Functional verification failed.
- `ERROR: Sim`: Simulation failed.
- `FAIL: Syn`: Synthesis failed.
- `FAIL: Imp`: Implementation failed.

Only the earliest failing stage is shown.
If one model passes and the other fails, the passing model's resource metrics are bold. Otherwise, bold metrics indicate the lower value; ties are bold in both columns.

| ID | Test | gemma4:12b | GPT-4o |
|---:|---|---|---|
| 1 | parity_8bit | **PASS**<br>*Res: 237 (15.25 tok/s); Gen: 72 (91.98 tok/s)*<br>**LUTs: 2** - **Longest delay: 7.31 ns** - **Total power: 1.06 W** | **PASS**<br>*Res: n/a (n/a tok/s); Gen: 138 (33.72 tok/s)*<br>**LUTs: 2** - Longest delay: 7.54 ns - Total power: 1.06 W |
| 2 | mux4to1 | **PASS**<br>*Res: 1367 (56.11 tok/s); Gen: 104 (64.41 tok/s)*<br>**LUTs: 1** - **Longest delay: 6.84 ns** - **Total power: 0.56 W** | **PASS**<br>*Res: n/a (n/a tok/s); Gen: 207 (68.59 tok/s)*<br>**LUTs: 1** - **Longest delay: 6.84 ns** - **Total power: 0.56 W** |
| 3 | majority | **PASS**<br>*Res: 716 (60.36 tok/s); Gen: 44 (98.74 tok/s)*<br>**LUTs: 1** - Longest delay: 6.63 ns - **Total power: 0.45 W** | **PASS**<br>*Res: n/a (n/a tok/s); Gen: 59 (32.29 tok/s)*<br>**LUTs: 1** - **Longest delay: 6.60 ns** - **Total power: 0.45 W** |
| 4 | bin_to_gray | **PASS**<br>*Res: 818 (51.79 tok/s); Gen: 63 (80.75 tok/s)*<br>**LUTs: 2** - Longest delay: 7.04 ns - **Total power: 1.67 W** | **PASS**<br>*Res: n/a (n/a tok/s); Gen: 122 (50.58 tok/s)*<br>**LUTs: 2** - **Longest delay: 6.97 ns** - Total power: 1.67 W |
| 5 | eq_comparator | **PASS**<br>*Res: 263 (52.83 tok/s); Gen: 36 (85.92 tok/s)*<br>**LUTs: 2** - **Longest delay: 7.70 ns** - **Total power: 0.32 W** | FAIL: FV<br>*Res: n/a (n/a tok/s); Gen: 84 (49.25 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a |
| 6 | decoder_2to4 | **PASS**<br>*Res: 1479 (53.70 tok/s); Gen: 59 (75.10 tok/s)*<br>**LUTs: 2** - **Longest delay: 7.12 ns** - **Total power: 1.04 W** | **PASS**<br>*Res: n/a (n/a tok/s); Gen: 117 (44.41 tok/s)*<br>**LUTs: 2** - Longest delay: 7.13 ns - **Total power: 1.04 W** |
| 7 | seven_segment_decoder | FAIL: FV<br>*Res: 4073 (48.29 tok/s); Gen: 200 (43.08 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a | FAIL: FV<br>*Res: n/a (n/a tok/s); Gen: 319 (77.02 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a |
| 8 | priority_encoder | **PASS**<br>*Res: 1115 (50.76 tok/s); Gen: 62 (64.44 tok/s)*<br>**LUTs: 1** - **Longest delay: 7.20 ns** - **Total power: 0.64 W** | **PASS**<br>*Res: n/a (n/a tok/s); Gen: 122 (53.88 tok/s)*<br>**LUTs: 1** - **Longest delay: 7.20 ns** - **Total power: 0.64 W** |
| 9 | fsm_3state | **PASS**<br>*Res: 993 (52.34 tok/s); Gen: 93 (55.66 tok/s)*<br>LUTs: 2 - Longest delay: 1.71 ns - **Total power: 0.11 W** | **PASS**<br>*Res: n/a (n/a tok/s); Gen: 140 (70.37 tok/s)*<br>**LUTs: 0** - **Longest delay: 0.79 ns** - Total power: 0.12 W |
| 10 | traffic_light | **PASS**<br>*Res: 1743 (57.50 tok/s); Gen: 115 (64.81 tok/s)*<br>**LUTs: 0** - **Longest delay: 1.05 ns** - **Total power: 0.11 W** | FAIL: FV<br>*Res: n/a (n/a tok/s); Gen: 206 (49.99 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a |
| 11 | elevator_controller | FAIL: FV<br>*Res: 2488 (53.41 tok/s); Gen: 161 (58.88 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a | FAIL: FV<br>*Res: n/a (n/a tok/s); Gen: 246 (44.64 tok/s)*<br>LUTs: 2 - Longest delay: 1.75 ns - Total power: 0.11 W |
| 12 | vending_machine | FAIL: FV<br>*Res: 801 (48.52 tok/s); Gen: 135 (57.78 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a | FAIL: FV<br>*Res: n/a (n/a tok/s); Gen: 217 (74.67 tok/s)*<br>LUTs: 1 - Longest delay: 2.25 ns - Total power: 0.11 W |
| 13 | int_sqrt | FAIL: Gen<br>*Res: 21927 (60.48 tok/s); Gen: 0 (n/a tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a | FAIL: FV<br>*Res: n/a (n/a tok/s); Gen: 179 (39.82 tok/s)*<br>LUTs: 200 - Longest delay: 43.34 ns - Total power: 7.19 W |
