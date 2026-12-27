"""Signal timing analysis (fixed-time, pre-timed signals).

Methods
  * Webster (1958) optimum cycle:      C0 = (1.5 L + 5) / (1 - Y)
      L = total lost time per cycle (s), Y = sum of critical flow ratios y_i = q_i / s_i
  * Effective green split:            g_i = (y_i / Y) (C0 - L)
  * Degree of saturation:             X_i = q_i C / (s_i g_i)
  * HCM uniform delay (d1):           d1 = 0.5 C (1 - g/C)^2 / (1 - min(1, X) g/C)
  * HCM incremental delay (d2):       d2 = 900 T [(X - 1) + sqrt((X - 1)^2 + 8 k I X / (c T))]
      T = analysis period (h), k = 0.5 (pre-timed), I = 1.0 (isolated), c = capacity (veh/h)
  * Level of Service by control delay (HCM signalized intersections):
      A <= 10 s, B <= 20, C <= 35, D <= 55, E <= 80, F > 80
Saturation flow default 1800 PCU/h/lane (HCM base 1900 reduced for local mixed traffic);
the user should replace it with a value measured on site.
"""

import math

LOS_DELAY = [(10, "A"), (20, "B"), (35, "C"), (55, "D"), (80, "E")]


def webster_cycle(L, Y):
    if Y >= 1:
        return None                      # over-saturated: no cycle can serve the demand
    return (1.5 * L + 5) / (1 - Y)


def uniform_delay(C, g, X):
    gc = g / C
    return 0.5 * C * (1 - gc) ** 2 / (1 - min(1.0, X) * gc)


def incremental_delay(X, c, T=0.25, k=0.5, I=1.0):
    if c <= 0:
        return 0.0
    return 900 * T * ((X - 1) + math.sqrt((X - 1) ** 2 + 8 * k * I * X / (c * T)))


def los(delay):
    for lim, g in LOS_DELAY:
        if delay <= lim:
            return g
    return "F"


def analyse(phases, lost_per_phase=4.0, cycle=None, min_cycle=40, max_cycle=150, T=0.25,
            min_green=7.0):
    """phases: [{"name", "flow_pcu_h" (critical approach), "lanes", "sat_per_lane"}].
    Returns the Webster plan, per-phase green/X/delay/LOS and the intersection average."""
    L = lost_per_phase * len(phases)
    ys = []
    for p in phases:
        s = p.get("sat_per_lane", 1800) * max(1, p.get("lanes", 1))
        ys.append(p["flow_pcu_h"] / s if s else 0.0)
    Y = sum(ys)
    c0 = webster_cycle(L, Y)
    oversat = c0 is None
    C = cycle or (max_cycle if oversat else min(max_cycle, max(min_cycle, c0)))
    eff = C - L
    out = []
    tot_d, tot_q = 0.0, 0.0
    greens = [eff * (y / Y) if Y > 0 else eff / len(phases) for y in ys]
    short = [i for i, g in enumerate(greens) if g < min_green]      # minimum green for safety
    if short and len(short) < len(greens):
        spare = eff - min_green * len(short)
        rest = sum(ys[i] for i in range(len(ys)) if i not in short) or 1
        greens = [min_green if i in short else spare * ys[i] / rest for i in range(len(ys))]
    for p, y, g in zip(phases, ys, greens):
        s = p.get("sat_per_lane", 1800) * max(1, p.get("lanes", 1))
        cap = s * g / C
        X = p["flow_pcu_h"] / cap if cap else 0.0
        d = uniform_delay(C, g, X) + incremental_delay(X, cap, T)
        if p["flow_pcu_h"] <= 0:
            d = 0.0
        out.append({"name": p["name"], "flow_pcu_h": p["flow_pcu_h"], "y": round(y, 3),
                    "green_s": round(g, 1), "capacity_pcu_h": round(cap), "X": round(X, 2),
                    "delay_s": round(d, 1), "los": los(d)})
        tot_d += d * p["flow_pcu_h"]
        tot_q += p["flow_pcu_h"]
    avg = tot_d / tot_q if tot_q else 0.0
    return {"lost_time_s": L, "Y": round(Y, 3), "webster_cycle_s": None if oversat else round(c0, 1),
            "cycle_s": round(C, 1), "oversaturated": oversat, "phases": out,
            "avg_delay_s": round(avg, 1), "los": los(avg)}


def self_test():
    """Hand-checked cases (documented in the report appendix)."""
    assert abs(webster_cycle(10, 0.6) - 50.0) < 1e-9                  # (15 + 5) / 0.4
    assert abs(uniform_delay(60, 27, 0.8) - 14.18) < 0.01              # 0.5*60*0.55^2/0.64
    assert los(10) == "A" and los(35) == "C" and los(81) == "F"
    r = analyse([{"name": "N-S", "flow_pcu_h": 900, "lanes": 2, "sat_per_lane": 1800},
                 {"name": "E-W", "flow_pcu_h": 540, "lanes": 1, "sat_per_lane": 1800}], 4.0)
    assert r["Y"] == 0.55 and r["webster_cycle_s"] == round((1.5 * 8 + 5) / 0.45, 1)
    assert webster_cycle(8, 1.05) is None
    return True
