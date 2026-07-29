# Exact symbolic transfer functions — engine-derived

Derived by `wotrack.engine` (Lcapy/SymPy) straight from the White-Op behavioral netlists in `external/whiteop_examples/`. No approximations are applied and no step depends on a language model.

## Summary

| Topology | Poles | Zeros | gm stages | Internal nodes | Design variables | Derivation |
|---|---|---|---|---|---|---|
| **SMC** | 2 | 1 | 2 | 3 | `A_1`, `A_2`, `C_m`, `G_1`, `G_2` | 0.27 s |
| **SMCNR** | 3 | 1 | 2 | 4 | `A_1`, `A_2`, `C_m`, `G_1`, `G_2`, `R_m` | 0.43 s |
| **MZC** | 2 | 1 | 3 | 3 | `A_1`, `A_2`, `A_f`, `C_m`, `G_1`, `G_2`, `G_f` | 0.40 s |
| **NMC** | 3 | 2 | 3 | 4 | `A_1`, `A_2`, `A_3`, `C_m1`, `C_m2`, `G_1`, `G_2`, `G_3` | 1.65 s |
| **NMCNR** | 4 | 2 | 3 | 5 | `A_1`, `A_2`, `A_3`, `C_m1`, `C_m2`, `G_1`, `G_2`, `G_3`, `R_m` | 4.14 s |
| **MNMC** | 3 | 2 | 4 | 4 | `A_1`, `A_2`, `A_3`, `A_f`, `C_m1`, `C_m2`, `G_1`, `G_2`, `G_3`, `G_f` | 3.25 s |
| **NGCC** | 3 | 2 | 5 | 4 | `A_1`, `A_2`, `A_3`, `A_f1`, `A_f2`, `C_m1`, `C_m2`, `G_1`, `G_2`, `G_3`, `G_f1`, `G_f2` | 5.88 s |
| **NMCF** | 3 | 2 | 4 | 4 | `A_1`, `A_2`, `A_3`, `A_f2`, `C_m1`, `C_m2`, `G_1`, `G_2`, `G_3`, `G_f2` | 3.05 s |
| **DFCFC** | 4 | 3 | 5 | 5 | `A_1`, `A_2`, `A_3`, `A_f2`, `A_f4`, `C_m1`, `C_m2`, `G_1`, `G_2`, `G_3`, `G_f2`, `G_f4` | 7.00 s |

## SMC

Order 2, 1 zero(s).

**DC gain**

```
G_1*G_2*R_L*Rprs_1*Rprs_2
-------------------------
      R_L + Rprs_2       
```

**Numerator coefficients** (`a_k`, coefficient of `s**k`)

```
a_1 = -C_m*G_1*R_L*Rprs_1*Rprs_2
a_0 = G_1*G_2*R_L*Rprs_1*Rprs_2
```

**Denominator coefficients** (`b_k`)

```
b_2 = R_L*Rprs_1*Rprs_2*(C_L*C_m + C_L*Cprs_1 + C_m*Cprs_1)
b_1 = C_L*R_L*Rprs_2 + C_m*G_2*R_L*Rprs_1*Rprs_2 + C_m*R_L*Rprs_1 + C_m*R_L*Rprs_2 + C_m*Rprs_1*Rprs_2 + Cprs_1*R_L*Rprs_1 + Cprs_1*Rprs_1*Rprs_2
b_0 = R_L + Rprs_2
```

<details><summary>Lcapy netlist as translated</summary>

```
G_1 Node1 0 NodeInput 0 {-G_1}
Rprs_1 Node1 0 {Rprs_1}
Cprs_1 Node1 0 {Cprs_1}
G_2 NodeOutput 0 Node1 0 {-G_2}
Rprs_2 NodeOutput 0 {Rprs_2}
C_L NodeOutput 0 {C_L}
R_L NodeOutput 0 {R_L}
C_m Node1 NodeOutput {C_m}
```

</details>

## SMCNR

Order 3, 1 zero(s).

**DC gain**

```
G_1*G_2*R_L*Rprs_1*Rprs_2
-------------------------
      R_L + Rprs_2       
```

**Numerator coefficients** (`a_k`, coefficient of `s**k`)

```
a_1 = C_m*G_1*R_L*Rprs_1*Rprs_2*(G_2*R_m - 1)
a_0 = G_1*G_2*R_L*Rprs_1*Rprs_2
```

**Denominator coefficients** (`b_k`)

```
b_3 = C_L*C_m*Cprs_1*R_L*R_m*Rprs_1*Rprs_2
b_2 = C_L*C_m*R_L*R_m*Rprs_2 + C_L*C_m*R_L*Rprs_1*Rprs_2 + C_L*Cprs_1*R_L*Rprs_1*Rprs_2 + C_m*Cprs_1*R_L*R_m*Rprs_1 + C_m*Cprs_1*R_L*Rprs_1*Rprs_2 + C_m*Cprs_1*R_m*Rprs_1*Rprs_2
b_1 = C_L*R_L*Rprs_2 + C_m*G_2*R_L*Rprs_1*Rprs_2 + C_m*R_L*R_m + C_m*R_L*Rprs_1 + C_m*R_L*Rprs_2 + C_m*R_m*Rprs_2 + C_m*Rprs_1*Rprs_2 + Cprs_1*R_L*Rprs_1 + Cprs_1*Rprs_1*Rprs_2
b_0 = R_L + Rprs_2
```

