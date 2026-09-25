import sys, time, sympy as sp, warnings; warnings.filterwarnings('ignore')
from lcapy import Circuit
from netlist import parse

def raw_tf(path, inp='NodeInput', out='NodeOutput', gnd='NodeGround',
           element_overrides=None):
    net, derived = parse(path, element_overrides=element_overrides)
    net = ("Vsrc %s %s {Vs}\n" % (inp, gnd)) + net
    net = net.replace(gnd, '0')
    t0 = time.time()
    e = sp.cancel(sp.together(Circuit(net).transfer(inp, '0', out, '0').sympy))
    # match lcapy's symbols by NAME (they carry assumptions, so Symbol(k) won't match)
    byname = {x.name: x for x in e.free_symbols}
    sub = {byname[k]: v for k, v in derived.items() if k in byname}
    e = sp.cancel(sp.together(e.subs(sub)))
    s = [x for x in e.free_symbols if x.name == 's'][0]
    num, den = [sp.expand(p) for p in sp.fraction(e)]
    return num, den, s, time.time()-t0
