"""White-Op's published MZC transfer function, transcribed verbatim.

Source: ``white_op/experiments/MZC_design_example/iteration_01/
iter01_step03_global03_unbiased_transfer_function_derivation_clean.md``,
the contents of its ``<raw_hs>`` block. This is the reference our engine-derived
transfer function must reproduce exactly.
"""

import sympy as sp

s = sp.Symbol("s")

G_1, G_2, G_f = sp.symbols("G_1 G_2 G_f")
Rprs_1, Rprs_2, Rprs_f, R_L = sp.symbols("Rprs_1 Rprs_2 Rprs_f R_L")
Cprs_1, C_m, C_L = sp.symbols("Cprs_1 C_m C_L")

# H(s) = (a_1 s + a_0) / (b_2 s^2 + b_1 s + b_0)
a_1 = G_f * (Cprs_1 + C_m) - G_1 * C_m
a_0 = G_1 * G_2 + G_f / Rprs_1
b_2 = C_L * Cprs_1 + C_L * C_m + C_m * Cprs_1
b_1 = (
    C_m * G_2
    + (1 / Rprs_2 + 1 / Rprs_f + 1 / R_L) * (Cprs_1 + C_m)
    + (1 / Rprs_1) * (C_L + C_m)
)
b_0 = (1 / Rprs_1) * (1 / Rprs_2 + 1 / Rprs_f + 1 / R_L)

H_PAPER = (a_1 * s + a_0) / (b_2 * s**2 + b_1 * s + b_0)
