# FPGA design-generation comparison: gemma4:12b vs GPT-4o

## Result key

- `PASS`: All checks passed.
- `FAIL: Gen`: Design generation failed.
- `FAIL: FV`: Functional verification failed.
- `ERROR: Sim`: Simulation failed.
- `FAIL: Syn`: Synthesis failed.
- `FAIL: Imp`: Implementation failed.
- For multiple runs, statuses are counted as `PASS: n` or `FAIL (reason): n`.

For each run, only its earliest failing stage is counted.
If one model passes and the other fails, the passing model's resource metrics are bold. Otherwise, bold metrics indicate the lower value; ties are bold in both columns.

| ID | Test | gemma4:12b | GPT-4o |
|---:|---|---|---|
| 1 | parity_8bit | **PASS**<br>*Res: 749 (32.52 tok/s); Gen: 75 (91.42 tok/s)*<br>**LUTs: 2** - **Longest delay: 7.33 ns** - Total power: 1.06 W | PASS: 5<br>*Res: n/a (n/a tok/s); Gen: 138 (33.72 tok/s)*<br>**LUTs: 2** - Longest delay: 7.54 ns - **Total power: 1.06 W** |
| 2 | mux4to1 | **PASS**<br>*Res: 1654 (59.68 tok/s); Gen: 102 (68.80 tok/s)*<br>**LUTs: 1** - **Longest delay: 6.84 ns** - **Total power: 0.56 W** | PASS: 5<br>*Res: n/a (n/a tok/s); Gen: 207 (68.59 tok/s)*<br>**LUTs: 1** - **Longest delay: 6.84 ns** - **Total power: 0.56 W** |
| 3 | majority | **PASS**<br>*Res: 911 (68.57 tok/s); Gen: 44 (108.67 tok/s)*<br>**LUTs: 1** - Longest delay: 6.63 ns - **Total power: 0.45 W** | PASS: 5<br>*Res: n/a (n/a tok/s); Gen: 59 (32.29 tok/s)*<br>**LUTs: 1** - **Longest delay: 6.60 ns** - **Total power: 0.45 W** |
| 4 | bin_to_gray | **PASS**<br>*Res: 1513 (57.84 tok/s); Gen: 36 (91.01 tok/s)*<br>**LUTs: 2** - Longest delay: 7.04 ns - **Total power: 1.67 W** | PASS: 5<br>*Res: n/a (n/a tok/s); Gen: 122 (50.58 tok/s)*<br>**LUTs: 2** - **Longest delay: 6.97 ns** - Total power: 1.67 W |
| 5 | eq_comparator | **PASS**<br>*Res: 436 (64.23 tok/s); Gen: 36 (87.61 tok/s)*<br>**LUTs: 2** - **Longest delay: 7.70 ns** - **Total power: 0.32 W** | FAIL (FV): 5<br>*Res: n/a (n/a tok/s); Gen: 84 (49.25 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a |
| 6 | decoder_2to4 | **PASS**<br>*Res: 2223 (62.22 tok/s); Gen: 52 (67.67 tok/s)*<br>**LUTs: 2** - **Longest delay: 7.12 ns** - **Total power: 1.04 W** | PASS: 5<br>*Res: n/a (n/a tok/s); Gen: 117 (44.41 tok/s)*<br>**LUTs: 2** - Longest delay: 7.13 ns - **Total power: 1.04 W** |
| 7 | seven_segment_decoder | FAIL: FV<br>*Res: 6170 (47.48 tok/s); Gen: 184 (52.08 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a | FAIL (FV): 5<br>*Res: n/a (n/a tok/s); Gen: 319 (77.02 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a |
| 8 | priority_encoder | **PASS**<br>*Res: 1008 (64.80 tok/s); Gen: 62 (75.99 tok/s)*<br>**LUTs: 1** - **Longest delay: 7.20 ns** - **Total power: 0.64 W** | PASS: 5<br>*Res: n/a (n/a tok/s); Gen: 122 (53.88 tok/s)*<br>**LUTs: 1** - **Longest delay: 7.20 ns** - **Total power: 0.64 W** |
| 9 | fsm_3state | **PASS**<br>*Res: 1698 (61.73 tok/s); Gen: 128 (67.23 tok/s)*<br>LUTs: 2 - Longest delay: 1.71 ns - **Total power: 0.11 W** | PASS: 5<br>*Res: n/a (n/a tok/s); Gen: 140 (70.37 tok/s)*<br>**LUTs: 0** - **Longest delay: 0.79 ns** - Total power: 0.12 W |
| 10 | traffic_light | **PASS**<br>*Res: 1599 (66.71 tok/s); Gen: 133 (76.08 tok/s)*<br>**LUTs: 0** - **Longest delay: 1.05 ns** - **Total power: 0.11 W** | FAIL (FV): 5<br>*Res: n/a (n/a tok/s); Gen: 206 (49.99 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a |
| 11 | elevator_controller | **PASS**<br>*Res: 2275 (62.81 tok/s); Gen: 132 (64.64 tok/s)*<br>**LUTs: 3** - **Longest delay: 1.46 ns** - **Total power: 0.11 W** | PASS: 4, FAIL (FV): 1<br>*Res: n/a (n/a tok/s); Gen: 246 (44.64 tok/s)*<br>LUTs: 2 - Longest delay: 1.75 ns - Total power: 0.11 W |
| 12 | vending_machine | FAIL: FV<br>*Res: 1884 (61.29 tok/s); Gen: 147 (65.73 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a | PASS: 2, FAIL (FV): 3<br>*Res: n/a (n/a tok/s); Gen: 217 (74.67 tok/s)*<br>LUTs: 1 - Longest delay: 2.25 ns - Total power: 0.11 W |
| 13 | int_sqrt | **PASS**<br>*Res: 5174 (58.70 tok/s); Gen: 387 (68.89 tok/s)*<br>**LUTs: 176** - **Longest delay: 43.47 ns** - **Total power: 5.85 W** | PASS: 2, FAIL (FV): 3<br>*Res: n/a (n/a tok/s); Gen: 179 (39.82 tok/s)*<br>LUTs: 200 - Longest delay: 43.34 ns - Total power: 7.19 W |
| 14 | fibonacci | FAIL: Gen<br>*Res: 8149 (53.61 tok/s); Gen: 4589 (84.55 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a | PASS: 2, FAIL (FV): 3<br>*Res: n/a (n/a tok/s); Gen: 174 (62.21 tok/s)*<br>LUTs: 1 - Longest delay: 6.48 ns - Total power: 0.35 W |
| 15 | mod_exp | FAIL: FV<br>*Res: 8332 (64.53 tok/s); Gen: 269 (66.79 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a | FAIL (FV): 5<br>*Res: n/a (n/a tok/s); Gen: 224 (48.80 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a |
| 16 | power | FAIL: FV<br>*Res: 4675 (56.79 tok/s); Gen: 323 (58.95 tok/s)*<br>LUTs: n/a - Longest delay: n/a - Total power: n/a | PASS: 4, FAIL (FV): 1<br>*Res: n/a (n/a tok/s); Gen: 167 (47.17 tok/s)*<br>LUTs: 91 - Longest delay: 47.07 ns - Total power: 14.12 W |
