"""Verify Lcapy's MZC derivation against the coefficients published in White-Op
(Key response 3/4, Sec IV-B1). Numeric comparison: robust to overall normalization."""
import random, sympy as sp, warnings; warnings.filterwarnings('ignore')
from derive import raw_tf
from paths import netlist

num, den, s, dt = raw_tf(netlist('MZC'))
N, D = sp.Poly(num, s), sp.Poly(den, s)
print(f"Lcapy derived MZC in {dt:.2f}s  ->  N order {N.degree()}, D order {D.degree()}")
print(f"Paper (Key response 3) reports  ->  N order 1, D order 2\n")

# plain symbols, no assumptions, to match lcapy exactly
G1,G2,Gf,A1,A2,Af,Cm = sp.symbols('G_1 G_2 G_f A_1 A_2 A_f C_m')
CL, RL = 10e-12, 10e6
Cp1, go1 = (G2/6.28)*5e-9, G1/A1
go2 = G2/A2 + Gf/Af + 1/RL

paper = {'a1': Gf*(Cp1+Cm) - G1*Cm,          'a0': G1*G2 + Gf*go1,
         'b2': CL*Cp1 + CL*Cm + Cm*Cp1,      'b1': Cm*G2 + go2*(Cp1+Cm) + go1*(CL+Cm),
         'b0': go1*go2}
Hp = (paper['a1']*s + paper['a0']) / (paper['b2']*s**2 + paper['b1']*s + paper['b0'])
Hl = num/den

rng = random.Random(0); ratios = []
for _ in range(300):
    v = {G1:rng.uniform(1e-5,1e-3), G2:rng.uniform(1e-5,1e-3), Gf:rng.uniform(1e-5,1e-3),
         A1:rng.uniform(40,400), A2:rng.uniform(40,400), Af:rng.uniform(40,400),
         Cm:rng.uniform(1e-13,1e-11), s:sp.I*rng.uniform(1e2,1e9)}
    a, b = complex(Hl.subs(v)), complex(Hp.subs(v))
    if abs(b) > 1e-300: ratios.append(a/b)

r0 = ratios[0]
spread = max(abs(r-r0) for r in ratios)/abs(r0)
print(f"H_lcapy / H_paper over {len(ratios)} random parameter draws:")
print(f"  ratio          = {r0.real:+.9f} {r0.imag:+.2e}j")
print(f"  max deviation  = {spread:.2e}  (constant ratio => same transfer function)")
print(f"\n  VERDICT: {'MATCH' if spread < 1e-9 else 'MISMATCH'}"
      f"{' — differ only by overall sign' if abs(r0.real+1)<1e-9 else ''}")
