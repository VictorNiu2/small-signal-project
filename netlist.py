"""White-Op .sp netlist -> lcapy circuit. Symbolic params preserved."""
import re, sympy as sp
from lcapy import Circuit

SUF = {'T':1e12,'G':1e9,'Meg':1e6,'K':1e3,'k':1e3,'m':1e-3,'u':1e-6,'n':1e-9,'p':1e-12,'f':1e-15}

def _val(tok):
    """'A_1/G_1' -> sympy expr. NOTE: SPICE expressions are strictly left-to-right,
    so 'G_2/6.28*5n' means (G_2/6.28)*5n, NOT G_2/(6.28*5n)."""
    t = tok.strip().strip("'\"")
    # expand engineering suffixes on bare numbers
    def sub(m):
        return str(float(m.group(1)) * SUF[m.group(2)])
    t = re.sub(r'(\d+\.?\d*)(Meg|[TGKkmunpf])\b', sub, t)
    t = re.sub(r'(\d+\.?\d*)(Meg|[TGKkmunpf])(?=[^A-Za-z_]|$)', sub, t)
    return sp.sympify(t)

def parse(path, element_overrides=None):
    """Returns (lcapy netlist string, {symbol_name: sympy_expr} for derived params)."""
    element_overrides = element_overrides or {}
    lines, derived, n = [], {}, 0
    for raw in open(path):
        s = raw.split('*')[0].strip() if raw.strip().startswith('*') else raw.strip()
        if not s or s.startswith(('.', '*')): continue
        p = s.split()
        name, nodes, expr = p[0], p[1:3] if p[0][0] in 'RCLV' else p[1:5], p[-1]
        val = sp.Float(element_overrides[name]) if name in element_overrides else _val(expr)
        n += 1
        sym = f"P{n}"                      # opaque symbol; real expr kept in `derived`
        derived[sym] = val
        if p[0][0] == 'G':                 # VCCS: G name n+ n- nc+ nc- gm
            lines.append(f"{name} {p[2]} {p[1]} {p[3]} {p[4]} {{{sym}}}")  # SPICE VCCS sinks current at N+; lcapy sources it. Swap.
        else:
            lines.append(f"{name} {p[1]} {p[2]} {{{sym}}}")
    return "\n".join(lines), derived