<details><summary>Lcapy netlist as translated</summary>

```
G_1 Node1 0 NodeInput 0 {-G_1}
Rprs_1 Node1 0 {Rprs_1}
Cprs_1 Node1 0 {Cprs_1}
G_2 NodeOutput 0 Node1 0 {-G_2}
Rprs_2 NodeOutput 0 {Rprs_2}
C_L NodeOutput 0 {C_L}
R_L NodeOutput 0 {R_L}
C_m Node1 Node2 {C_m}
R_m Node2 NodeOutput {R_m}
```

</details>

## MZC

Order 2, 1 zero(s).

**DC gain**

```
G_1*G_2*R_L*Rprs_1*Rprs_2*Rprs_f + G_f*R_L*Rprs_2*Rprs_f
--------------------------------------------------------
        R_L*Rprs_2 + R_L*Rprs_f + Rprs_2*Rprs_f         
```

**Numerator coefficients** (`a_k`, coefficient of `s**k`)

```
a_1 = -R_L*Rprs_1*Rprs_2*Rprs_f*(C_m*G_1 - C_m*G_f - Cprs_1*G_f)
a_0 = R_L*Rprs_2*Rprs_f*(G_1*G_2*Rprs_1 + G_f)
```

**Denominator coefficients** (`b_k`)

```
b_2 = R_L*Rprs_1*Rprs_2*Rprs_f*(C_L*C_m + C_L*Cprs_1 + C_m*Cprs_1)
b_1 = C_L*R_L*Rprs_2*Rprs_f + C_m*G_2*R_L*Rprs_1*Rprs_2*Rprs_f + C_m*R_L*Rprs_1*Rprs_2 + C_m*R_L*Rprs_1*Rprs_f + C_m*R_L*Rprs_2*Rprs_f + C_m*Rprs_1*Rprs_2*Rprs_f + Cprs_1*R_L*Rprs_1*Rprs_2 + Cprs_1*R_L*Rprs_1*Rprs_f + Cprs_1*Rprs_1*Rprs_2*Rprs_f
b_0 = R_L*Rprs_2 + R_L*Rprs_f + Rprs_2*Rprs_f
```

<details><summary>Lcapy netlist as translated</summary>

```
G_1 Node1 0 NodeInput 0 {-G_1}
Rprs_1 Node1 0 {Rprs_1}
Cprs_1 Node1 0 {Cprs_1}
G_2 NodeOutput 0 Node1 0 {-G_2}
Rprs_2 NodeOutput 0 {Rprs_2}
C_L NodeOutput 0 {C_L}
R_L NodeOutput 0 {R_L}
C_m Node1 NodeOutput {C_m}
G_f NodeOutput 0 NodeInput 0 {G_f}
Rprs_f NodeOutput 0 {Rprs_f}
```

</details>

## NMC

Order 3, 2 zero(s).

**DC gain**

```
G_1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_3
------------------------------------
            R_L + Rprs_3            
```

**Numerator coefficients** (`a_k`, coefficient of `s**k`)

```
a_2 = -C_m1*G_1*R_L*Rprs_1*Rprs_2*Rprs_3*(C_m2 + Cprs_2)
a_1 = -G_1*R_L*Rprs_1*Rprs_3*(C_m1 + C_m2*G_2*Rprs_2)
a_0 = G_1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_3
```

**Denominator coefficients** (`b_k`)

```
b_3 = R_L*Rprs_1*Rprs_2*Rprs_3*(C_L*C_m1*C_m2 + C_L*C_m1*Cprs_2 + C_L*C_m2*Cprs_1 + C_L*Cprs_1*Cprs_2 + C_m1*C_m2*Cprs_1 + C_m1*C_m2*Cprs_2 + C_m1*Cprs_1*Cprs_2 + C_m2*Cprs_1*Cprs_2)
b_2 = C_L*C_m1*R_L*Rprs_1*Rprs_3 + C_L*C_m2*R_L*Rprs_2*Rprs_3 + C_L*Cprs_1*R_L*Rprs_1*Rprs_3 + C_L*Cprs_2*R_L*Rprs_2*Rprs_3 - C_m1*C_m2*G_2*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m1*C_m2*G_3*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m1*C_m2*R_L*Rprs_1*Rprs_2 + C_m1*C_m2*R_L*Rprs_1*Rprs_3 + C_m1*C_m2*R_L*Rprs_2*Rprs_3 + C_m1*C_m2*Rprs_1*Rprs_2*Rprs_3 + C_m1*Cprs_1*R_L*Rprs_1*Rprs_3 + C_m1*Cprs_2*R_L*Rprs_1*Rprs_2 + C_m1*Cprs_2*R_L*Rprs_2*Rprs_3 + C_m1*Cprs_2*Rprs_1*Rprs_2*Rprs_3 + C_m2*Cprs_1*G_3*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_3 + C_m2*Cprs_1*Rprs_1*Rprs_2*Rprs_3 + C_m2*Cprs_2*R_L*Rprs_2*Rprs_3 + Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2 + Cprs_1*Cprs_2*Rprs_1*Rprs_2*Rprs_3
b_1 = C_L*R_L*Rprs_3 + C_m1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m1*R_L*Rprs_1 + C_m1*R_L*Rprs_3 + C_m1*Rprs_1*Rprs_3 + C_m2*G_3*R_L*Rprs_2*Rprs_3 + C_m2*R_L*Rprs_2 + C_m2*R_L*Rprs_3 + C_m2*Rprs_2*Rprs_3 + Cprs_1*R_L*Rprs_1 + Cprs_1*Rprs_1*Rprs_3 + Cprs_2*R_L*Rprs_2 + Cprs_2*Rprs_2*Rprs_3
b_0 = R_L + Rprs_3
```

