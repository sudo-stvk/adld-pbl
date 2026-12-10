# Co-simulation results: selftest.asm

Each scenario ran on the Logisim circuit (headless) and on the Python emulator (limit 4000 cycles).

| scenario | switches | expected | program result | cycles | TMR masked | ECC corrected | halted | ECC fatal | emulator == Logisim |
|---|---|---|---|---|---|---|---|---|---|
| baseline | - | all tests PASS | PASS | 1364 | 0 | 0 | 1 | 0 | yes |
|  |  | TTY: `A5555. B4321. C3030. Dfcfc. Ecccc. F8000. G0800. Hf800. I0046. J000d. K0030. L000f. Mffff. Nbeef. Ocafe. P007f. Q0051. R0037. S0001. T0168. U001f.  / PASS` | | | | | | | |
| alu_fault_protected | FAULT_A | PASS, every cycle masked by voter | PASS | 1364 | 1364 | 0 | 1 | 0 | yes |
|  |  | TTY: `A5555. B4321. C3030. Dfcfc. Ecccc. F8000. G0800. Hf800. I0046. J000d. K0030. L000f. Mffff. Nbeef. Ocafe. P007f. Q0051. R0037. S0001. T0168. U001f.  / PASS` | | | | | | | |
| alu_fault_custom_mask | FAULT_A, FAULT_MASK=0x8001 | PASS with a different corruption pattern | PASS | 1364 | 1364 | 0 | 1 | 0 | yes |
|  |  | TTY: `A5555. B4321. C3030. Dfcfc. Ecccc. F8000. G0800. Hf800. I0046. J000d. K0030. L000f. Mffff. Nbeef. Ocafe. P007f. Q0051. R0037. S0001. T0168. U001f.  / PASS` | | | | | | | |
| alu_fault_B_protected | FAULT_B | PASS, fault in ALU-B masked | PASS | 1364 | 1364 | 0 | 1 | 0 | yes |
|  |  | TTY: `A5555. B4321. C3030. Dfcfc. Ecccc. F8000. G0800. Hf800. I0046. J000d. K0030. L000f. Mffff. Nbeef. Ocafe. P007f. Q0051. R0037. S0001. T0168. U001f.  / PASS` | | | | | | | |
| two_alu_faults | FAULT_A, FAULT_B | TMR defeated (2 of 3 wrong) - program corrupted | no result (hung) | 4000 | 4000 | 0 | 0 | 0 | yes |
|  |  | TTY: `` | | | | | | | |
| alu_fault_unprotected | FAULT_A, PROT_OFF | no protection - program corrupted / hangs | no result (hung) | 4000 | 0 | 0 | 0 | 0 | yes |
|  |  | TTY: `` | | | | | | | |
| mem_1bit_protected | MEM_FLIP1 | PASS, every RAM read corrected by SECDED | PASS | 1364 | 0 | 102 | 1 | 0 | yes |
|  |  | TTY: `A5555. B4321. C3030. Dfcfc. Ecccc. F8000. G0800. Hf800. I0046. J000d. K0030. L000f. Mffff. Nbeef. Ocafe. P007f. Q0051. R0037. S0001. T0168. U001f.  / PASS` | | | | | | | |
| mem_1bit_unprotected | MEM_FLIP1, PROT_OFF | wrong data reaches the program | FAIL | 1369 | 0 | 0 | 1 | 0 | yes |
|  |  | TTY: `A7777. B6103. C1212. Ddada. Eaaaa. F:222. G2:22. Hd:22. I2264. J222f. K2212. L222d. Mdddd. N`ggd. OacdaX P225d. Q2273. R2215. S2223. T234:. U223d.  / FAIL` | | | | | | | |
| mem_2bit_protected | MEM_FLIP2 | double error detected -> safe halt, no bad write-back | HALT(ECC) | 105 | 0 | 0 | 1 | 1 | yes |
|  |  | TTY: `A` | | | | | | | |
| mem_2bit_unprotected | MEM_FLIP2, PROT_OFF | wrong data reaches the program | FAIL | 1373 | 0 | 0 | 1 | 0 | yes |
|  |  | TTY: `A7777. B6103. C1212. Ddada. Eaaaa. F:222. G2:22. Hd:22. I2264. J222f. K2212. L222d. Mdddd. N`ggd. Oac5aX P225d. Q2273. R2215. S2223. T2;4:X U223d.  / FAIL` | | | | | | | |
