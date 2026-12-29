"""Moteur de décompression Bühlmann ZH-L16C (air / nitrox / trimix / héliox).

16 compartiments, tensions N2 et He suivies séparément (Schreiner),
coefficients a/b pondérés par les tensions tissulaires pour les mélanges,
Gradient Factors pour le plafond. Gaz de décompression optionnel avec
bascule à la profondeur autorisée (PpO2 parametree, defaut 1,6 bar).

Usage educatif uniquement : ne remplace ni un ordinateur valide, ni une
formation trimix/nitrox, ni l'avis d'un moniteur. Voir README.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

# --- Coefficients ZH-L16C (Baker / Buhlmann 1995) ---------------------------
HALF_TIMES_N2 = [5.0, 8.0, 12.5, 18.5, 27.0, 38.3, 54.3, 77.0,
                 109.0, 146.0, 187.0, 239.0, 305.0, 390.0, 498.0, 635.0]
A_N2 = [1.1696, 1.0000, 0.8618, 0.7562, 0.6200, 0.5043, 0.4410, 0.4000,
        0.3750, 0.3500, 0.3295, 0.3065, 0.2835, 0.2610, 0.2480, 0.2327]
B_N2 = [0.5578, 0.6514, 0.7222, 0.7825, 0.8126, 0.8434, 0.8693, 0.8910,
        0.9092, 0.9222, 0.9319, 0.9403, 0.9477, 0.9544, 0.9602, 0.9653]
HALF_TIMES_HE = [1.88, 3.02, 4.72, 6.99, 10.21, 14.48, 20.53, 29.11,
                 41.20, 55.19, 70.69, 90.34, 115.29, 147.42, 188.24, 240.03]
A_HE = [1.6189, 1.3830, 1.1919, 1.0458, 0.9220, 0.8205, 0.7305, 0.6502,
        0.5950, 0.5545, 0.5333, 0.5189, 0.5181, 0.5176, 0.5172, 0.5119]
B_HE = [0.4770, 0.5747, 0.6527, 0.7223, 0.7582, 0.7957, 0.8279, 0.8553,
        0.8757, 0.8903, 0.8997, 0.9073, 0.9122, 0.9171, 0.9217, 0.9267]
# Alias historiques (compatibilite ecriture)
HALF_TIMES = HALF_TIMES_N2
A_COEF = A_N2
B_COEF = B_N2

PH2O = 0.0627
BAR_PER_M = 0.1
P_SURFACE = 1.01325
FN2_AIR = 0.79
N_COMP = 16
MAX_DEPTH_DOMAIN = 60.0


# --- Melanges gazeux ---------------------------------------------------------
@dataclass(frozen=True)
class GasMix:
    name: str
    fo2: float
    fhe: float = 0.0

    @property
    def fn2(self):
        return max(0.0, 1.0 - self.fo2 - self.fhe)

    @property
    def is_helium(self):
        return self.fhe > 0.001

    def __post_init__(self):
        if not (0.0 < self.fo2 <= 1.0):
            raise ValueError("FO2 doit être dans ]0,1]")
        if not (0.0 <= self.fhe < 1.0):
            raise ValueError("FHe doit être dans [0,1[")
        if self.fo2 + self.fhe > 1.0 + 1e-9:
            raise ValueError("FO2+FHe ne peut pas dépasser 100 %")


def make_gas(name, fo2_percent, fhe_percent=0.0):
    return GasMix(name, fo2_percent / 100.0, fhe_percent / 100.0)


AIR = GasMix("Air", 0.21, 0.0)
EAN28 = GasMix("EAN28", 0.28)
EAN32 = GasMix("EAN32", 0.32)
EAN36 = GasMix("EAN36", 0.36)
EAN40 = GasMix("EAN40", 0.40)
EAN50 = GasMix("EAN50", 0.50)
EAN80 = GasMix("EAN80", 0.80)
OXYGEN = GasMix("Oxygene pur (deco)", 1.0)
TX21_35 = GasMix("Trimix 21/35", 0.21, 0.35)
TX18_45 = GasMix("Trimix 18/45", 0.18, 0.45)
TX15_60 = GasMix("Trimix 15/60", 0.15, 0.60)
TX12_70 = GasMix("Trimix 12/70", 0.12, 0.70)
HELIOX21 = GasMix("Heliox 21/79", 0.21, 0.79)
HELIOX18 = GasMix("Heliox 18/82", 0.18, 0.82)
HELIOX16 = GasMix("Heliox 16/84", 0.16, 0.84)

GAS_CATALOG = {
    "air": AIR, "ean28": EAN28, "ean32": EAN32, "ean36": EAN36, "ean40": EAN40,
    "ean50": EAN50, "ean80": EAN80, "oxygen": OXYGEN,
    "tx21-35": TX21_35, "tx18-45": TX18_45, "tx15-60": TX15_60, "tx12-70": TX12_70,
    "heliox21": HELIOX21, "heliox18": HELIOX18, "heliox16": HELIOX16,
}
# Gaz usuels en deco (bascule sur la remontee)
DECO_GAS_CATALOG = {k: GAS_CATALOG[k] for k in ("air", "ean36", "ean50", "ean80", "oxygen")}


def _norm_key(key):
    return str(key).strip().lower()


def gas_from_preset(key):
    return GAS_CATALOG.get(_norm_key(key))


def coerce_gas(value, default=AIR):
    """Accepte GasMix, cle de catalogue, dict {name,fo2,fhe} ou float FO2 (legacy)."""
    if value is None:
        return default
    if isinstance(value, GasMix):
        return value
    if isinstance(value, (int, float)):
        return GasMix(f"O2={value*100:.0f}%", float(value), 0.0)
    if isinstance(value, str):
        g = GAS_CATALOG.get(_norm_key(value))
        if g is None:
            raise ValueError(f"Gaz inconnu : {value} (catalogue : {', '.join(GAS_CATALOG)})")
        return g
    if isinstance(value, dict):
        return GasMix(str(value.get("name", "Personnalise")),
                      float(value["fo2"]), float(value.get("fhe", 0.0)))
    raise TypeError(f"Type de gaz non pris en charge : {type(value)}")


# --- Tissus : liste de (PN2, PHe) --------------------------------------------
def pressure_at(depth_m, p_surface=P_SURFACE):
    return p_surface + BAR_PER_M * depth_m


def inspired_pn2(depth_m, gas, p_surface=P_SURFACE):
    g = coerce_gas(gas)
    return (pressure_at(depth_m, p_surface) - PH2O) * g.fn2


def inspired_phe(depth_m, gas, p_surface=P_SURFACE):
    g = coerce_gas(gas)
    return (pressure_at(depth_m, p_surface) - PH2O) * g.fhe


def pp_o2(depth_m, fo2_or_gas, p_surface=P_SURFACE):
    fo2 = fo2_or_gas.fo2 if isinstance(fo2_or_gas, GasMix) else float(fo2_or_gas)
    return pressure_at(depth_m, p_surface) * fo2


def saturated_tissues(p_surface=P_SURFACE):
    pn2 = (p_surface - PH2O) * FN2_AIR
    return [(pn2, 0.0)] * N_COMP


def _schreiner(pt, half_time, pp_start, pp_end, dt):
    if dt <= 0:
        return pt
    k = math.log(2.0) / half_time
    r = (pp_end - pp_start) / dt
    return pp_start + r * dt - r / k + (pt - pp_start + r / k) * math.exp(-k * dt)


def apply_leg(tissues, depth_start, depth_end, dt_min, gas, p_surface=P_SURFACE):
    if dt_min <= 0:
        return list(tissues)
    g = coerce_gas(gas)
    pn20, pn21 = inspired_pn2(depth_start, g, p_surface), inspired_pn2(depth_end, g, p_surface)
    phe0, phe1 = inspired_phe(depth_start, g, p_surface), inspired_phe(depth_end, g, p_surface)
    out = []
    for (tn2, the), htn, hth in zip(tissues, HALF_TIMES_N2, HALF_TIMES_HE):
        out.append((_schreiner(tn2, htn, pn20, pn21, dt_min),
                    _schreiner(the, hth, phe0, phe1, dt_min)))
    return out


def surface_interval(tissues, minutes, gas=AIR, p_surface=P_SURFACE):
    return apply_leg(tissues, 0.0, 0.0, minutes, gas, p_surface)


def total_tensions(tissues):
    return [n + h for n, h in tissues]


# --- Plafond avec coefficients ponderes ---------------------------------------
def _tolerated_pressure(tissues, gf):
    best, best_i = -1e18, 0
    for i, (pn2, phe) in enumerate(tissues):
        total = pn2 + phe
        if total > 1e-12:
            a = (A_N2[i] * pn2 + A_HE[i] * phe) / total
            b = (B_N2[i] * pn2 + B_HE[i] * phe) / total
        else:
            a, b = A_N2[i], B_N2[i]
        p_tol = (total - gf * a) / (1.0 - gf + gf / b)
        if p_tol > best:
            best, best_i = p_tol, i
    return best, best_i


def _as_fraction(gf):
    gf = float(gf)
    return gf / 100.0 if gf > 1 else gf


def ceiling_depth(tissues, gf_low=0.85, gf_high=0.85, p_surface=P_SURFACE):
    gl, gh = _as_fraction(gf_low), _as_fraction(gf_high)
    p_tol, idx = _tolerated_pressure(tissues, gl)
    d_first = (p_tol - p_surface) / BAR_PER_M
    if d_first <= 0 or abs(gl - gh) < 1e-12:
        return d_first, idx
    depth = d_first
    for _ in range(25):
        frac = min(max(depth / d_first, 0.0), 1.0) if d_first > 0 else 0.0
        gf = gh + (gl - gh) * frac
        p_tol, idx = _tolerated_pressure(tissues, gf)
        new_depth = (p_tol - p_surface) / BAR_PER_M
        if abs(new_depth - depth) < 1e-6:
            depth = new_depth
            break
        depth = new_depth
    return depth, idx


def ceil_to_stop(depth, step=3.0):
    return 0.0 if depth <= 0 else math.ceil(depth / step - 1e-9) * step


# --- Profils -------------------------------------------------------------------
@dataclass
class Leg:
    kind: str
    depth_start: float
    depth_end: float
    duration: float
    gas: GasMix = AIR

    @property
    def fo2(self):
        return self.gas.fo2

    @property
    def fhe(self):
        return self.gas.fhe


def square_legs(max_depth, bottom_min, gas=AIR, descent_rate=18.0):
    g = coerce_gas(gas)
    legs = []
    if max_depth > 0:
        legs.append(Leg("descente", 0.0, max_depth, max_depth / descent_rate, g))
    legs.append(Leg("fond", max_depth, max_depth, float(bottom_min), g))
    return legs


def multilevel_legs(points, gas=AIR, descent_rate=18.0, transit_rate=10.0, initial_depth=0.0):
    g = coerce_gas(gas)
    legs = []
    cur = initial_depth
    pts = list(points)
    if pts and cur == 0.0 and pts[0][0] > 0:
        legs.append(Leg("descente", 0.0, pts[0][0], pts[0][0] / descent_rate, g))
        cur = pts[0][0]
        legs.append(Leg("fond", cur, cur, float(pts[0][1]), g))
        pts = pts[1:]
    for depth, dur in pts:
        if depth != cur:
            rate = descent_rate if depth > cur else transit_rate
            legs.append(Leg("transit", cur, depth, abs(depth - cur) / rate, g))
            cur = depth
        legs.append(Leg("fond", cur, cur, float(dur), g))
    return legs


def apply_legs(tissues, legs, p_surface=P_SURFACE):
    t = list(tissues)
    for leg in legs:
        t = apply_leg(t, leg.depth_start, leg.depth_end, leg.duration, leg.gas, p_surface)
    return t


# --- Remontee + paliers (gaz de deco optionnel) ---------------------------------
@dataclass
class AscentResult:
    stops: list = field(default_factory=list)
    stops_display: list = field(default_factory=list)
    tts_mandatory: float = 0.0
    ascent_time_total: float = 0.0
    safety_minutes: float = 0.0
    extended_minutes: float = 0.0
    end_tissues: list = field(default_factory=list)
    timeline: list = field(default_factory=list)
    deco_gas_used: bool = False
    gas_switch_depth: float = None


def _switch_depth(deco_gas, pp_limit, p_surface):
    if deco_gas is None or deco_gas.fo2 <= 0:
        return None
    return (pp_limit / deco_gas.fo2 - p_surface) / BAR_PER_M


def generate_ascent(tissues_start, start_depth, gas=AIR, gf_low=85.0, gf_high=85.0,
                    ascent_rate=10.0, slow_last_3=True, safety_stop=True,
                    extend_last_stop_min=0.0, safety_depth=5.0, safety_minutes=5.0,
                    p_surface=P_SURFACE, deco_gas=None, deco_pp_limit=1.6):
    tissues = list(tissues_start)
    timeline = []
    stops, order = {}, []
    current = float(start_depth)
    travel_time = 0.0
    mandatory_minutes = 0.0
    cur_gas = coerce_gas(gas)
    dgas = coerce_gas(deco_gas, default=None) if deco_gas is not None else None
    sw_depth = _switch_depth(dgas, float(deco_pp_limit), p_surface) if dgas else None
    switched = False

    def maybe_switch():
        nonlocal cur_gas, switched
        if dgas is not None and not switched and sw_depth is not None and current <= sw_depth + 1e-9:
            cur_gas = dgas
            switched = True

    def rate_at(depth):
        return ascent_rate * 0.5 if (slow_last_3 and depth <= 3.0) else ascent_rate

    def move_to(target):
        nonlocal tissues, current, travel_time
        while current > target + 1e-9:
            maybe_switch()
            step = min(1.0, current - target)
            nd = current - step
            dt = step / rate_at(current)
            tissues = apply_leg(tissues, current, nd, dt, cur_gas, p_surface)
            timeline.append(Leg("remontee", current, nd, dt, cur_gas))
            travel_time += dt
            current = nd

    def stay(depth, minutes, kind, count_mandatory=False):
        nonlocal tissues, mandatory_minutes
        maybe_switch()
        tissues = apply_leg(tissues, depth, depth, minutes, cur_gas, p_surface)
        timeline.append(Leg(kind, depth, depth, minutes, cur_gas))
        if count_mandatory:
            mandatory_minutes += minutes

    guard = 0
    while True:
        guard += 1
        if guard > 2000:
            break
        ceil, _ = ceiling_depth(tissues, gf_low, gf_high, p_surface)
        if ceil <= 0:
            break
        stop_depth = ceil_to_stop(ceil)
        if stop_depth >= current:
            stay(current, 1.0, "palier", count_mandatory=True)
            if float(current) not in stops:
                order.append(float(current))
            stops[float(current)] = stops.get(float(current), 0.0) + 1.0
            continue
        move_to(stop_depth)
        while True:
            guard += 1
            if guard > 2000:
                break
            stay(stop_depth, 1.0, "palier", count_mandatory=True)
            if stop_depth not in stops:
                order.append(stop_depth)
                stops[stop_depth] = 0.0
            stops[stop_depth] += 1.0
            ceil2, _ = ceiling_depth(tissues, gf_low, gf_high, p_surface)
            if stop_depth <= 3.0 + 1e-9:
                if ceil2 <= 0:
                    break
            elif ceil2 <= stop_depth - 3.0 + 1e-9:
                break

    has_mandatory = len(stops) > 0
    extended = 0.0
    safety_done = 0.0
    if has_mandatory:
        if extend_last_stop_min and extend_last_stop_min > 0:
            last_depth = order[-1]
            if current > last_depth:
                move_to(last_depth)
            stay(last_depth, float(extend_last_stop_min), "palier", count_mandatory=False)
            extended = float(extend_last_stop_min)
        move_to(0.0)
    elif safety_stop and current > 0:
        s_depth = min(safety_depth, current)
        if s_depth < current - 1e-9:
            move_to(s_depth)
        stay(s_depth, float(safety_minutes), "securite", count_mandatory=False)
        safety_done = float(safety_minutes)
        move_to(0.0)
    else:
        move_to(0.0)

    stops_list = [(d, stops[d]) for d in order]
    display = list(stops_list)
    if has_mandatory and extended > 0:
        display = [(d, m + (extended if i == len(stops_list) - 1 else 0.0))
                   for i, (d, m) in enumerate(stops_list)]
    maybe_switch()
    return AscentResult(
        stops=stops_list, stops_display=display,
        tts_mandatory=travel_time + mandatory_minutes,
        ascent_time_total=travel_time + mandatory_minutes + extended + safety_done,
        safety_minutes=safety_done, extended_minutes=extended,
        end_tissues=list(tissues), timeline=timeline,
        deco_gas_used=bool(switched),
        gas_switch_depth=(max(0.0, sw_depth) if (switched and sw_depth is not None) else None),
    )


# --- Plongee complete -------------------------------------------------------------
@dataclass
class DiveResult:
    max_depth: float
    bottom_time_at_max: float
    runtime_before_ascent: float
    end_depth: float
    tissues_at_bottom_end: list
    leading_compartment: int
    ceiling_at_bottom_end: float
    ascent: AscentResult
    timeline: list
    total_runtime: float
    tts_mandatory: float
    initial_tissues: list = field(default_factory=list)
    gas: GasMix = AIR
    deco_gas: GasMix = None


def simulate_dive(legs, initial_tissues, gas=None, gf_low=85.0, gf_high=85.0,
                  ascent_rate=10.0, slow_last_3=True, safety_stop=True,
                  extend_last_stop_min=0.0, p_surface=P_SURFACE,
                  deco_gas=None, deco_pp_limit=1.6):
    tissues = apply_legs(initial_tissues, legs, p_surface)
    max_depth = max([l.depth_end for l in legs] + [0.0])
    bottom_at_max = sum(l.duration for l in legs if l.kind == "fond" and abs(l.depth_end - max_depth) < 1e-9)
    runtime_before = sum(l.duration for l in legs)
    end_depth = legs[-1].depth_end if legs else 0.0
    bgas = coerce_gas(gas, default=(legs[-1].gas if legs else AIR))
    ceil, lead = ceiling_depth(tissues, gf_low, gf_high, p_surface)
    ascent = generate_ascent(tissues, end_depth, bgas, gf_low, gf_high,
                             ascent_rate, slow_last_3, safety_stop,
                             extend_last_stop_min, p_surface=p_surface,
                             deco_gas=deco_gas, deco_pp_limit=deco_pp_limit)
    return DiveResult(
        max_depth=max_depth, bottom_time_at_max=bottom_at_max,
        runtime_before_ascent=runtime_before, end_depth=end_depth,
        tissues_at_bottom_end=list(tissues), leading_compartment=lead + 1,
        ceiling_at_bottom_end=ceil, ascent=ascent,
        timeline=list(legs) + list(ascent.timeline),
        total_runtime=runtime_before + ascent.ascent_time_total,
        tts_mandatory=ascent.tts_mandatory,
        initial_tissues=list(initial_tissues), gas=bgas,
        deco_gas=coerce_gas(deco_gas, default=None) if deco_gas is not None else None,
    )


def simulate_square(max_depth, bottom_min, initial_tissues, gas=AIR, descent_rate=18.0, **kw):
    g = coerce_gas(gas)
    legs = square_legs(max_depth, bottom_min, g, descent_rate)
    kw.setdefault("gas", g)
    return simulate_dive(legs, initial_tissues, **kw)


# --- NDL / recherches -------------------------------------------------------------
def ndl_remaining(tissues, depth, gf_low=85.0, gf_high=85.0, gas=AIR, p_surface=P_SURFACE):
    g = coerce_gas(gas)
    ceil, _ = ceiling_depth(tissues, gf_low, gf_low, p_surface)
    if ceil > 0:
        return 0.0
    def ceil_after(t):
        t2 = apply_leg(tissues, depth, depth, t, g, p_surface)
        return ceiling_depth(t2, gf_low, gf_low, p_surface)[0]
    lo, hi = 0.0, 1.0
    while ceil_after(hi) <= 0 and hi < 600:
        lo = hi
        hi *= 2
    if hi >= 600:
        return float("inf")
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if ceil_after(mid) <= 0:
            lo = mid
        else:
            hi = mid
    return lo


def _bisect_max(feasible, hi_start=5.0, hi_max=1200.0, tol=0.05):
    if not feasible(0.0):
        return 0.0
    lo, hi = 0.0, hi_start
    while feasible(hi) and hi < hi_max:
        lo = hi
        hi *= 2
    if hi >= hi_max:
        return hi_max
    while hi - lo > tol:
        mid = 0.5 * (lo + hi)
        if feasible(mid):
            lo = mid
        else:
            hi = mid
    return lo


def max_bottom_no_deco(max_depth, initial_tissues, gf_low=85.0, gf_high=85.0, gas=AIR,
                       descent_rate=18.0, p_surface=P_SURFACE):
    g = coerce_gas(gas)
    def feas(t):
        tiss = apply_legs(initial_tissues, square_legs(max_depth, t, g, descent_rate), p_surface)
        return ceiling_depth(tiss, gf_low, gf_low, p_surface)[0] <= 0
    return _bisect_max(feas)


def max_bottom_for_tts(max_depth, initial_tissues, tts_cap, gf_low=85.0, gf_high=85.0, gas=AIR,
                       descent_rate=18.0, ascent_rate=10.0, slow_last_3=True, p_surface=P_SURFACE,
                       deco_gas=None, deco_pp_limit=1.6):
    g = coerce_gas(gas)
    def feas(t):
        r = simulate_square(max_depth, t, initial_tissues, g, descent_rate,
                            gf_low=gf_low, gf_high=gf_high, ascent_rate=ascent_rate,
                            slow_last_3=slow_last_3, safety_stop=False, extend_last_stop_min=0.0,
                            p_surface=p_surface, deco_gas=deco_gas, deco_pp_limit=deco_pp_limit)
        return r.tts_mandatory <= tts_cap + 1e-9
    return _bisect_max(feas)


def max_bottom_with_ndl_margin(max_depth, initial_tissues, margin_min, gf_low=85.0,
                               gf_high=85.0, gas=AIR, descent_rate=18.0, ascent_rate=10.0,
                               slow_last_3=True, p_surface=P_SURFACE):
    g = coerce_gas(gas)
    def feas(t):
        tiss = apply_legs(initial_tissues, square_legs(max_depth, t, g, descent_rate), p_surface)
        if ceiling_depth(tiss, gf_low, gf_low, p_surface)[0] > 0:
            return False
        return ndl_remaining(tiss, max_depth, gf_low, gf_high, gas=g, p_surface=p_surface) >= margin_min - 1e-9
    return _bisect_max(feas)


def max_depth_for_tts(bottom_min, initial_tissues, tts_cap, gf_low=85.0, gf_high=85.0, gas=AIR,
                      descent_rate=18.0, ascent_rate=10.0, slow_last_3=True, depth_max=60.0,
                      p_surface=P_SURFACE, no_deco=False, deco_gas=None, deco_pp_limit=1.6):
    g = coerce_gas(gas)
    def feas(d):
        r = simulate_square(d, bottom_min, initial_tissues, g, descent_rate,
                            gf_low=gf_low, gf_high=gf_high, ascent_rate=ascent_rate,
                            slow_last_3=slow_last_3, safety_stop=False, extend_last_stop_min=0.0,
                            p_surface=p_surface, deco_gas=deco_gas, deco_pp_limit=deco_pp_limit)
        return (len(r.ascent.stops) == 0) if no_deco else (r.tts_mandatory <= tts_cap + 1e-9)
    lo, hi = 0.0, depth_max
    if not feas(hi):
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            if feas(mid):
                lo = mid
            else:
                hi = mid
        return lo
    return depth_max


# --- Gaz : consommation, O2, narcose, densite -------------------------------------
def gas_consumed_litres(timeline, rmv_l_min=15.0, p_surface=P_SURFACE):
    total = 0.0
    for leg in timeline:
        p_avg = 0.5 * (pressure_at(leg.depth_start, p_surface) + pressure_at(leg.depth_end, p_surface))
        total += rmv_l_min * (p_avg / p_surface) * leg.duration
    return total


def mod_depth(fo2_or_gas, pp_limit=1.4, p_surface=P_SURFACE):
    fo2 = fo2_or_gas.fo2 if isinstance(fo2_or_gas, GasMix) else float(fo2_or_gas)
    if fo2 <= 0:
        return float("inf")
    return (pp_limit / fo2 - p_surface) / BAR_PER_M


def equivalent_narcotic_depth(depth_m, gas, p_surface=P_SURFACE):
    g = coerce_gas(gas)
    pn2 = inspired_pn2(depth_m, g, p_surface)
    p_end = pn2 / FN2_AIR + PH2O
    return (p_end - p_surface) / BAR_PER_M


def gas_density(depth_m, gas, p_surface=P_SURFACE, temp_c=20.0):
    """Densite (g/L) approchee du melange a la profondeur (gaz parfait)."""
    g = coerce_gas(gas)
    molar = 32.0 * g.fo2 + 4.0026 * g.fhe + 28.013 * g.fn2
    molar_volume_20c = 24.045  # L/mol a 20 C, 1 atm
    rho_surface = molar / molar_volume_20c
    return rho_surface * pressure_at(depth_m, p_surface) / p_surface


def min_depth_for_ppo2(gas, target_pp=0.21, p_surface=P_SURFACE):
    """Profondeur ou la PpO2 du gaz atteint la cible (gaz hypoxique en surface si > 0)."""
    g = coerce_gas(gas)
    if g.fo2 >= target_pp / p_surface:
        return 0.0
    return max(0.0, (target_pp / g.fo2 - p_surface) / BAR_PER_M)


# Horloge CNS (approximation table NOAA : taux en %/min selon la PpO2)
_CNS_POINTS = [(0.5, 0.0), (0.6, 100/720), (0.7, 100/570), (0.8, 100/450), (0.9, 100/360),
               (1.0, 100/300), (1.1, 100/240), (1.2, 100/210), (1.3, 100/180),
               (1.4, 100/150), (1.5, 100/120), (1.6, 100/45)]


def cns_rate_per_min(pp_o2):
    if pp_o2 < 0.6:
        return 0.0
    pts = _CNS_POINTS
    if pp_o2 >= pts[-1][0]:
        # extrapolation prudente au-dela de 1,6 bar (hors limites : alerte par ailleurs)
        slope = (pts[-1][1] - pts[-2][1]) / (pts[-1][0] - pts[-2][0])
        return min(10.0, pts[-1][1] + slope * (pp_o2 - pts[-1][0]))
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= pp_o2 <= x1:
            return y0 + (y1 - y0) * (pp_o2 - x0) / (x1 - x0)
    return 0.0


def otu_rate_per_min(pp_o2):
    if pp_o2 <= 0.5:
        return 0.0
    return ((pp_o2 - 0.5) / 0.5) ** 0.83


def gas_metrics(timeline, gases_by_leg=None, p_surface=P_SURFACE):
    """Metriques gaz sur une timeline : PpO2 max (fond/remontee), CNS %, OTU, densite max.

    L'integration CNS/OTU utilise la PpO2 moyenne de chaque leg (exacte a
    profondeur constante, approchee en transit par pas de 1 m en remontee).
    """
    max_pp_bottom = 0.0
    max_pp_ascent = 0.0
    max_density = 0.0
    cns = 0.0
    otu = 0.0
    max_depth = 0.0
    in_ascent = False
    for leg in timeline:
        if leg.kind in ("remontee", "palier", "securite"):
            in_ascent = True
        g = leg.gas
        d_avg = 0.5 * (leg.depth_start + leg.depth_end)
        pp = pp_o2(d_avg, g, p_surface)
        pp_max_leg = pp_o2(max(leg.depth_start, leg.depth_end), g, p_surface)
        if in_ascent:
            max_pp_ascent = max(max_pp_ascent, pp_max_leg)
        else:
            max_pp_bottom = max(max_pp_bottom, pp_max_leg)
        max_density = max(max_density, gas_density(max(leg.depth_start, leg.depth_end), g, p_surface))
        max_depth = max(max_depth, leg.depth_start, leg.depth_end)
        cns += cns_rate_per_min(pp) * leg.duration
        otu += otu_rate_per_min(pp) * leg.duration
    return {
        "max_pp_o2_bottom_bar": round(max_pp_bottom, 2),
        "max_pp_o2_ascent_bar": round(max_pp_ascent, 2),
        "cns_percent_dive": round(cns, 1),
        "otu_dive": round(otu, 0),
        "max_density_g_per_l": round(max_density, 1),
        "max_depth_m": max_depth,
    }