<details><summary>Lcapy netlist as translated</summary>

```
G_1 Node1 0 NodeInput 0 {-G_1}
Rprs_1 Node1 0 {Rprs_1}
Cprs_1 Node1 0 {Cprs_1}
G_2 Node2 0 Node1 0 {G_2}
Rprs_2 Node2 0 {Rprs_2}
Cprs_2 Node2 0 {Cprs_2}
G_3 NodeOutput 0 Node2 0 {-G_3}
Rprs_3 NodeOutput 0 {Rprs_3}
C_L NodeOutput 0 {C_L}
R_L NodeOutput 0 {R_L}
C_m1 Node1 NodeOutput {C_m1}
C_m2 Node2 NodeOutput {C_m2}
```

</details>

## NMCNR

Order 4, 2 zero(s).

**DC gain**

```
G_1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_3
------------------------------------
            R_L + Rprs_3            
```

**Numerator coefficients** (`a_k`, coefficient of `s**k`)

```
a_2 = C_m1*G_1*R_L*Rprs_1*Rprs_2*Rprs_3*(C_m2*G_3*R_m - C_m2 - Cprs_2)
a_1 = G_1*R_L*Rprs_1*Rprs_3*(C_m1*G_2*G_3*R_m*Rprs_2 - C_m1 + C_m2*G_2*G_3*R_m*Rprs_2 - C_m2*G_2*Rprs_2)
a_0 = G_1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_3
```

**Denominator coefficients** (`b_k`)

```
b_4 = C_L*R_L*R_m*Rprs_1*Rprs_2*Rprs_3*(C_m1*C_m2*Cprs_1 + C_m1*C_m2*Cprs_2 + C_m1*Cprs_1*Cprs_2 + C_m2*Cprs_1*Cprs_2)
b_3 = -C_L*C_m1*C_m2*G_2*R_L*R_m*Rprs_1*Rprs_2*Rprs_3 + C_L*C_m1*C_m2*R_L*R_m*Rprs_1*Rprs_3 + C_L*C_m1*C_m2*R_L*R_m*Rprs_2*Rprs_3 + C_L*C_m1*C_m2*R_L*Rprs_1*Rprs_2*Rprs_3 + C_L*C_m1*Cprs_1*R_L*R_m*Rprs_1*Rprs_3 + C_L*C_m1*Cprs_2*R_L*R_m*Rprs_2*Rprs_3 + C_L*C_m1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_3 + C_L*C_m2*Cprs_1*R_L*R_m*Rprs_1*Rprs_3 + C_L*C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_3 + C_L*C_m2*Cprs_2*R_L*R_m*Rprs_2*Rprs_3 + C_L*Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m1*C_m2*Cprs_1*R_L*R_m*Rprs_1*Rprs_2 + C_m1*C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m1*C_m2*Cprs_1*R_m*Rprs_1*Rprs_2*Rprs_3 + C_m1*C_m2*Cprs_2*R_L*R_m*Rprs_1*Rprs_2 + C_m1*C_m2*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m1*C_m2*Cprs_2*R_m*Rprs_1*Rprs_2*Rprs_3 + C_m1*Cprs_1*Cprs_2*R_L*R_m*Rprs_1*Rprs_2 + C_m1*Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m1*Cprs_1*Cprs_2*R_m*Rprs_1*Rprs_2*Rprs_3 + C_m2*Cprs_1*Cprs_2*R_L*R_m*Rprs_1*Rprs_2 + C_m2*Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m2*Cprs_1*Cprs_2*R_m*Rprs_1*Rprs_2*Rprs_3
b_2 = C_L*C_m1*R_L*R_m*Rprs_3 + C_L*C_m1*R_L*Rprs_1*Rprs_3 + C_L*C_m2*R_L*R_m*Rprs_3 + C_L*C_m2*R_L*Rprs_2*Rprs_3 + C_L*Cprs_1*R_L*Rprs_1*Rprs_3 + C_L*Cprs_2*R_L*Rprs_2*Rprs_3 - C_m1*C_m2*G_2*R_L*R_m*Rprs_1*Rprs_2 - C_m1*C_m2*G_2*R_L*Rprs_1*Rprs_2*Rprs_3 - C_m1*C_m2*G_2*R_m*Rprs_1*Rprs_2*Rprs_3 + C_m1*C_m2*G_3*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m1*C_m2*R_L*R_m*Rprs_1 + C_m1*C_m2*R_L*R_m*Rprs_2 + C_m1*C_m2*R_L*Rprs_1*Rprs_2 + C_m1*C_m2*R_L*Rprs_1*Rprs_3 + C_m1*C_m2*R_L*Rprs_2*Rprs_3 + C_m1*C_m2*R_m*Rprs_1*Rprs_3 + C_m1*C_m2*R_m*Rprs_2*Rprs_3 + C_m1*C_m2*Rprs_1*Rprs_2*Rprs_3 + C_m1*Cprs_1*R_L*R_m*Rprs_1 + C_m1*Cprs_1*R_L*Rprs_1*Rprs_3 + C_m1*Cprs_1*R_m*Rprs_1*Rprs_3 + C_m1*Cprs_2*R_L*R_m*Rprs_2 + C_m1*Cprs_2*R_L*Rprs_1*Rprs_2 + C_m1*Cprs_2*R_L*Rprs_2*Rprs_3 + C_m1*Cprs_2*R_m*Rprs_2*Rprs_3 + C_m1*Cprs_2*Rprs_1*Rprs_2*Rprs_3 + C_m2*Cprs_1*G_3*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m2*Cprs_1*R_L*R_m*Rprs_1 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_3 + C_m2*Cprs_1*R_m*Rprs_1*Rprs_3 + C_m2*Cprs_1*Rprs_1*Rprs_2*Rprs_3 + C_m2*Cprs_2*R_L*R_m*Rprs_2 + C_m2*Cprs_2*R_L*Rprs_2*Rprs_3 + C_m2*Cprs_2*R_m*Rprs_2*Rprs_3 + Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2 + Cprs_1*Cprs_2*Rprs_1*Rprs_2*Rprs_3
b_1 = C_L*R_L*Rprs_3 + C_m1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m1*R_L*R_m + C_m1*R_L*Rprs_1 + C_m1*R_L*Rprs_3 + C_m1*R_m*Rprs_3 + C_m1*Rprs_1*Rprs_3 + C_m2*G_3*R_L*Rprs_2*Rprs_3 + C_m2*R_L*R_m + C_m2*R_L*Rprs_2 + C_m2*R_L*Rprs_3 + C_m2*R_m*Rprs_3 + C_m2*Rprs_2*Rprs_3 + Cprs_1*R_L*Rprs_1 + Cprs_1*Rprs_1*Rprs_3 + Cprs_2*R_L*Rprs_2 + Cprs_2*Rprs_2*Rprs_3
b_0 = R_L + Rprs_3
```

