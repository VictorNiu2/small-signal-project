"""Does the predicate checker catch White-Op's released MZC failure?

The published iteration parameters are vendored in wotrack.mzc_whiteop, so
this regression runs without a separate White-Op checkout.
"""
import sys
from pathlib import Path
import sympy as sp, numpy as np, warnings; warnings.filterwarnings('ignore')
sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))
from derive import raw_tf
from predicate import Predicate, Ledger
from paths import netlist
from wotrack.mzc_whiteop import ITERATION_01_PARAMS, ITERATION_02_PARAMS

def load(it):
    return dict({'01': ITERATION_01_PARAMS, '02': ITERATION_02_PARAMS}[it])

num, den, s, _ = raw_tf(netlist('MZC'))
G1,G2,Gf,A1,A2,Af,Cm = sp.symbols('G_1 G_2 G_f A_1 A_2 A_f C_m')
CL = 10e-12
Cp1 = (G2/6.28)*5e-9

# the approximations the agent made, as explicit predicates
led = Ledger()
GBW = G1/(2*sp.pi*Cm)                      # Hz, from single-pole roll-off assumption
p2  = G2*Cm/(CL*(Cm+Cp1))/(2*sp.pi)        # Hz
led.add(Predicate('A3','CL >> Cp1 (drop Cp1 from b2)', CL+0*Cm, Cp1, 10.0, 'step4'))
led.add(Predicate('C3','|p2| must stay outside GBW for single-pole roll-off',
                  p2, GBW, 1.0, 'step6'))

for it, label in (('01','iteration 1  (paper: FAILED, PM 6.1 deg)'),
                  ('02','iteration 2  (paper: accepted)')):
    v = {sp.Symbol(k): val for k, val in load(it).items()}
    print(f"\n=== {label} ===")
    print(f"    C_m = {float(v[Cm]):.3e}")
    # exact poles from the VERIFIED transfer function, not the approximate formula
    D = sp.Poly(sp.expand(den.subs(v)), s)
    roots = np.roots([complex(c) for c in D.all_coeffs()])
    poles = sorted([abs(r)/(2*np.pi) for r in roots])
    print(f"    exact poles (Hz):   {', '.join(f'{p:.3e}' for p in poles)}")
    print(f"    theoretical GBW:    {float(GBW.subs(v)):.3e} Hz")
    for p, holds, ratio in led.check_all(v, int(it)):
        mark = 'OK  ' if holds else 'FAIL'
        print(f"    [{mark}] {p.id}: {p.text}")
        print(f"           slack ratio = {ratio:.4g}" + ("" if holds else f"  <- violated by {1/ratio:.0f}x"))
