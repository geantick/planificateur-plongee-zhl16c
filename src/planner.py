"""Planificateur de plongée LIFRAS/MADECO (édition 2025) sur Bühlmann ZH-L16C.

Couche 1 : décompression ZH-L16C + Gradient Factors (buhlmann.py).
Couche 2 : règles MADECO (GF 85-90, NDL >= 5 min, TTS <= 25 min / 60 m,
           pas de paliers profonds, palier de sécurité 5 min à 5 m ou
           prolongement du dernier palier de 5 min, plongées successives...).
Couche 3 : heuristique transparente froid / fatigue / effort (MADECO §5.3
           et §6.5). Ces facteurs ne sont PAS dans ZH-L16 : ils sont traduits
           en marges opérationnelles (plafond de TTS, marge NDL, profondeur
           conseillée, annulation) affichées point par point.

Usage éducatif : ne remplace ni un ordinateur validé, ni une formation,
ni l'avis d'un moniteur/médecin. Voir README.md.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timedelta

from buhlmann import (AIR, GAS_CATALOG, GasMix, coerce_gas,
                      equivalent_narcotic_depth, gas_consumed_litres, gas_density,
                      gas_from_preset, gas_metrics, make_gas,
                      max_bottom_for_tts, max_bottom_with_ndl_margin,
                      max_bottom_no_deco, min_depth_for_ppo2, mod_depth,
                      multilevel_legs, ndl_remaining, pp_o2, saturated_tissues,
                      simulate_dive, simulate_square, square_legs, surface_interval)

# Constantes de domaine MADECO §3.2 (importées sans dépendance circulaire)
try:
    from buhlmann import MAX_DEPTH_DOMAIN  # noqa
except ImportError:
    MAX_DEPTH_DOMAIN = 60.0

SUITS = {
    "etanche": "Étanché bien ajusté + sous-vêtements",
    "humide7": "Humide 7 mm + gants/capuche",
    "humide5": "Humide 5 mm",
    "humide_fine": "Humide fine / peu couvrante",
    "inadaptée": "Protection inadaptée",
}
EFFORTS = {"faible": "Faible", "modere": "Modéré", "fort": "Fort (courant/effort)"}


def _alert(severity, ref, message):
    return {"severity": severity, "ref": ref, "message": message}


# ---------------------------------------------------------------------------
# Risque froid / fatigue / contexte
# ---------------------------------------------------------------------------
def evaluate_risk(inp: dict, exposure: dict) -> dict:
    """Score heuristique 0-100 (pas une probabilité d'ADD) + politique associée."""
    breakdown = []
    red_flags = []
    fatigue_raw = 0.0

    sleep = float(inp.get("sleep_hours", 7.5))
    if sleep >= 8:
        pts_sleep = 0.0
    elif sleep >= 7:
        pts_sleep = 4.0
    elif sleep >= 6:
        pts_sleep = 8.0
    elif sleep >= 5:
        pts_sleep = 14.0
    elif sleep >= 4:
        pts_sleep = 20.0
    else:
        pts_sleep = 28.0
    fatigue_raw += pts_sleep
    breakdown.append((f"Sommeil {sleep:g} h", pts_sleep))

    fatigue = float(inp.get("fatigue", 3.0))
    breakdown.append((f"Fatigue ressentie {fatigue:g}/10", fatigue * 2.0))
    fatigue_raw += fatigue * 2.0

    stress = float(inp.get("stress", 2.0))
    breakdown.append((f"Stress {stress:g}/10", stress))
    fatigue_raw += stress

    if not inp.get("hydration_ok", True):
        fatigue_raw += 5.0
        breakdown.append(("Hydratation insuffisante", 5.0))
    if inp.get("unwell", False):
        fatigue_raw += 20.0
        breakdown.append(("Je ne me sens pas bien", 20.0))
        red_flags.append("Malaise / état de santé altéré déclaré : ne pas plonger sans avis médical/moniteur.")
    if fatigue >= 9:
        red_flags.append("Fatigue importante déclarée (MADECO §5.3 : annuler la plongée).")
    if stress >= 9:
        red_flags.append("Stress important déclaré (MADECO §5.3 : annuler la plongée).")
    if sleep < 4:
        red_flags.append("Moins de 4 h de sommeil : dette de sommeil majeure.")
    fatigue_pts = min(40.0, fatigue_raw)

    # Froid
    wt = float(inp.get("water_temp_c", 15.0))
    if wt >= 22:
        pts_t = 0.0
    elif wt >= 18:
        pts_t = 2.0
    elif wt >= 14:
        pts_t = 6.0
    elif wt >= 10:
        pts_t = 12.0
    elif wt >= 6:
        pts_t = 18.0
    elif wt >= 2:
        pts_t = 24.0
    else:
        pts_t = 30.0
    breakdown.append((f"Eau à {wt:g} °C", pts_t))
    suit_pts = {"etanche": 0.0, "humide7": 5.0, "humide5": 10.0,
                "humide_fine": 18.0, "inadaptée": 26.0}.get(inp.get("suit", "humide5"), 10.0)
    breakdown.append((f"Protection : {SUITS.get(inp.get('suit', 'humide5'), inp.get('suit'))}", suit_pts))
    cold_pts = pts_t + suit_pts
    if float(inp.get("fhe", 0.0)) >= 0.25:
        cold_pts += 5.0
        breakdown.append((f"Hélium ({float(inp.get('fhe'))*100:.0f} %) : pertes thermiques respiratoires accrues", 5.0))
    if inp.get("cold_previous", False):
        cold_pts += 12.0
        breakdown.append(("Froid lors de la plongée précédente", 12.0))
    if inp.get("cold_severe_previous", False):
        cold_pts += 10.0
        breakdown.append(("Frissons persistants/claquement de dents à la plongée précédente", 10.0))
        red_flags.append("Froid sévère à la plongée précédente : une nouvelle plongée à décompression est déconseillée (MADECO §6.5).")
    cold_pts = min(40.0, cold_pts)

    # Exposition prévue (durée totale, durée de paliers)
    exp_pts = 0.0
    runtime = float(exposure.get("runtime_min", 0.0))
    stops_min = float(exposure.get("stops_minutes", 0.0))
    if runtime > 105:
        exp_pts += 8.0
    elif runtime > 75:
        exp_pts += 4.0
    if stops_min >= 30:
        exp_pts += 7.0
    elif stops_min >= 15:
        exp_pts += 4.0
    if exp_pts:
        breakdown.append((f"Exposition prévue longue (runtime {runtime:.0f} min, paliers {stops_min:.0f} min)", exp_pts))
        cold_pts = min(40.0, cold_pts + exp_pts)

    effort = inp.get("effort", "modere")
    effort_pts = {"faible": 0.0, "modere": 4.0, "fort": 10.0}.get(effort, 4.0)
    breakdown.append((f"Effort / courant : {EFFORTS.get(effort, effort)}", effort_pts))

    ctx_pts = 0.0
    if int(inp.get("consecutive_days", 1)) >= 5:
        ctx_pts += 6.0
        breakdown.append((f"{int(inp.get('consecutive_days',1))} jours de plongée consécutifs", 6.0))
    if int(inp.get("dives_today_done", 0)) >= 2:
        ctx_pts += 5.0
        breakdown.append((f"Déjà {int(inp.get('dives_today_done', 0))} plongées aujourd'hui", 5.0))
    if int(inp.get("deco_today_done", 0)) >= 1:
        ctx_pts += 5.0
        n_deco = int(inp.get("deco_today_done", 0))
        breakdown.append((f"Déjà {n_deco} plongée{'s' if n_deco > 1 else ''} à décompression aujourd'hui", 5.0))
    ctx_pts = min(10.0, ctx_pts)

    score = fatigue_pts + cold_pts + effort_pts + ctx_pts
    if score < 25:
        level = "faible"
    elif score < 50:
        level = "modere"
    elif score < 75:
        level = "eleve"
    else:
        level = "critique"
    if inp.get("cold_severe_previous", False) and level in ("faible", "modere"):
        level = "eleve"
    if red_flags:
        # Les drapeaux rouges seuls ne forcent pas l'annulation sauf fatigue/
        # stress/malaise/sommeil extrême (déjà listés) : on monte au moins à élevé,
        # et à critique si fatigue/stress >= 9, malaise ou sommeil < 4 h.
        severe = (fatigue >= 9 or stress >= 9 or inp.get("unwell", False) or sleep < 4)
        level = "critique" if severe else (level if level in ("eleve", "critique") else "eleve")

    base_tts = float(inp.get("tts_cap_base", 25.0))
    base_ndl = float(inp.get("ndl_margin_base", 5.0))
    policies = {
        "faible":   dict(tts_cap=base_tts, ndl_margin=base_ndl, deco_allowed=True,
                         depth_reduction_m=0.0, depth_cap_m=60.0, extra_si_min=0, cancel=False),
        "modere":   dict(tts_cap=min(base_tts, 20.0), ndl_margin=max(base_ndl, 10.0), deco_allowed=True,
                         depth_reduction_m=5.0, depth_cap_m=60.0, extra_si_min=60, cancel=False),
        "eleve":    dict(tts_cap=0.0, ndl_margin=max(base_ndl, 10.0), deco_allowed=False,
                         depth_reduction_m=10.0, depth_cap_m=30.0, extra_si_min=120, cancel=False),
        "critique": dict(tts_cap=0.0, ndl_margin=max(base_ndl, 10.0), deco_allowed=False,
                         depth_reduction_m=0.0, depth_cap_m=0.0, extra_si_min=0, cancel=True),
    }
    labels = {"faible": "Faible", "modere": "Modéré", "eleve": "Élevé", "critique": "Critique"}
    return {
        "score": round(score, 1), "level": level, "level_label": labels[level],
        "fatigue_pts": round(fatigue_pts, 1), "cold_pts": round(cold_pts, 1),
        "effort_pts": effort_pts, "context_pts": ctx_pts,
        "breakdown": [{"label": lab, "points": pts} for lab, pts in breakdown],
        "red_flags": red_flags, "policy": policies[level],
    }


# ---------------------------------------------------------------------------
# État initial (plongées précédentes + intervalles de surface)
# ---------------------------------------------------------------------------
def parse_local_dt(value):
    """Parse une date/heure locale naive ISO ('2027-01-04T13:00') ou None."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _fmt_local_dt(dt):
    return dt.isoformat(timespec="minutes") if dt else None


def simulate_prev_chain(prev_dives, gf_low=85.0, gf_high=85.0, ascent_rate=10.0,
                        descent_rate=18.0, slow_last_3=True, p_surface=1.01325,
                        plan_start_dt=None):
    """Simule la chaîne des plongées précédentes (carrées ou multiniveaux).

    Horodatages optionnels : si la mise à l'eau suivante (ou planifiée) est
    datée, l'intervalle de surface est calculé (sortie simulée = mise à l'eau
    + durée totale simulée) ; sinon l'intervalle manuel si_after_min s'applique.
    Retourne un dict tissues/last_si/results/computed/issues/starts/exits.
    """
    tissues = saturated_tissues(p_surface)
    results, computed, issues, starts, exits = [], [], [], [], []
    last_si = None
    prev_dives = prev_dives or []
    for pd in prev_dives:
        raw = pd.get("start_datetime")
        dt = parse_local_dt(raw)
        if raw and dt is None:
            issues.append({"severity": "attention", "ref": "dates",
                           "message": f"Date/heure invalide ignorée pour une plongée précédente : {raw}"})
        starts.append(dt)
    for i, pd in enumerate(prev_dives):
        if "gas" in pd and pd["gas"] is not None:
            pd_gas = coerce_gas(pd["gas"])
        elif "fo2" in pd or "fhe" in pd:
            pd_gas = GasMix(str(pd.get("gas_name", "Personnalisé")),
                            float(pd.get("fo2", 0.21)), float(pd.get("fhe", 0.0)))
        else:
            pd_gas = AIR
        if pd.get("segments"):
            legs = multilevel_legs([(float(s[0]), float(s[1])) for s in pd["segments"]],
                                   pd_gas, descent_rate=descent_rate, transit_rate=10.0)
            r = simulate_dive(legs, tissues, gas=pd_gas,
                              gf_low=gf_low, gf_high=gf_high, ascent_rate=ascent_rate,
                              slow_last_3=slow_last_3, safety_stop=True,
                              extend_last_stop_min=5.0, p_surface=p_surface)
        else:
            r = simulate_square(float(pd["depth"]), float(pd["bottom_min"]), tissues,
                                pd_gas, descent_rate=descent_rate,
                                gf_low=gf_low, gf_high=gf_high, ascent_rate=ascent_rate,
                                slow_last_3=slow_last_3, safety_stop=True,
                                extend_last_stop_min=5.0, p_surface=p_surface)
        results.append(r)
        tissues = list(r.ascent.end_tissues)
        exit_dt = (starts[i] + timedelta(minutes=r.total_runtime)) if starts[i] else None
        exits.append(exit_dt)
        next_start = starts[i + 1] if i + 1 < len(prev_dives) else plan_start_dt
        si_computed = False
        if exit_dt is not None and next_start is not None:
            si = (next_start - exit_dt).total_seconds() / 60.0
            si_computed = True
            if si < 0:
                issues.append({"severity": "erreur", "ref": "dates",
                               "message": f"Chevauchement chronologique : mise à l'eau suivante avant la sortie simulée de la plongée précédente n°{i+1} (SI forcé à 0)."})
                si = 0.0
        else:
            si = float(pd.get("si_after_min", 0.0))
        if si > 0:
            tissues = surface_interval(tissues, si, AIR, p_surface=p_surface)
        last_si = si
        computed.append({"start_datetime": _fmt_local_dt(starts[i]),
                         "exit_datetime": _fmt_local_dt(exit_dt),
                         "si_after_min": round(si, 1),
                         "si_computed": si_computed})
    return {"tissues": tissues, "last_si": last_si, "results": results,
            "computed": computed, "issues": issues, "starts": starts, "exits": exits}


def build_initial_tissues(prev_dives, gf_low=85.0, gf_high=85.0, ascent_rate=10.0,
                          descent_rate=18.0, slow_last_3=True, p_surface=1.01325,
                          plan_datetime=None):
    """prev_dives : [{depth, bottom_min} ou {segments=[[profondeur, minutes], ...]},
    gas|fo2|fhe, si_after_min, start_datetime?}] chronologiques.

    Les plongées précédentes (carrées ou multiniveaux) sont simulées avec les
    mêmes réglages GF et le prolongement de 5 min du dernier palier / palier
    de sécurité MADECO.
    Retourne (tissus, si_avant_plongee_min ou None, liste de résultats).
    """
    chain = simulate_prev_chain(prev_dives, gf_low, gf_high, ascent_rate, descent_rate,
                                slow_last_3, p_surface, parse_local_dt(plan_datetime))
    return chain["tissues"], chain["last_si"], chain["results"]


def _gas_risk_panel(gas, deco_gas, deco_pp_limit, metrics, cns_day, otu_day, end_m, density_max, prelim, p_surface):
    """Risques spécifiques du/des gaz du plan, lisibles au briefing."""
    risks = []
    ppb = metrics["max_pp_o2_bottom_bar"]
    lvl_o2 = "erreur" if ppb > 1.6 else "attention" if ppb > 1.4 else "info"
    risks.append({
        "title": "Oxygène (toxicité aiguë)",
        "level": lvl_o2,
        "detail": (f"PpO2 fond ≈ {ppb:.2f} bar · MOD 1,4 bar = {max(0.0, mod_depth(gas,1.4,p_surface)):.0f} m, "
                   f"MOD 1,6 bar = {max(0.0, mod_depth(gas,1.6,p_surface)):.0f} m. "
                   + ("Limiter l'effort et ne pas dépasser la MOD (risque convulsif sans signe avant-coureur fiable)." if ppb > 1.4
                      else "Rester sous la MOD de travail 1,4 bar.")),
    })
    risks.append({
        "title": "Oxygène (CNS / pulmonaire)",
        "level": "erreur" if cns_day > 100 else "attention" if cns_day > 80 or otu_day > 615 else "info",
        "detail": f"Horloge CNS estimée : plongée {metrics['cns_percent_dive']:.0f} %, jour ≈ {cns_day:.0f} % (seuil 100 %) · OTU plongée {metrics['otu_dive']:.0f}, jour ≈ {otu_day:.0f} (repère pulmonaire 615/jour). Estimation NOAA, sans crédit de récupération en surface.",
    })
    risks.append({
        "title": "Azote (narcose)",
        "level": "attention" if end_m > 40 else "info",
        "detail": f"END ≈ {end_m:.0f} m pour {prelim.max_depth:.0f} m réels (gaz : FN2 {gas.fn2*100:.0f} %). " +
                  ("Narcose marquée : plan simplifié, tâches critiques limitées." if end_m > 40 else
                   "Narcose modérée à prévoir." if end_m > 30 else "Narcose limitée à cette profondeur avec ce gaz."),
    })
    risks.append({
        "title": "Densité / CO2",
        "level": "attention" if density_max > 6.0 else "info",
        "detail": f"Densité max ≈ {density_max:.1f} g/L (repère 6 g/L). " +
                  ("Effort respiratoire élevé : risque de rétention de CO2, surtout avec effort/courant." if density_max > 6.0
                   else "Densité contenue : travail respiratoire acceptable."),
    })
    if gas.fo2 < 0.21:
        pp_surf = gas.fo2 * p_surface
        risks.append({
            "title": "Hypoxie en surface",
            "level": "erreur" if pp_surf < 0.16 else "attention",
            "detail": f"PpO2 en surface ≈ {pp_surf:.2f} bar. Gaz respirable (PpO2 ≥ 0,21) seulement vers {min_depth_for_ppo2(gas,0.21,p_surface):.0f} m : gaz de voyage oxygéné requis pour la mise à l'eau et les débuts de plongée.",
        })
    if gas.fhe > 0.001:
        risks.append({
            "title": "Hélium (spécificités)",
            "level": "info",
            "detail": (f"FHe {gas.fhe*100:.0f} % : réduit narcose et densité, mais pertes thermiques accrues (intégrées au score froid), "
                       "voix déformée (communications prévues), échauffement/HPNS aux très grandes profondeurs, coût et logistique. "
                       "Hors domaine MADECO (air/nitrox) : formation trimix requise."),
        })
    if deco_gas is not None:
        risks.append({
            "title": "Gaz de décompression",
            "level": "info",
            "detail": (f"{deco_gas.name} (O2 {deco_gas.fo2*100:.0f} %"
                       + (f", He {deco_gas.fhe*100:.0f} %" if deco_gas.fhe else "") +
                       f") : bascule à PpO2 ≤ {deco_pp_limit:g} bar, soit ≈ {max(0.0,(deco_pp_limit/deco_gas.fo2-p_surface)/0.1):.0f} m"
                       + (f", utilisée à ≈ {prelim.ascent.gas_switch_depth:.0f} m sur ce plan." if prelim.ascent.deco_gas_used else " (non utilisée sur ce profil).")
                       + " Ne jamais respirer ce gaz plus profond que la bascule."),
        })
    return risks


def is_successive_day(prev_dives):
    """Vrai si la chaîne se termine dans le 'jour courant' (< 12 h de SI)."""
    if not prev_dives:
        return False
    last_si = float(prev_dives[-1].get("si_after_min", 0.0))
    return last_si < 720.0


def derive_day_counters(prev_dives, prev_results, manual=None, ctx=None):
    """Compteurs de journée déduits de la chaîne des plongées précédentes.

    Le groupe du jour courant est relié à la plongée planifiée par des
    intervalles < 12 h. Si une chaîne de plongées précédentes est présente,
    les plongées du jour (et à décompression) en sont uniquement déduites
    (supprimer une ligne les fait donc redescendre). Sans chaîne détaillée,
    les valeurs manuelles s'appliquent. Les jours consécutifs effectifs sont
    le maximum entre la déclaration manuelle et les groupes de jours présents
    dans la chaîne (+ le jour planifié s'il ouvre un groupe), car la chaîne
    peut ne couvrir qu'une partie du séjour.
    """
    manual = manual or {}
    ctx = ctx or {}
    prev_dives = prev_dives or []
    n = len(prev_dives)

    def si_of(i):
        eff = ctx.get("effective_si")
        if eff is not None and eff[i] is not None:
            return float(eff[i])
        return float(prev_dives[i].get("si_after_min", 0.0))

    trailing = 0
    deco_trailing = 0
    if n and si_of(n - 1) < 720.0:
        i = n - 1
        while True:
            trailing += 1
            if prev_results[i].ascent.stops:
                deco_trailing += 1
            if i == 0 or si_of(i - 1) >= 720.0:
                break
            i -= 1
    groups_prev = 0
    for i in range(n):
        if i == 0 or si_of(i - 1) >= 720.0:
            groups_prev += 1
    planned_new_group = (n == 0 or si_of(n - 1) >= 720.0)
    derived_consec = 1 if n == 0 else groups_prev + (1 if planned_new_group else 0)
    derived_hours = (si_of(n - 1) / 60.0) if (n and planned_new_group) else None
    manual_hours = manual.get("hours_since_last_yesterday")
    if trailing > 0:
        hours_eff = None
    elif derived_hours is not None:
        hours_eff = derived_hours
    else:
        hours_eff = float(manual_hours) if manual_hours not in (None, "") else None
    has_chain = n > 0
    # Mode calendrier : si la plongée planifiée et au moins une précédente sont
    # datées, les compteurs du jour viennent des dates de mise à l'eau.
    calendar = None
    plan_start_dt = ctx.get("plan_start_dt")
    starts = ctx.get("starts") or []
    if plan_start_dt is not None and any(starts):
        plan_day = plan_start_dt.date()
        cal_dives = 0
        cal_deco = 0
        date_set = set()
        for i, st in enumerate(starts):
            if st is None:
                continue
            date_set.add(st.date())
            if st.date() == plan_day:
                cal_dives += 1
                if prev_results[i].ascent.stops:
                    cal_deco += 1
        streak = 1
        cursor = plan_day - timedelta(days=1)
        while cursor in date_set:
            streak += 1
            cursor -= timedelta(days=1)
        cal_hours = None
        if cal_dives == 0:
            dated = [i for i, st in enumerate(starts) if st is not None]
            if dated:
                last_dated = dated[-1]
                exits = ctx.get("exits") or []
                if last_dated == n - 1 and last_dated < len(exits) and exits[last_dated] is not None:
                    cal_hours = (plan_start_dt - exits[last_dated]).total_seconds() / 3600.0
        calendar = {
            "active": True,
            "dives_today_done": cal_dives,
            "deco_today_done": cal_deco,
            "consecutive_days": streak,
            "hours_since_last_yesterday": cal_hours if cal_dives == 0 else None,
        }
    if calendar is not None:
        return {
            "dives_today_done": calendar["dives_today_done"],
            "deco_today_done": calendar["deco_today_done"],
            "consecutive_days": max(calendar["consecutive_days"], int(manual.get("consecutive_days", 1) or 1)),
            "hours_since_last_yesterday": calendar["hours_since_last_yesterday"],
            "si_since_last_min": si_of(n - 1) if n else manual.get("si_since_last_min"),
            "derived": {
                "dives_today_done": trailing,
                "deco_today_done": deco_trailing,
                "consecutive_days": derived_consec,
                "hours_since_last_yesterday": derived_hours,
            },
            "calendar": calendar,
        }
    return {
        # Chaîne présente : compteurs uniquement déduits de la chaîne (sinon une
        # valeur auto-remplie resterait collée après suppression d'une ligne).
        # Sans chaîne détaillée : saisie manuelle.
        "dives_today_done": trailing if has_chain else int(manual.get("dives_today_done", 0) or 0),
        "deco_today_done": deco_trailing if has_chain else int(manual.get("deco_today_done", 0) or 0),
        # Jours consécutifs : la chaîne peut être partielle (ex. jour courant seul),
        # la valeur manuelle reste donc plancher du calcul.
        "consecutive_days": max(derived_consec, int(manual.get("consecutive_days", 1) or 1)),
        "hours_since_last_yesterday": hours_eff,
        "si_since_last_min": si_of(n - 1) if n else manual.get("si_since_last_min"),
        "derived": {
            "dives_today_done": trailing,
            "deco_today_done": deco_trailing,
            "consecutive_days": derived_consec,
            "hours_since_last_yesterday": derived_hours,
        },
        "calendar": None,
    }


# ---------------------------------------------------------------------------
# Planification complète
# ---------------------------------------------------------------------------
def plan(req: dict) -> dict:
    gf_low = float(req.get("gf_low", 85.0))
    gf_high = float(req.get("gf_high", 85.0))
    # Gaz : preset catalogue / GasMix / dict, sinon champs fo2/fhe (fractions)
    if req.get("gas") is not None:
        gas = coerce_gas(req["gas"])
    elif req.get("gas_preset"):
        gas = coerce_gas(req["gas_preset"])
    elif "fo2" in req or "fhe" in req:
        gas = GasMix(str(req.get("gas_name", "Personnalisé")),
                     float(req.get("fo2", 0.21)), float(req.get("fhe", 0.0)))
    else:
        gas = AIR
    deco_gas = coerce_gas(req["deco_gas"], default=None) if req.get("deco_gas") else None
    deco_pp_limit = float(req.get("deco_pp_limit", 1.6))
    fo2 = gas.fo2  # compat affichage legacy
    ascent_rate = float(req.get("ascent_rate", 10.0))
    descent_rate = float(req.get("descent_rate", 18.0))
    slow_last_3 = bool(req.get("slow_last_3", True))
    p_surface = float(req.get("p_surface", 1.01325))
    safety_stop = bool(req.get("safety_stop", True))
    extend_last = float(req.get("extend_last_stop_min", 5.0))
    prev_dives = req.get("prev_dives", []) or []
    mode = req.get("mode", "carre")  # carre | multiniveaux
    segments = req.get("segments", [])  # [[depth, minutes], ...]

    if mode == "carre":
        depth = float(req.get("depth", 30.0))
        bottom = float(req.get("bottom_min", 30.0))
    else:
        depth = max((float(s[0]) for s in segments), default=0.0)
        bottom = sum(float(s[1]) for s in segments)

    plan_start_dt = parse_local_dt(req.get("plan_datetime"))
    date_issues = []
    if req.get("plan_datetime") and plan_start_dt is None:
        date_issues.append({"severity": "attention", "ref": "dates",
                            "message": f"Date/heure planifiée invalide ignorée : {req.get('plan_datetime')}"})
    chain = simulate_prev_chain(prev_dives, gf_low, gf_high, ascent_rate, descent_rate,
                                slow_last_3, p_surface, plan_start_dt)
    tissues0, last_si, prev_results = chain["tissues"], chain["last_si"], chain["results"]
    prev_computed = chain["computed"]
    date_issues.extend(chain["issues"])

    def run_at(d, b):
        if mode == "carre":
            return simulate_square(d, b, tissues0, gas, descent_rate=descent_rate,
                                   gf_low=gf_low, gf_high=gf_high, ascent_rate=ascent_rate,
                                   slow_last_3=slow_last_3, safety_stop=safety_stop,
                                   extend_last_stop_min=extend_last, p_surface=p_surface,
                                   deco_gas=deco_gas, deco_pp_limit=deco_pp_limit)
        legs = multilevel_legs([(float(s[0]), float(s[1])) for s in segments], gas,
                               descent_rate=descent_rate, transit_rate=10.0)
        return simulate_dive(legs, tissues0, gas=gas, gf_low=gf_low, gf_high=gf_high,
                             ascent_rate=ascent_rate, slow_last_3=slow_last_3,
                             safety_stop=safety_stop, extend_last_stop_min=extend_last,
                             p_surface=p_surface, deco_gas=deco_gas, deco_pp_limit=deco_pp_limit)

    prelim = run_at(depth, bottom)
    stops_minutes = sum(m for _, m in prelim.ascent.stops)
    exposure = {"runtime_min": prelim.total_runtime, "stops_minutes": stops_minutes}
    day_counters = derive_day_counters(prev_dives, prev_results, req, ctx={
        "plan_start_dt": plan_start_dt, "starts": chain["starts"], "exits": chain["exits"],
        "effective_si": [c["si_after_min"] for c in prev_computed]})
    risk_req = dict(req)
    risk_req.setdefault("fhe", gas.fhe)
    risk_req["dives_today_done"] = day_counters["dives_today_done"]
    risk_req["deco_today_done"] = day_counters["deco_today_done"]
    risk_req["consecutive_days"] = day_counters["consecutive_days"]
    risk = evaluate_risk(risk_req, exposure)
    policy = risk["policy"]

    has_deco = len(prelim.ascent.stops) > 0
    ndl_at_end = None
    if depth > 0:
        ndl_at_end = ndl_remaining(prelim.tissues_at_bottom_end, prelim.end_depth,
                                   gf_low=gf_low, gf_high=gf_high, gas=gas, p_surface=p_surface)
        if has_deco:
            ndl_at_end = 0.0
    ndl_max_bottom = None
    if mode == "carre":
        ndl_max_bottom = max_bottom_no_deco(depth, tissues0, gf_low, gf_high, gas=gas,
                                            descent_rate=descent_rate, p_surface=p_surface)

    alerts = []
    for iss in date_issues:
        alerts.append(_alert(iss["severity"], iss["ref"], iss["message"]))
    # Domaine MADECO
    if depth > 60.0:
        alerts.append(_alert("erreur", "MADECO §3.2", f"Profondeur {depth:g} m > 60 m : hors du domaine du manuel MADECO (≤ 60 m, TTS ≤ 25 min)."))
    if prelim.tts_mandatory > 25.0 + 1e-9:
        alerts.append(_alert("erreur", "MADECO §3.2", f"TTS obligatoire {prelim.tts_mandatory:.1f} min > 25 min : hors du domaine MADECO. Réduisez profondeur/temps de fond."))
    if not (85.0 <= gf_low <= 90.0 and gf_low == gf_high):
        alerts.append(_alert("attention", "MADECO §4.1.3",
                             f"GF {gf_low:g}/{gf_high:g} : le MADECO recommande GF bas = GF haut entre 85 % et 90 %. Vérifiez la compatibilité avec la palanquée (§4.2)."))
    if gf_low < gf_high - 1e-9:
        alerts.append(_alert("info", "MADECO §4.1.1",
                             "GF bas < GF haut : le 1er palier sera plus profond. Le MADECO recommande de ne pas activer les paliers profonds pour l'air/nitrox ≤ 60 m."))
    if ascent_rate > 10.0:
        alerts.append(_alert("attention", "MADECO §6.3.1", f"Vitesse de remontée {ascent_rate:g} m/min > 10 m/min (référence par défaut du MADECO)."))

    # Politique de risque
    if policy["cancel"]:
        alerts.append(_alert("erreur", "MADECO §5.3/§6.5", "Risque critique (fatigue/stress/santé) : annuler la plongée."))
    if not policy["deco_allowed"] and risk["level"] == "eleve":
        alerts.append(_alert("attention", "MADECO §6.5", "Risque froid/fatigue élevé : plongée NoDeco uniquement recommandée (limiter temps et paliers, §6.5)."))
        if has_deco:
            alerts.append(_alert("erreur", "risque", "Le profil demandé impose des paliers alors que le niveau de risque élevé les déconseille : voir le plan ajusté ci-dessous."))
    if risk["level"] == "modere":
        tail = " (voir le plan ajusté ci-dessous)." if mode == "carre" else " : raccourcissez les segments (surtout les plus profonds) pour repasser sous ces limites."
        alerts.append(_alert("attention", "MADECO §6.5", "Conditions modérées : limiter le temps de plongée et la durée des paliers, marge NDL portée à 10 min" + tail))

    # Plongées successives / journée
    successive = is_successive_day(prev_dives) or day_counters["dives_today_done"] > 0
    deco_today_done = day_counters["deco_today_done"]
    si_ref = day_counters["si_since_last_min"]
    if day_counters["consecutive_days"] >= 5:
        alerts.append(_alert("attention", "MADECO §5.2", f"{day_counters['consecutive_days']} jours consécutifs : insérer 1 jour de repos par 5 jours de plongée."))
    if req.get("computer_changed_lt24h", False):
        alerts.append(_alert("erreur", "MADECO §6.2", "Changement d'ordinateur il y a moins de 24 h : attendre 24 h avant de plonger avec le nouvel ordinateur."))
    if successive:
        alerts.append(_alert("info", "MADECO §5.2", "Plongée successive (sur-saturation résiduelle à la mise à l'eau, confirmée par la simulation des plongées précédentes)."))
        if si_ref is not None:
            si_ref = float(si_ref)
            if has_deco:
                if deco_today_done >= 2:
                    alerts.append(_alert("erreur", "MADECO §5.2", "Plongées successives à décompression : maximum 2 par jour."))
                need = 240.0 if req.get("intensive_stage", False) else 180.0
                if si_ref < need:
                    alerts.append(_alert("attention", "MADECO §5.2",
                                         f"Intervalle de surface de {si_ref:g} min < {need:g} min requis avant une plongée successive à décompression" + (" (stage intensif)." if req.get("intensive_stage", False) else ".")))
            else:
                if si_ref < 120.0:
                    alerts.append(_alert("attention", "MADECO §5.2",
                                         f"Intervalle de surface de {si_ref:g} min < 120 min pour une successive NoDeco. Un schéma « double tank » (< 2 h) est accidentogène : NDL > 10 min, profondeur limitée, nitrox si breveté."))
        else:
            alerts.append(_alert("attention", "MADECO §5.2", "Plongées successives déclarées sans intervalle de surface renseigné : compléter pour vérifier les minima (2 h NoDeco / 3-4 h déco)."))
    if day_counters["hours_since_last_yesterday"] is not None:
        h = float(day_counters["hours_since_last_yesterday"])
        if h < 12.0:
            h_txt = ("%.1f" % round(h, 1)).rstrip("0").rstrip(".")
            alerts.append(_alert("attention", "MADECO §5.2", f"Seulement {h_txt} h depuis la dernière plongée de la veille : prévoir 12 h entre la dernière plongée de la veille et la 1re du jour."))
    if req.get("buddy_tts_max") is not None:
        diff = abs(float(req["buddy_tts_max"]) - prelim.tts_mandatory)
        if diff > 5.0:
            alerts.append(_alert("attention", "MADECO §4.2", f"TTS du binôme/palanquée différent de {diff:.1f} min (> 5 min) : décompression jugée incompatible, adapter profondeurs/temps ou composition."))
        else:
            alerts.append(_alert("info", "MADECO §4.2", "TTS compatible avec la palanquée (écart ≤ 5 min)."))

    # Forme du profil
    if mode == "multiniveaux" and segments:
        pts = [float(s[0]) for s in segments]
        for i in range(1, len(pts)):
            if pts[i] > pts[i-1] + 5.0 and max(pts[:i]) - min(pts[:i]) >= 10.0:
                alerts.append(_alert("attention", "MADECO §5.1", "Redescente significative en fin de plongée détectée : atteindre la profondeur max en début de plongée, ne pas redescendre en fin de plongée, éviter les « yoyos »."))
                break
        dirs = [ (pts[i]-pts[i-1]) for i in range(1,len(pts)) if abs(pts[i]-pts[i-1])>3 ]
        changes = sum(1 for a,b in zip(dirs, dirs[1:]) if a*b < 0)
        if changes >= 2:
            alerts.append(_alert("attention", "MADECO §5.1", "Profil en « yoyos » détecté : à éviter (profil multiniveau descendant ou carré)."))

    # Gaz : métriques spécifiques et risques propres à chaque mélange
    gmetrics = gas_metrics(prelim.timeline, p_surface=p_surface)
    # CNS/OTU du jour : plongée courante + précédentes du même jour (sans crédit de récupération)
    cns_day = gmetrics["cns_percent_dive"]
    otu_day = gmetrics["otu_dive"]
    for i in range(len(prev_results) - 1, -1, -1):
        if day_counters.get("calendar"):
            st = chain["starts"][i]
            if st is None or st.date() != plan_start_dt.date():
                continue
        else:
            si_after = prev_computed[i]["si_after_min"] if i < len(prev_computed) else float(prev_dives[i].get("si_after_min", 0.0))
            if si_after >= 720.0:
                break  # intervalle >= 12 h : jour précédent, hors cumul
        pm = gas_metrics(prev_results[i].timeline, p_surface=p_surface)
        cns_day += pm["cns_percent_dive"]
        otu_day += pm["otu_dive"]

    end_m = equivalent_narcotic_depth(depth, gas, p_surface)
    density_max = gmetrics["max_density_g_per_l"]
    pp_bottom = gmetrics["max_pp_o2_bottom_bar"]
    pp_ascent = gmetrics["max_pp_o2_ascent_bar"]

    if gas.fhe > 0.001:
        alerts.append(_alert("attention", "gaz/hélium",
                             f"Mélange à l'hélium ({gas.name} : O2 {gas.fo2*100:.0f} %, He {gas.fhe*100:.0f} %) : hors du domaine MADECO (air/nitrox uniquement, §1.1/§3.2). Calcul ZH-L16C hélium à titre de planification — formation trimix/héliox, procédures et gaz de voyage requis."))
    if gas.fo2 >= 0.99:
        alerts.append(_alert("attention", "gaz/O2", "Oxygène pur en gaz de fond : réservé à la décompression peu profonde. À profondeur, la PpO2 dépasse très vite les limites (voir MOD)."))
    if pp_bottom > 1.6:
        alerts.append(_alert("erreur", "gaz/O2", f"PpO2 au fond {pp_bottom:.2f} bar > 1,6 bar : limite de contingence dépassée (risque convulsif). MOD (1,4 bar) = {mod_depth(gas,1.4,p_surface):.0f} m, MOD (1,6 bar) = {mod_depth(gas,1.6,p_surface):.0f} m."))
    elif pp_bottom > 1.4:
        alerts.append(_alert("attention", "gaz/O2", f"PpO2 au fond {pp_bottom:.2f} bar > 1,4 bar (limite usuelle de travail en plongée de loisir). MOD (1,4 bar) = {max(0.0,mod_depth(gas,1.4,p_surface)):.0f} m."))
    if deco_gas is not None and prelim.ascent.deco_gas_used:
        pp_deco_max = 0.0
        for _leg in prelim.timeline:
            if abs(_leg.gas.fo2 - deco_gas.fo2) < 1e-9 and abs(_leg.gas.fhe - deco_gas.fhe) < 1e-9:
                pp_deco_max = max(pp_deco_max, pp_o2(max(_leg.depth_start, _leg.depth_end), _leg.gas, p_surface))
        if pp_deco_max > deco_pp_limit + 0.1:
            alerts.append(_alert("attention", "gaz/déco", f"PpO2 respirée sur le gaz de déco {pp_deco_max:.2f} bar > limite de bascule {deco_pp_limit:g} bar (bascule trop profonde ou arrondi de simulation)."))
    if gas.fhe > 0.001 and deco_gas is None and has_deco:
        alerts.append(_alert("info", "gaz/déco", "Mélange à l'hélium sans gaz de décompression : décompression sur gaz de fond très longue (gradient d'off-gassing faible en fin de remontée). Envisagez un nitrox/oxygène de déco avec bascule à la profondeur autorisée."))
    if cns_day > 100:
        alerts.append(_alert("erreur", "gaz/O2 CNS", f"Horloge CNS estimée du jour ≈ {cns_day:.0f} % > 100 % (plongée courante {gmetrics['cns_percent_dive']:.0f} %, sans crédit de récupération en surface). Réduisez PpO2/durée ou rallongez l'intervalle."))
    elif cns_day > 80:
        alerts.append(_alert("attention", "gaz/O2 CNS", f"Horloge CNS estimée du jour ≈ {cns_day:.0f} % (seuil de prudence 80 %) : surveillez cumul et intervalles de surface."))
    if otu_day > 615:
        alerts.append(_alert("attention", "gaz/O2 OTU", f"OTU cumulés du jour ≈ {otu_day:.0f} > 615 : repère de toxicité pulmonaire pour une exposition continue — envisagez repos oxygène / réduire l'exposition."))
    if end_m > 40:
        alerts.append(_alert("attention", "gaz/narcose", f"Profondeur équivalente narcotique (END) ≈ {end_m:.0f} m > 40 m : narcose marquée attendue (tâches complexes dégradées)."))
    elif end_m > 30:
        alerts.append(_alert("info", "gaz/narcose", f"END ≈ {end_m:.0f} m : narcose présente — simplification du plan et buddy vigilant conseillés."))
    if density_max > 6.0:
        alerts.append(_alert("attention", "gaz/densité", f"Densité du gaz au fond ≈ {density_max:.1f} g/L > 6 g/L : effort respiratoire accru, risque de rétention de CO2 (maux de tête, essoufflement). Réduire la profondeur ou passer à un mélange moins dense (hélium)."))
    if gas.fo2 < 0.21:
        pp_surf = gas.fo2 * p_surface
        d_min = min_depth_for_ppo2(gas, 0.21, p_surface)
        if pp_surf < 0.16:
            alerts.append(_alert("erreur", "gaz/hypoxie", f"Gaz hypoxique en surface (PpO2 {pp_surf:.2f} bar < 0,16) : ne jamais le respirer en surface/peu profond. Respirable (PpO2 ≥ 0,21) seulement à partir de ≈ {d_min:.0f} m — gaz de voyage indispensable."))
        elif pp_surf < 0.19:
            alerts.append(_alert("attention", "gaz/hypoxie", f"PpO2 en surface ≈ {pp_surf:.2f} bar : gaz pauvre en O2, à éviter en surface. PpO2 ≥ 0,21 bar seulement vers {d_min:.0f} m."))
    if gas.fhe >= 0.25:
        alerts.append(_alert("info", "gaz/hélium", "Hélium : conduction thermique élevée (sensation de froid accrue, intégrée au score froid), voix déformée (communications à prévoir), risque HPNS aux très grandes profondeurs et coût/logistique."))
    if deco_gas is not None:
        if deco_gas.fhe > 0.001:
            alerts.append(_alert("attention", "gaz/déco", f"Gaz de déco contenant de l'hélium ({deco_gas.name}) : déconseillé en décompression (ralentit l'off-gassing, risque de diffusion isobare contre-). Choisissez un nitrox/oxygène sans hélium."))
        if deco_gas.fo2 <= gas.fo2 and deco_gas.fhe == 0:
            alerts.append(_alert("info", "gaz/déco", f"Le gaz de déco {deco_gas.name} n'est pas plus oxygéné que le gaz de fond ({gas.name}) : bascule sans bénéfice de décompression attendu."))
        if prelim.ascent.deco_gas_used:
            alerts.append(_alert("info", "gaz/déco", f"Bascule vers {deco_gas.name} à ≈ {prelim.ascent.gas_switch_depth:.0f} m (PpO2 ≤ {deco_pp_limit:g} bar). Ne jamais respirer ce gaz plus profond."))
        else:
            alerts.append(_alert("info", "gaz/déco", f"Gaz de déco {deco_gas.name} non utilisé sur ce profil (bascule théorique à ≈ {max(0.0,(deco_pp_limit/deco_gas.fo2-p_surface)/0.1):.0f} m non atteinte pendant les paliers)."))
    rmv = float(req.get("rmv_l_min", 15.0))
    tank_l = float(req.get("tank_litres", 12.0))
    tank_start = float(req.get("tank_start_bar", 200.0))
    consumed = gas_consumed_litres(prelim.timeline, rmv, p_surface)
    pressure_drop = consumed / tank_l if tank_l > 0 else float("inf")
    end_bar = tank_start - pressure_drop
    reserve_bar = float(req.get("reserve_bar", 50.0))
    if end_bar < reserve_bar:
        usable_l = max(0.0, (tank_start - reserve_bar) * tank_l)
        deficit = consumed - usable_l
        alerts.append(_alert("attention", "autonomie",
                             f"Autonomie estimée insuffisante : besoin ≈ {consumed:.0f} L surface pour {deficit:.0f} L de trop par rapport au disponible jusqu'à la réserve de {reserve_bar:g} bar "
                             f"({usable_l:.0f} L ; RMV={rmv:g} L/min, bouteille {tank_l:g} L à {tank_start:g} bar). Le TTS max et la réserve d'air doivent être compatibles (MADECO §4.3.2)."))
    if has_deco and float(req.get("water_temp_c", 15.0)) < 12.0:
        alerts.append(_alert("attention", "MADECO §6.5", "Paliers en eau froide : vérifier que la durée totale est acceptable avec la protection portée ; prévoir un bout/abri pour les paliers si possible."))

    # --- Plan ajusté (carré uniquement) ---
    suggested = None
    if mode == "carre" and depth > 0:
        depth_rec = depth
        if policy["depth_cap_m"] > 0:
            depth_rec = min(depth_rec, policy["depth_cap_m"])
        depth_rec = min(depth_rec, depth - policy["depth_reduction_m"]) if policy["depth_reduction_m"] > 0 else depth_rec
        mod_cap = None
        if gas.fo2 > 0.21:
            mod_cap = math.floor(max(0.0, mod_depth(gas, 1.4, p_surface)))
            depth_rec = min(depth_rec, float(mod_cap))
        depth_rec = max(0.0, depth_rec)

        def limit_bottom_at(d):
            if not policy["deco_allowed"]:
                return max_bottom_with_ndl_margin(d, tissues0, policy["ndl_margin"], gf_low, gf_high,
                                                  gas=gas, descent_rate=descent_rate, ascent_rate=ascent_rate,
                                                  slow_last_3=slow_last_3, p_surface=p_surface)
            if prelim.tts_mandatory > policy["tts_cap"] + 1e-9 and d == depth:
                return max_bottom_for_tts(d, tissues0, policy["tts_cap"], gf_low, gf_high, gas=gas,
                                          descent_rate=descent_rate, ascent_rate=ascent_rate,
                                          slow_last_3=slow_last_3, p_surface=p_surface, deco_gas=deco_gas, deco_pp_limit=deco_pp_limit)
            if not has_deco and ndl_at_end is not None and ndl_at_end < policy["ndl_margin"]:
                return max_bottom_with_ndl_margin(d, tissues0, policy["ndl_margin"], gf_low, gf_high,
                                                  gas=gas, descent_rate=descent_rate, ascent_rate=ascent_rate,
                                                  slow_last_3=slow_last_3, p_surface=p_surface)
            # À la profondeur réduite, appliquer au moins le critère TTS du niveau
            if d != depth and policy["tts_cap"] > 0:
                return max_bottom_for_tts(d, tissues0, policy["tts_cap"], gf_low, gf_high, gas=gas,
                                          descent_rate=descent_rate, ascent_rate=ascent_rate,
                                          slow_last_3=slow_last_3, p_surface=p_surface, deco_gas=deco_gas, deco_pp_limit=deco_pp_limit)
            return bottom

        if not policy["cancel"]:
            bottom_rec = bottom
            if depth_rec != depth or not policy["deco_allowed"] or prelim.tts_mandatory > policy["tts_cap"] + 1e-9 \
               or (not has_deco and ndl_at_end is not None and ndl_at_end < policy["ndl_margin"]):
                lim = limit_bottom_at(depth_rec)
                bottom_rec = min(bottom, math.floor(lim)) if lim != float("inf") else bottom
                bottom_rec = max(0, int(bottom_rec))
            if depth_rec != depth or bottom_rec != int(bottom):
                r_rec = run_at(depth_rec, float(bottom_rec)) if depth_rec > 0 else None
                suggested = {
                    "depth": depth_rec, "bottom_min": bottom_rec,
                    "reason": ("Risque " + risk["level_label"].lower() + " (score " + str(risk["score"]) +
                               ") : " + ("plongée NoDeco, marge NDL " + f"{policy['ndl_margin']:g} min" if not policy["deco_allowed"]
                                          else f"TTS max {policy['tts_cap']:g} min, marge NDL {policy['ndl_margin']:g} min") +
                               f", profondeur conseillée ≤ {depth_rec:g} m" +
                               (f" (plafonnée à la MOD 1,4 bar du gaz : {mod_cap:.0f} m)" if mod_cap is not None and mod_cap < depth else "") + "."),
                    "result": _serialize_dive(r_rec) if r_rec else None,
                }

    # Vol / altitude
    is_deco_or_succ = bool(has_deco or successive or deco_today_done > 0)
    flight_hours = 24.0 if is_deco_or_succ else 12.0
    planned_exit_dt = (plan_start_dt + timedelta(minutes=prelim.total_runtime)) if plan_start_dt else None
    flight_ready_dt = (planned_exit_dt + timedelta(hours=flight_hours)) if planned_exit_dt else None

    sat0 = saturated_tissues(p_surface)
    residual_excess = max((n + h) - (sn + sh) for (n, h), (sn, sh) in zip(tissues0, sat0)) if prev_dives else 0.0

    def _gas_dict(g):
        if g is None:
            return None
        return {"name": g.name, "fo2_percent": round(g.fo2 * 100, 1),
                "fhe_percent": round(g.fhe * 100, 1), "fn2_percent": round(g.fn2 * 100, 1)}

    gas_risks = _gas_risk_panel(gas, deco_gas, deco_pp_limit, gmetrics, cns_day, otu_day,
                                end_m, density_max, prelim, p_surface)

    out = {
        "mode": mode,
        "requested": {"depth": depth, "bottom_min": bottom, "fo2": fo2, "fhe": gas.fhe,
                      "gas": _gas_dict(gas), "gf_low": gf_low, "gf_high": gf_high,
                      "segments": segments if mode == "multiniveaux" else None},
        "result": _serialize_dive(prelim),
        "ndl_remaining_at_end_min": (round(ndl_at_end, 1) if ndl_at_end is not None and math.isfinite(ndl_at_end) else None),
        "ndl_max_bottom_min_at_depth": (round(ndl_max_bottom, 1) if ndl_max_bottom is not None and math.isfinite(ndl_max_bottom) else None),
        "risk": {k: risk[k] for k in ("score", "level", "level_label", "fatigue_pts", "cold_pts", "effort_pts", "context_pts", "breakdown", "red_flags")},
        "policy": policy,
        "day_counters": day_counters,
        "suggested": suggested,
        "is_deco": has_deco, "is_successive": successive,
        "flight_delay_hours": flight_hours,
        "flight_ready_datetime": _fmt_local_dt(flight_ready_dt),
        "planned_exit_datetime": _fmt_local_dt(planned_exit_dt),
        "prev_computed": prev_computed,
        "prev_results": [{"depth": r.max_depth, "bottom_min": r.bottom_time_at_max} for r in prev_results],
        "residual_max_excess_bar": round(residual_excess, 3),
        "initial_tissues_bar": [[round(n, 3), round(h, 3)] for n, h in tissues0],
        "gas": {"consumed_litres_surface": round(consumed, 0), "estimated_end_bar": round(end_bar, 0),
                "tank_litres": tank_l, "tank_start_bar": tank_start, "rmv_l_min": rmv, "reserve_bar": reserve_bar,
                "bottom_gas": _gas_dict(gas), "deco_gas": _gas_dict(deco_gas),
                "deco_pp_limit_bar": deco_pp_limit,
                "deco_gas_used": bool(prelim.ascent.deco_gas_used),
                "gas_switch_depth_m": (round(prelim.ascent.gas_switch_depth, 1)
                                       if prelim.ascent.gas_switch_depth is not None else None),
                "pp_o2_at_max_depth": round(pp_o2(depth, gas, p_surface), 2),
                "mod_14_bar_m": round(mod_depth(gas, 1.4, p_surface), 0),
                "mod_16_bar_m": round(mod_depth(gas, 1.6, p_surface), 0),
                "end_m": round(end_m, 0),
                "density_at_max_depth_g_per_l": round(gas_density(depth, gas, p_surface), 1),
                "metrics": gmetrics,
                "cns_percent_day_estimate": round(cns_day, 1),
                "otu_day_estimate": round(otu_day, 0),
                "risks": gas_risks},
        "alerts": alerts,
        "tissues_at_start_bar": [[round(n, 3), round(h, 3)] for n, h in tissues0],
    }
    return out


def _serialize_dive(r):
    if r is None:
        return None
    return {
        "max_depth": r.max_depth, "bottom_time_at_max_min": round(r.bottom_time_at_max, 1),
        "runtime_before_ascent_min": round(r.runtime_before_ascent, 1),
        "total_runtime_min": round(r.total_runtime, 1),
        "tts_mandatory_min": round(r.tts_mandatory, 1),
        "ceiling_at_bottom_end_m": round(r.ceiling_at_bottom_end, 1),
        "leading_compartment": r.leading_compartment,
        "stops_mandatory": [(d, round(m, 1)) for d, m in r.ascent.stops],
        "stops_display": [(d, round(m, 1)) for d, m in r.ascent.stops_display],
        "safety_stop_min": r.ascent.safety_minutes,
        "extended_last_stop_min": r.ascent.extended_minutes,
        "deco_gas_used": bool(getattr(r.ascent, "deco_gas_used", False)),
        "gas_switch_depth_m": (round(r.ascent.gas_switch_depth, 1)
                               if getattr(r.ascent, "gas_switch_depth", None) is not None else None),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _parse_prev(s):
    """Plongées précédentes séparées par des virgules.

    Carré (historique) : prof:fond:SImin[:O2%[:He%]]
    Multiniveaux        : profxminutes+profxminutes@SImin[;O2%[:He%]]
    Exemple veille      : 6x10+35x10+6x130@960
    """
    out = []
    if not s:
        return out
    for part in s.split(","):
        part = part.strip()
        if not part:
            continue
        start_dt = None
        if "|" in part:
            start_dt, part = [x.strip() for x in part.split("|", 1)]
        if "x" in part or "+" in part:
            bits = [b.strip() for b in part.split(";")]
            gas_bits = bits[1].split(":") if len(bits) > 1 else []
            fo2p = float(gas_bits[0]) / 100.0 if gas_bits else 0.21
            fhep = float(gas_bits[1]) / 100.0 if len(gas_bits) > 1 else 0.0
            nm = f"O2={fo2p*100:.0f}%" + (f"/He={fhep*100:.0f}%" if fhep else "")
            seg_part, _, si_part = bits[0].partition("@")
            segments = []
            for seg in seg_part.split("+"):
                dpth, _, mins = seg.partition("x")
                segments.append([float(dpth), float(mins)])
            out.append({"segments": segments,
                        "si_after_min": float(si_part) if si_part else 0.0,
                        "start_datetime": start_dt,
                        "gas": {"name": nm, "fo2": fo2p, "fhe": fhep}})
            continue
        bits = [b.strip() for b in part.split(":")]
        # depth:bottom[:si_after_min[:fo2_percent[:fhe_percent]]]
        fo2p = float(bits[3]) / 100.0 if len(bits) > 3 else 0.21
        fhep = float(bits[4]) / 100.0 if len(bits) > 4 else 0.0
        nm = f"O2={fo2p*100:.0f}%" + (f"/He={fhep*100:.0f}%" if fhep else "")
        d = {"depth": float(bits[0]), "bottom_min": float(bits[1]),
             "si_after_min": float(bits[2]) if len(bits) > 2 else 0.0,
             "start_datetime": start_dt,
             "gas": {"name": nm, "fo2": fo2p, "fhe": fhep}}
        out.append(d)
    return out


def _parse_segments(s):
    out = []
    if not s:
        return out
    for part in s.split(","):
        d, m = part.split(":")
        out.append([float(d), float(m)])
    return out


def format_report(p: dict) -> str:
    req, res = p["requested"], p["result"]
    _bg = req.get("gas") or {}
    gas_name = _bg.get("name") or "Air"
    if _bg:
        gas_name += f" (O2 {_bg.get('fo2_percent', 21):g} %"
        gas_name += f", He {_bg.get('fhe_percent', 0):g} %)" if _bg.get("fhe_percent") else ")"
    _dg = p["gas"].get("deco_gas")
    if _dg:
        gas_name += f" + déco {_dg.get('name')}"
    lines = []
    lines.append("=" * 72)
    lines.append("PLANIFICATEUR DE PLONGÉE — Bühlmann ZH-L16C (MADECO LIFRAS 2025)")
    lines.append("=" * 72)
    if req["segments"]:
        lines.append("Profil multiniveaux : " + ", ".join(f"{d:g} m/{m:g} min" for d, m in req["segments"]))
    else:
        lines.append(f"Profil carré : {req['depth']:g} m, temps de fond {req['bottom_min']:g} min (hors descente), {gas_name}")
    lines.append(f"GF {req['gf_low']:g}/{req['gf_high']:g} | Pression estimée fin : {max(0.0, p['gas']['estimated_end_bar']):.0f} bar "
                 f"(conso. ≈ {p['gas']['consumed_litres_surface']:.0f} L surface)")
    if p["prev_results"]:
        lines.append(f"Plongées précédentes simulées : {len(p['prev_results'])} "
                     f"(Sursaturation N2 résiduelle max au départ : +{p['residual_max_excess_bar']:.2f} bar au-dessus de l'équilibre surface)")
        lines.append("Tissus au départ (PN2 bar, compartiments 1→16) : " +
                     ", ".join(f"{x[0]:.3f}" for x in p["tissues_at_start_bar"]))
    lines.append("-" * 72)
    lines.append(f"Temps total sous l'eau      : {res['total_runtime_min']:.1f} min")
    lines.append(f"TTS (remontée + paliers obligatoires) : {res['tts_mandatory_min']:.1f} min")
    if p["ndl_max_bottom_min_at_depth"] is not None:
        lines.append(f"NDL au fond de {req['depth']:g} m     : temps de fond max sans palier = {p['ndl_max_bottom_min_at_depth']:.1f} min (hors descente) ; "
                     f"NDL restante en fin de fond = {p['ndl_remaining_at_end_min']} min")
    if res["stops_mandatory"]:
        lines.append("Paliers obligatoires (profondeur × durée) :")
        for d, m in res["stops_mandatory"]:
            lines.append(f"   {d:g} m × {m:g} min")
        if res["extended_last_stop_min"]:
            lines.append(f"   (le dernier palier sera prolongé de {res['extended_last_stop_min']:g} min — MADECO §5.1)")
            lines.append("Paliers à effectuer (avec prolongement) : " +
                         ", ".join(f"{d:g} m × {m:g} min" for d, m in res["stops_display"]))
    elif res["safety_stop_min"]:
        lines.append(f"SANS PALIER OBLIGATOIRE — palier de sécurité {res['safety_stop_min']:g} min à 5 m recommandé (MADECO §4.1.4/§5.1).")
    else:
        lines.append("SANS PALIER OBLIGATOIRE (palier de sécurité désactivé).")
    lines.append(f"Plafond en fin de fond : {res['ceiling_at_bottom_end_m']:.1f} m (compartiment {res['leading_compartment']})")
    lines.append("-" * 72)
    gm = p["gas"]["metrics"]
    lines.append(f"GAZ ({gas_name}) : PpO2 fond {gm['max_pp_o2_bottom_bar']:.2f} bar (MOD 1,4 = {p['gas']['mod_14_bar_m']:.0f} m) · "
                 f"CNS plongée {gm['cns_percent_dive']:.0f} % / jour ≈ {p['gas']['cns_percent_day_estimate']:.0f} % · OTU jour ≈ {p['gas']['otu_day_estimate']:.0f} · "
                 f"END ≈ {p['gas']['end_m']:.0f} m · densité fond ≈ {p['gas']['density_at_max_depth_g_per_l']:.1f} g/L")
    for rsk in p["gas"].get("risks", []):
        lines.append(f"   [{rsk['level']}] {rsk['title']} : {rsk['detail']}")
    lines.append("-" * 72)
    rk = p["risk"]
    lines.append(f"RISQUE FROID/FATIGUE : {rk['level_label']} (score heuristique {rk['score']}/100 — "
                 f"fatigue {rk['fatigue_pts']}, froid {rk['cold_pts']}, effort {rk['effort_pts']}, contexte {rk['context_pts']})")
    for b in rk["breakdown"]:
        if b["points"]:
            lines.append(f"   +{b['points']:g}  {b['label']}")
    for f in rk["red_flags"]:
        lines.append(f"   ⚑ {f}")
    pol = p["policy"]
    lines.append(f"Politique appliquée : TTS max {pol['tts_cap']:g} min | marge NDL {pol['ndl_margin']:g} min | "
                 f"déco {'autorisée' if pol['deco_allowed'] else 'DÉCONSEILLÉE'} | profondeur conseillée ≤ {pol['depth_cap_m']:g} m"
                 + (f" (réduction {pol['depth_reduction_m']:g} m)" if pol["depth_reduction_m"] else ""))
    if p["suggested"]:
        s = p["suggested"]
        lines.append("-" * 72)
        lines.append(f"PLAN AJUSTÉ CONSEILLÉ : {s['depth']:g} m, temps de fond {s['bottom_min']:g} min")
        lines.append(f"   Motif : {s['reason']}")
        if s["result"]:
            sr = s["result"]
            lines.append(f"   Runtime {sr['total_runtime_min']:.1f} min | TTS {sr['tts_mandatory_min']:.1f} min | paliers : "
                         + (", ".join(f"{d:g} m × {m:g} min" for d, m in sr["stops_display"]) or "aucun (NoDeco)"))
    lines.append("-" * 72)
    lines.append("ALERTES LIFRAS / MADECO :")
    if not p["alerts"]:
        lines.append("   Aucune.")
    for a in p["alerts"]:
        lines.append(f"   [{a['severity']}] ({a['ref']}) {a['message']}")
    _fr = p.get("flight_ready_datetime")
    _fr_txt = ""
    if _fr:
        _fr_txt = f" (à partir du {_fr[8:10]}/{_fr[5:7]}/{_fr[0:4]} {_fr[11:16]})"
    lines.append(f"Vol/altitude : attendre {p['flight_delay_hours']:g} h après la sortie{_fr_txt} (MADECO §6.6).")
    lines.append("Hypothèses : descente 18 m/min, remontée 10 m/min (derniers 3 m ralentis si activé), paliers par 3 m / minutes entières ;")
    lines.append("gaz de fond pendant les paliers sauf bascule déco indiquée. Vérifier avec l'ordinateur du binôme (compatibilité TTS ±5 min, §4.2).")
    lines.append("⚠ Outil de planification uniquement : en plongée, suivre son ordinateur et sa formation.")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Planificateur de plongée ZH-L16C / MADECO LIFRAS")
    ap.add_argument("--depth", type=float, default=30.0)
    ap.add_argument("--bottom", type=float, default=40.0, help="temps de fond (min, hors descente)")
    ap.add_argument("--multilevel", type=str, default="", help='ex. "40:10,30:15,20:15"')
    ap.add_argument("--gas", type=str, default="air",
                    help="gaz de fond (catalogue) : " + ", ".join(GAS_CATALOG))
    ap.add_argument("--fo2", type=float, default=None, help="fraction O2 personnalisée (0-1), prioritaire sur --gas")
    ap.add_argument("--fhe", type=float, default=0.0, help="fraction He personnalisée (0-1)")
    ap.add_argument("--deco-gas", type=str, default="none",
                    help="gaz de décompression : none, air, ean36, ean50, ean80, oxygen")
    ap.add_argument("--deco-pp-limit", type=float, default=1.6, help="PpO2 max du gaz de déco (défaut 1,6 bar)")
    ap.add_argument("--gf-low", type=float, default=85.0)
    ap.add_argument("--gf-high", type=float, default=85.0)
    ap.add_argument("--descent-rate", type=float, default=18.0)
    ap.add_argument("--ascent-rate", type=float, default=10.0)
    ap.add_argument("--no-slow-last3", action="store_true")
    ap.add_argument("--no-safety-stop", action="store_true")
    ap.add_argument("--prev", type=str, default="", help='précédentes "prof:fond:SI[:O2pc[:Hepc]]" ou multiniveaux "6x10+35x10+6x130@SI[;O2pc[:Hepc]]", séparées par des virgules ; préfixe horaire optionnel "2027-01-04T13:00|..."')
    ap.add_argument("--water-temp", type=float, default=12.0)
    ap.add_argument("--suit", choices=list(SUITS), default="etanche")
    ap.add_argument("--cold-previous", action="store_true")
    ap.add_argument("--cold-severe-previous", action="store_true")
    ap.add_argument("--sleep", type=float, default=7.5)
    ap.add_argument("--fatigue", type=float, default=3.0)
    ap.add_argument("--stress", type=float, default=2.0)
    ap.add_argument("--not-hydrated", action="store_true")
    ap.add_argument("--unwell", action="store_true")
    ap.add_argument("--effort", choices=list(EFFORTS), default="modere")
    ap.add_argument("--dives-today", type=int, default=0)
    ap.add_argument("--deco-today", type=int, default=0)
    ap.add_argument("--consecutive-days", type=int, default=1)
    ap.add_argument("--intensive-stage", action="store_true")
    ap.add_argument("--computer-changed", action="store_true")
    ap.add_argument("--hours-since-yesterday", type=float, default=None)
    ap.add_argument("--buddy-tts", type=float, default=None)
    ap.add_argument("--si-since-last", type=float, default=None)
    ap.add_argument("--plan-datetime", type=str, default=None, help='date/heure planifiée ISO locale, ex. "2027-01-07T09:00"')
    ap.add_argument("--tank-litres", type=float, default=12.0)
    ap.add_argument("--tank-start-bar", type=float, default=200.0)
    ap.add_argument("--rmv", type=float, default=15.0)
    ap.add_argument("--reserve-bar", type=float, default=50.0)
    ap.add_argument("--tts-cap", type=float, default=25.0)
    ap.add_argument("--ndl-margin", type=float, default=5.0)
    ap.add_argument("--table", action="store_true", help="table NDL par profondeur (état initial inclus)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    segments = _parse_segments(a.multilevel)
    if a.fo2 is not None:
        bottom_gas = GasMix("Personnalisé", a.fo2, a.fhe)
    else:
        bottom_gas = coerce_gas(a.gas)
        if a.fhe:
            bottom_gas = GasMix(bottom_gas.name + "+He", bottom_gas.fo2, a.fhe)
    deco_gas = None if a.deco_gas.strip().lower() == "none" else coerce_gas(a.deco_gas)
    req = {
        "mode": "multiniveaux" if segments else "carre",
        "segments": segments, "depth": a.depth, "bottom_min": a.bottom,
        "gas": bottom_gas, "deco_gas": deco_gas, "deco_pp_limit": a.deco_pp_limit,
        "gf_low": a.gf_low, "gf_high": a.gf_high,
        "ascent_rate": a.ascent_rate, "descent_rate": a.descent_rate,
        "slow_last_3": not a.no_slow_last3, "safety_stop": not a.no_safety_stop,
        "prev_dives": _parse_prev(a.prev),
        "water_temp_c": a.water_temp, "suit": a.suit, "cold_previous": a.cold_previous,
        "cold_severe_previous": a.cold_severe_previous, "sleep_hours": a.sleep,
        "fatigue": a.fatigue, "stress": a.stress, "hydration_ok": not a.not_hydrated,
        "unwell": a.unwell, "effort": a.effort, "dives_today_done": a.dives_today,
        "deco_today_done": a.deco_today, "consecutive_days": a.consecutive_days,
        "intensive_stage": a.intensive_stage, "computer_changed_lt24h": a.computer_changed,
        "hours_since_last_yesterday": a.hours_since_yesterday, "buddy_tts_max": a.buddy_tts,
        "si_since_last_min": a.si_since_last, "plan_datetime": a.plan_datetime, "rmv_l_min": a.rmv, "tank_litres": a.tank_litres,
        "tank_start_bar": a.tank_start_bar, "reserve_bar": a.reserve_bar,
        "tts_cap_base": a.tts_cap, "ndl_margin_base": a.ndl_margin,
    }
    p = plan(req)
    if a.json:
        print(json.dumps(p, ensure_ascii=False, indent=1))
        return 0
    print(format_report(p))
    if a.table:
        tissues0, _, _ = build_initial_tissues(req["prev_dives"], a.gf_low, a.gf_high,
                                               a.ascent_rate, a.descent_rate, not a.no_slow_last3)
        print("\nTABLE NDL (temps de fond max hors descente, état résiduel inclus) :")
        print(" prof(m)   " + "  ".join(f"{d:>5}m" for d in (10, 15, 20, 25, 30, 35, 40)))
        vals = []
        for d in (10, 15, 20, 25, 30, 35, 40):
            v = max_bottom_no_deco(d, tissues0, a.gf_low, a.gf_high, gas=bottom_gas, descent_rate=a.descent_rate)
            vals.append(f"{v:5.0f}" if math.isfinite(v) else "  >99")
        print(" fond max  " + "   ".join(vals) + "   min")
    return 0


if __name__ == "__main__":
    sys.exit(main())