<details><summary>Lcapy netlist as translated</summary>

```
G_1 Node1 0 NodeInput 0 {-G_1}
Rprs_1 Node1 0 {Rprs_1}
Cprs_1 Node1 0 {Cprs_1}
G_2 Node2 0 Node1 0 {G_2}
Rprs_2 Node2 0 {Rprs_2}
Cprs_2 Node2 0 {Cprs_2}
G_3 NodeOutput 0 Node2 0 {-G_3}
Rprs_3 NodeOutput 0 {Rprs_3}
C_L NodeOutput 0 {C_L}
R_L NodeOutput 0 {R_L}
C_m1 Node1 Node3 {C_m1}
C_m2 Node2 Node3 {C_m2}
R_m Node3 NodeOutput {R_m}
```

</details>

## MNMC

Order 3, 2 zero(s).

**DC gain**

```
G_1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f + G_3*G_f*R_L*Rprs_2*Rprs_2_ou >
------------------------------------------------------------------------------ >
           R_L*Rprs_2 + R_L*Rprs_f + Rprs_2*Rprs_2_out + Rprs_2_out*Rprs_f     >

> t*Rprs_f
> --------
>         
```

**Numerator coefficients** (`a_k`, coefficient of `s**k`)

```
a_2 = -R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f*(C_m1*C_m2*G_1 + C_m1*C_m2*G_f + C_m1*Cprs_2*G_1 + C_m2*Cprs_1*G_f)
a_1 = -R_L*Rprs_2_out*(C_m1*G_1*Rprs_1*Rprs_2 + C_m1*G_1*Rprs_1*Rprs_f - C_m1*G_3*G_f*Rprs_1*Rprs_2*Rprs_f + C_m2*G_1*G_2*Rprs_1*Rprs_2*Rprs_f + C_m2*G_f*Rprs_2*Rprs_f - Cprs_1*G_3*G_f*Rprs_1*Rprs_2*Rprs_f)
a_0 = G_3*R_L*Rprs_2*Rprs_2_out*Rprs_f*(G_1*G_2*Rprs_1 + G_f)
```

**Denominator coefficients** (`b_k`)

```
b_3 = R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f*(C_L*C_m1*C_m2 + C_L*C_m1*Cprs_2 + C_L*C_m2*Cprs_1 + C_L*Cprs_1*Cprs_2 + C_m1*C_m2*Cprs_1 + C_m1*C_m2*Cprs_2 + C_m1*Cprs_1*Cprs_2 + C_m2*Cprs_1*Cprs_2)
b_2 = C_L*C_m1*R_L*Rprs_1*Rprs_2*Rprs_2_out + C_L*C_m1*R_L*Rprs_1*Rprs_2_out*Rprs_f + C_L*C_m2*R_L*Rprs_2*Rprs_2_out*Rprs_f + C_L*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_2_out + C_L*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_f + C_L*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_f - C_m1*C_m2*G_2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f + C_m1*C_m2*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f + C_m1*C_m2*R_L*Rprs_1*Rprs_2*Rprs_2_out + C_m1*C_m2*R_L*Rprs_1*Rprs_2*Rprs_f + C_m1*C_m2*R_L*Rprs_1*Rprs_2_out*Rprs_f + C_m1*C_m2*R_L*Rprs_2*Rprs_2_out*Rprs_f + C_m1*C_m2*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f + C_m1*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_2_out + C_m1*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_f + C_m1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_f + C_m1*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_f + C_m1*Cprs_2*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f + C_m2*Cprs_1*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_2_out + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_f + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_f + C_m2*Cprs_1*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f + C_m2*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_f + Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_f + Cprs_1*Cprs_2*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f
b_1 = C_L*R_L*Rprs_2*Rprs_2_out + C_L*R_L*Rprs_2_out*Rprs_f + C_m1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f + C_m1*R_L*Rprs_1*Rprs_2 + C_m1*R_L*Rprs_1*Rprs_f + C_m1*R_L*Rprs_2*Rprs_2_out + C_m1*R_L*Rprs_2_out*Rprs_f + C_m1*Rprs_1*Rprs_2*Rprs_2_out + C_m1*Rprs_1*Rprs_2_out*Rprs_f + C_m2*G_3*R_L*Rprs_2*Rprs_2_out*Rprs_f + C_m2*R_L*Rprs_2*Rprs_2_out + C_m2*R_L*Rprs_2*Rprs_f + C_m2*R_L*Rprs_2_out*Rprs_f + C_m2*Rprs_2*Rprs_2_out*Rprs_f + Cprs_1*R_L*Rprs_1*Rprs_2 + Cprs_1*R_L*Rprs_1*Rprs_f + Cprs_1*Rprs_1*Rprs_2*Rprs_2_out + Cprs_1*Rprs_1*Rprs_2_out*Rprs_f + Cprs_2*R_L*Rprs_2*Rprs_f + Cprs_2*Rprs_2*Rprs_2_out*Rprs_f
b_0 = (R_L + Rprs_2_out)*(Rprs_2 + Rprs_f)
```

<details><summary>Lcapy netlist as translated</summary>

```
G_1 Node1 0 NodeInput 0 {-G_1}
Rprs_1 Node1 0 {Rprs_1}
Cprs_1 Node1 0 {Cprs_1}
G_2 Node2 0 Node1 0 {G_2}
Rprs_2 Node2 0 {Rprs_2}
Cprs_2 Node2 0 {Cprs_2}
G_3 NodeOutput 0 Node2 0 {-G_3}
Rprs_2_out NodeOutput 0 {Rprs_2_out}
C_L NodeOutput 0 {C_L}
R_L NodeOutput 0 {R_L}
C_m1 Node1 NodeOutput {C_m1}
C_m2 Node2 NodeOutput {C_m2}
G_f Node2 0 NodeInput 0 {-G_f}
Rprs_f Node2 0 {Rprs_f}
```

</details>

## NGCC

Order 3, 2 zero(s).

**DC gain**

```
G_1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + G_1*G_f2*R_L*Rprs_1 >
------------------------------------------------------------------------------ >
                      R_L*Rprs_2_out*Rprs_f1 + R_L*Rprs_2_out*Rprs_f2 + R_L*Rp >

> *Rprs_2_out*Rprs_f1*Rprs_f2 + G_f1*R_L*Rprs_2_out*Rprs_f1*Rprs_f2
> -----------------------------------------------------------------
> rs_f1*Rprs_f2 + Rprs_2_out*Rprs_f1*Rprs_f2                       
```

**Numerator coefficients** (`a_k`, coefficient of `s**k`)

```
a_2 = -R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2*(C_m2 + Cprs_2)*(C_m1*G_1 - C_m1*G_f1 - Cprs_1*G_f1)
a_1 = -R_L*Rprs_2_out*Rprs_f1*Rprs_f2*(C_m1*G_1*Rprs_1 - C_m1*G_f1*Rprs_1 + C_m2*G_1*G_2*Rprs_1*Rprs_2 - C_m2*G_1*G_f2*Rprs_1*Rprs_2 - C_m2*G_f1*Rprs_2 - Cprs_1*G_f1*Rprs_1 - Cprs_2*G_1*G_f2*Rprs_1*Rprs_2 - Cprs_2*G_f1*Rprs_2)
a_0 = R_L*Rprs_2_out*Rprs_f1*Rprs_f2*(G_1*G_2*G_3*Rprs_1*Rprs_2 + G_1*G_f2*Rprs_1 + G_f1)
```

**Denominator coefficients** (`b_k`)

```
b_3 = R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2*(C_L*C_m1*C_m2 + C_L*C_m1*Cprs_2 + C_L*C_m2*Cprs_1 + C_L*Cprs_1*Cprs_2 + C_m1*C_m2*Cprs_1 + C_m1*C_m2*Cprs_2 + C_m1*Cprs_1*Cprs_2 + C_m2*Cprs_1*Cprs_2)
b_2 = C_L*C_m1*R_L*Rprs_1*Rprs_2_out*Rprs_f1*Rprs_f2 + C_L*C_m2*R_L*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_L*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_f1*Rprs_f2 + C_L*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 - C_m1*C_m2*G_2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*C_m2*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*C_m2*G_f2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*C_m2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1 + C_m1*C_m2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m1*C_m2*R_L*Rprs_1*Rprs_2*Rprs_f1*Rprs_f2 + C_m1*C_m2*R_L*Rprs_1*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*C_m2*R_L*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*C_m2*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*Cprs_2*G_f2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1 + C_m1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_f1*Rprs_f2 + C_m1*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*Cprs_2*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m2*Cprs_1*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_f1*Rprs_f2 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m2*Cprs_1*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m2*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1 + Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_f1*Rprs_f2 + Cprs_1*Cprs_2*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2
b_1 = C_L*R_L*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*G_f2*R_L*Rprs_1*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*R_L*Rprs_1*Rprs_2_out*Rprs_f1 + C_m1*R_L*Rprs_1*Rprs_2_out*Rprs_f2 + C_m1*R_L*Rprs_1*Rprs_f1*Rprs_f2 + C_m1*R_L*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m1*Rprs_1*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m2*G_3*R_L*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m2*R_L*Rprs_2*Rprs_2_out*Rprs_f1 + C_m2*R_L*Rprs_2*Rprs_2_out*Rprs_f2 + C_m2*R_L*Rprs_2*Rprs_f1*Rprs_f2 + C_m2*R_L*Rprs_2_out*Rprs_f1*Rprs_f2 + C_m2*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2 + Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_f1 + Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_f2 + Cprs_1*R_L*Rprs_1*Rprs_f1*Rprs_f2 + Cprs_1*Rprs_1*Rprs_2_out*Rprs_f1*Rprs_f2 + Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_f1 + Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_f2 + Cprs_2*R_L*Rprs_2*Rprs_f1*Rprs_f2 + Cprs_2*Rprs_2*Rprs_2_out*Rprs_f1*Rprs_f2
b_0 = R_L*Rprs_2_out*Rprs_f1 + R_L*Rprs_2_out*Rprs_f2 + R_L*Rprs_f1*Rprs_f2 + Rprs_2_out*Rprs_f1*Rprs_f2
```

<details><summary>Lcapy netlist as translated</summary>

```
G_1 Node1 0 NodeInput 0 {-G_1}
Rprs_1 Node1 0 {Rprs_1}
Cprs_1 Node1 0 {Cprs_1}
G_2 Node2 0 Node1 0 {G_2}
Rprs_2 Node2 0 {Rprs_2}
Cprs_2 Node2 0 {Cprs_2}
G_3 NodeOutput 0 Node2 0 {-G_3}
Rprs_2_out NodeOutput 0 {Rprs_2_out}
C_L NodeOutput 0 {C_L}
R_L NodeOutput 0 {R_L}
C_m1 Node1 NodeOutput {C_m1}
C_m2 Node2 NodeOutput {C_m2}
G_f1 NodeOutput 0 NodeInput 0 {G_f1}
Rprs_f1 NodeOutput 0 {Rprs_f1}
G_f2 NodeOutput 0 Node1 0 {-G_f2}
Rprs_f2 NodeOutput 0 {Rprs_f2}
```

</details>

## NMCF

Order 3, 2 zero(s).

**DC gain**

```
G_1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + G_1*G_f2*R_L*Rprs_1*Rprs_2_ >
------------------------------------------------------------------------------ >
                    R_L*Rprs_2_out + R_L*Rprs_f2 + Rprs_2_out*Rprs_f2          >

> out*Rprs_f2
> -----------
>            
```

**Numerator coefficients** (`a_k`, coefficient of `s**k`)

```
a_2 = -C_m1*G_1*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2*(C_m2 + Cprs_2)
a_1 = -G_1*R_L*Rprs_1*Rprs_2_out*Rprs_f2*(C_m1 + C_m2*G_2*Rprs_2 - C_m2*G_f2*Rprs_2 - Cprs_2*G_f2*Rprs_2)
a_0 = G_1*R_L*Rprs_1*Rprs_2_out*Rprs_f2*(G_2*G_3*Rprs_2 + G_f2)
```

**Denominator coefficients** (`b_k`)

```
b_3 = R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2*(C_L*C_m1*C_m2 + C_L*C_m1*Cprs_2 + C_L*C_m2*Cprs_1 + C_L*Cprs_1*Cprs_2 + C_m1*C_m2*Cprs_1 + C_m1*C_m2*Cprs_2 + C_m1*Cprs_1*Cprs_2 + C_m2*Cprs_1*Cprs_2)
b_2 = C_L*C_m1*R_L*Rprs_1*Rprs_2_out*Rprs_f2 + C_L*C_m2*R_L*Rprs_2*Rprs_2_out*Rprs_f2 + C_L*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_f2 + C_L*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_f2 - C_m1*C_m2*G_2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m1*C_m2*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m1*C_m2*G_f2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m1*C_m2*R_L*Rprs_1*Rprs_2*Rprs_2_out + C_m1*C_m2*R_L*Rprs_1*Rprs_2*Rprs_f2 + C_m1*C_m2*R_L*Rprs_1*Rprs_2_out*Rprs_f2 + C_m1*C_m2*R_L*Rprs_2*Rprs_2_out*Rprs_f2 + C_m1*C_m2*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m1*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_f2 + C_m1*Cprs_2*G_f2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_2_out + C_m1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_f2 + C_m1*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_f2 + C_m1*Cprs_2*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m2*Cprs_1*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_2_out + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_f2 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_f2 + C_m2*Cprs_1*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m2*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_f2 + Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_2_out + Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_f2 + Cprs_1*Cprs_2*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2
b_1 = C_L*R_L*Rprs_2_out*Rprs_f2 + C_m1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m1*G_f2*R_L*Rprs_1*Rprs_2_out*Rprs_f2 + C_m1*R_L*Rprs_1*Rprs_2_out + C_m1*R_L*Rprs_1*Rprs_f2 + C_m1*R_L*Rprs_2_out*Rprs_f2 + C_m1*Rprs_1*Rprs_2_out*Rprs_f2 + C_m2*G_3*R_L*Rprs_2*Rprs_2_out*Rprs_f2 + C_m2*R_L*Rprs_2*Rprs_2_out + C_m2*R_L*Rprs_2*Rprs_f2 + C_m2*R_L*Rprs_2_out*Rprs_f2 + C_m2*Rprs_2*Rprs_2_out*Rprs_f2 + Cprs_1*R_L*Rprs_1*Rprs_2_out + Cprs_1*R_L*Rprs_1*Rprs_f2 + Cprs_1*Rprs_1*Rprs_2_out*Rprs_f2 + Cprs_2*R_L*Rprs_2*Rprs_2_out + Cprs_2*R_L*Rprs_2*Rprs_f2 + Cprs_2*Rprs_2*Rprs_2_out*Rprs_f2
b_0 = R_L*Rprs_2_out + R_L*Rprs_f2 + Rprs_2_out*Rprs_f2
```

<details><summary>Lcapy netlist as translated</summary>

```
G_1 Node1 0 NodeInput 0 {-G_1}
Rprs_1 Node1 0 {Rprs_1}
Cprs_1 Node1 0 {Cprs_1}
G_2 Node2 0 Node1 0 {G_2}
Rprs_2 Node2 0 {Rprs_2}
Cprs_2 Node2 0 {Cprs_2}
G_3 NodeOutput 0 Node2 0 {-G_3}
Rprs_2_out NodeOutput 0 {Rprs_2_out}
C_L NodeOutput 0 {C_L}
R_L NodeOutput 0 {R_L}
C_m1 Node1 NodeOutput {C_m1}
C_m2 Node2 NodeOutput {C_m2}
G_f2 NodeOutput 0 Node1 0 {-G_f2}
Rprs_f2 NodeOutput 0 {Rprs_f2}
```

</details>

## DFCFC

Order 4, 3 zero(s).

**DC gain**

```
G_1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + G_1*G_f2*R_L*Rprs_1*Rprs_3*Rprs >
------------------------------------------------------------------------------ >
                    R_L*Rprs_3 + R_L*Rprs_f2 + Rprs_3*Rprs_f2                  >

> _f2
> ---
>    
```

**Numerator coefficients** (`a_k`, coefficient of `s**k`)

```
a_3 = -C_m1*C_m2*Cprs_2*G_1*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2
a_2 = -G_1*R_L*Rprs_1*Rprs_3*Rprs_f2*(C_m1*C_m2*G_f4*Rprs_2*Rprs_2_out + C_m1*C_m2*Rprs_2 + C_m1*C_m2*Rprs_2_out + C_m1*Cprs_2*Rprs_2 - C_m2*Cprs_2*G_f2*Rprs_2*Rprs_2_out)
a_1 = -G_1*R_L*Rprs_1*Rprs_3*Rprs_f2*(C_m1 - C_m2*G_2*G_3*Rprs_2*Rprs_2_out - C_m2*G_f2*G_f4*Rprs_2*Rprs_2_out - C_m2*G_f2*Rprs_2 - C_m2*G_f2*Rprs_2_out - Cprs_2*G_f2*Rprs_2)
a_0 = G_1*R_L*Rprs_1*Rprs_3*Rprs_f2*(G_2*G_3*Rprs_2 + G_f2)
```

**Denominator coefficients** (`b_k`)

```
b_4 = C_m2*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2*(C_L*C_m1 + C_L*Cprs_1 + C_m1*Cprs_1)
b_3 = C_L*C_m1*C_m2*G_f4*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_L*C_m1*C_m2*R_L*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + C_L*C_m1*C_m2*R_L*Rprs_1*Rprs_2_out*Rprs_3*Rprs_f2 + C_L*C_m1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + C_L*C_m2*Cprs_1*G_f4*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_L*C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + C_L*C_m2*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_3*Rprs_f2 + C_L*C_m2*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_L*Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + C_m1*C_m2*Cprs_1*G_f4*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_m1*C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + C_m1*C_m2*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_3*Rprs_f2 + C_m1*C_m2*Cprs_2*G_f2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_m1*C_m2*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3 + C_m1*C_m2*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m1*C_m2*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_m1*C_m2*Cprs_2*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_m1*Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + C_m2*Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3 + C_m2*Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m2*Cprs_1*Cprs_2*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2
b_2 = C_L*C_m1*R_L*Rprs_1*Rprs_3*Rprs_f2 + C_L*C_m2*G_f4*R_L*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_L*C_m2*R_L*Rprs_2*Rprs_3*Rprs_f2 + C_L*C_m2*R_L*Rprs_2_out*Rprs_3*Rprs_f2 + C_L*Cprs_1*R_L*Rprs_1*Rprs_3*Rprs_f2 + C_L*Cprs_2*R_L*Rprs_2*Rprs_3*Rprs_f2 + C_m1*C_m2*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_m1*C_m2*G_f2*G_f4*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_m1*C_m2*G_f2*R_L*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + C_m1*C_m2*G_f2*R_L*Rprs_1*Rprs_2_out*Rprs_3*Rprs_f2 + C_m1*C_m2*G_f4*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3 + C_m1*C_m2*G_f4*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m1*C_m2*G_f4*R_L*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_m1*C_m2*G_f4*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_m1*C_m2*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m1*C_m2*R_L*Rprs_1*Rprs_2*Rprs_f2 + C_m1*C_m2*R_L*Rprs_1*Rprs_2_out*Rprs_3 + C_m1*C_m2*R_L*Rprs_1*Rprs_2_out*Rprs_f2 + C_m1*C_m2*R_L*Rprs_2*Rprs_3*Rprs_f2 + C_m1*C_m2*R_L*Rprs_2_out*Rprs_3*Rprs_f2 + C_m1*C_m2*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + C_m1*C_m2*Rprs_1*Rprs_2_out*Rprs_3*Rprs_f2 + C_m1*Cprs_1*R_L*Rprs_1*Rprs_3*Rprs_f2 + C_m1*Cprs_2*G_f2*R_L*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + C_m1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_f2 + C_m1*Cprs_2*R_L*Rprs_2*Rprs_3*Rprs_f2 + C_m1*Cprs_2*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + C_m2*Cprs_1*G_f4*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3 + C_m2*Cprs_1*G_f4*R_L*Rprs_1*Rprs_2*Rprs_2_out*Rprs_f2 + C_m2*Cprs_1*G_f4*Rprs_1*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_3 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2*Rprs_f2 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_3 + C_m2*Cprs_1*R_L*Rprs_1*Rprs_2_out*Rprs_f2 + C_m2*Cprs_1*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + C_m2*Cprs_1*Rprs_1*Rprs_2_out*Rprs_3*Rprs_f2 + C_m2*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_3 + C_m2*Cprs_2*R_L*Rprs_2*Rprs_2_out*Rprs_f2 + C_m2*Cprs_2*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_3 + Cprs_1*Cprs_2*R_L*Rprs_1*Rprs_2*Rprs_f2 + Cprs_1*Cprs_2*Rprs_1*Rprs_2*Rprs_3*Rprs_f2
b_1 = C_L*R_L*Rprs_3*Rprs_f2 + C_m1*G_2*G_3*R_L*Rprs_1*Rprs_2*Rprs_3*Rprs_f2 + C_m1*G_f2*R_L*Rprs_1*Rprs_3*Rprs_f2 + C_m1*R_L*Rprs_1*Rprs_3 + C_m1*R_L*Rprs_1*Rprs_f2 + C_m1*R_L*Rprs_3*Rprs_f2 + C_m1*Rprs_1*Rprs_3*Rprs_f2 + C_m2*G_f4*R_L*Rprs_2*Rprs_2_out*Rprs_3 + C_m2*G_f4*R_L*Rprs_2*Rprs_2_out*Rprs_f2 + C_m2*G_f4*Rprs_2*Rprs_2_out*Rprs_3*Rprs_f2 + C_m2*R_L*Rprs_2*Rprs_3 + C_m2*R_L*Rprs_2*Rprs_f2 + C_m2*R_L*Rprs_2_out*Rprs_3 + C_m2*R_L*Rprs_2_out*Rprs_f2 + C_m2*Rprs_2*Rprs_3*Rprs_f2 + C_m2*Rprs_2_out*Rprs_3*Rprs_f2 + Cprs_1*R_L*Rprs_1*Rprs_3 + Cprs_1*R_L*Rprs_1*Rprs_f2 + Cprs_1*Rprs_1*Rprs_3*Rprs_f2 + Cprs_2*R_L*Rprs_2*Rprs_3 + Cprs_2*R_L*Rprs_2*Rprs_f2 + Cprs_2*Rprs_2*Rprs_3*Rprs_f2
b_0 = R_L*Rprs_3 + R_L*Rprs_f2 + Rprs_3*Rprs_f2
```

<details><summary>Lcapy netlist as translated</summary>

```
G_1 Node1 0 NodeInput 0 {-G_1}
Rprs_1 Node1 0 {Rprs_1}
Cprs_1 Node1 0 {Cprs_1}
G_2 Node2 0 Node1 0 {G_2}
Rprs_2 Node2 0 {Rprs_2}
Cprs_2 Node2 0 {Cprs_2}
G_3 NodeOutput 0 Node2 0 {-G_3}
Rprs_3 NodeOutput 0 {Rprs_3}
C_L NodeOutput 0 {C_L}
R_L NodeOutput 0 {R_L}
C_m1 Node1 NodeOutput {C_m1}
G_f2 NodeOutput 0 Node1 0 {-G_f2}
Rprs_f2 NodeOutput 0 {Rprs_f2}
G_f4 Node3 0 Node2 0 {-G_f4}
Rprs_2_out Node3 0 {Rprs_2_out}
C_m2 Node3 Node2 {C_m2}
```

</details>
