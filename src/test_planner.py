"""Tests du moteur ZH-L16C et de la couche MADECO.

Lancement : python -m unittest test_planner -v
"""
import math
import unittest

from buhlmann import (AIR, EAN32, EAN36, EAN50, TX12_70, TX18_45,
                      cns_rate_per_min, ceiling_depth, equivalent_narcotic_depth,
                      gas_density, make_gas, max_bottom_for_tts, max_bottom_no_deco,
                      multilevel_legs, saturated_tissues, simulate_dive,
                      simulate_square, square_legs,
                      apply_legs, surface_interval)
from planner import _parse_prev, build_initial_tissues, evaluate_risk, plan


class TestReferenceVector(unittest.TestCase):
    def test_published_reference_dive(self):
        # Référence publiée (Baker/Bühlmann via Unladen) :
        # descente 18 m/min à 40 m, 20 min depuis la surface, GF 100/100, air.
        # Tension compartiment 2 = 3,2949 bar ; plafond = 4,8 m (comp. 2).
        t0 = saturated_tissues()
        legs = square_legs(40.0, 20.0 - 40.0 / 18.0)
        tiss = apply_legs(t0, legs)
        self.assertAlmostEqual(tiss[1][0], 3.2949, places=3)
        self.assertAlmostEqual(tiss[1][1], 0.0, places=9)
        ceil, lead = ceiling_depth(tiss, 100, 100)
        self.assertAlmostEqual(ceil, 4.8, places=1)
        self.assertEqual(lead + 1, 2)


class TestMonotonicity(unittest.TestCase):
    def setUp(self):
        self.t0 = saturated_tissues()

    def test_ndl_decreases_with_depth(self):
        prev = math.inf
        for d in (10, 20, 30, 40, 50):
            v = max_bottom_no_deco(d, self.t0, 85, 85)
            self.assertLess(v, prev)
            prev = v

    def test_gf85_more_conservative_than_gf100(self):
        self.assertLess(max_bottom_no_deco(30, self.t0, 85, 85),
                        max_bottom_no_deco(30, self.t0, 100, 100))
        r100 = simulate_square(40, 20, self.t0, gf_low=100, gf_high=100, safety_stop=False)
        r85 = simulate_square(40, 20, self.t0, gf_low=85, gf_high=85, safety_stop=False)
        self.assertGreater(r85.tts_mandatory, r100.tts_mandatory)

    def test_nitrox_increases_ndl(self):
        self.assertGreater(max_bottom_no_deco(30, self.t0, 85, 85, gas=EAN32),
                           max_bottom_no_deco(30, self.t0, 85, 85, gas=AIR))

    def test_deco_increases_with_bottom_time(self):
        tts = []
        for b in (10, 20, 30, 40):
            r = simulate_square(35, b, self.t0, gf_low=85, gf_high=85, safety_stop=False)
            tts.append(r.tts_mandatory)
        self.assertEqual(tts, sorted(tts))

    def test_no_deco_has_safety_stop_and_no_stops(self):
        r = simulate_square(15, 20, self.t0, gf_low=85, gf_high=85, safety_stop=True)
        self.assertEqual(r.ascent.stops, [])
        self.assertEqual(r.ascent.safety_minutes, 5.0)

    def test_deco_extends_last_stop_in_display_only(self):
        r = simulate_square(40, 25, self.t0, gf_low=85, gf_high=85,
                            safety_stop=True, extend_last_stop_min=5.0)
        mand = dict(r.ascent.stops)
        disp = dict(r.ascent.stops_display)
        last = list(mand.keys())[-1]
        self.assertEqual(disp[last], mand[last] + 5.0)
        for d in mand:
            if d != last:
                self.assertEqual(disp[d], mand[d])

    def test_max_bottom_for_tts(self):
        v = max_bottom_for_tts(40, self.t0, 25.0, gf_low=85, gf_high=85)
        r = simulate_square(40, math.floor(v), self.t0, gf_low=85, gf_high=85, safety_stop=False)
        self.assertLessEqual(r.tts_mandatory, 25.0)
        r2 = simulate_square(40, math.floor(v) + 3, self.t0, gf_low=85, gf_high=85, safety_stop=False)
        self.assertGreater(r2.tts_mandatory, 25.0)


class TestRepetitive(unittest.TestCase):
    def test_residual_reduces_shallow_ndl(self):
        t0 = saturated_tissues()
        r1 = simulate_square(40, 20, t0, gf_low=85, gf_high=85, extend_last_stop_min=5.0)
        t1 = surface_interval(r1.ascent.end_tissues, 60)
        # Effet net surtout aux profondeurs moyennes/faibles et sur les paliers
        self.assertLess(max_bottom_no_deco(12, t1, 85, 85), max_bottom_no_deco(12, t0, 85, 85))
        tissues_chain, last_si, results = build_initial_tissues(
            [{"depth": 40, "bottom_min": 20, "si_after_min": 60}])
        self.assertEqual(last_si, 60.0)
        self.assertEqual(len(results), 1)
        for a, b in zip(tissues_chain, t1):
            self.assertAlmostEqual(a, b, places=9)

    def test_multilevel_previous_dive_matches_direct_simulation(self):
        segs = [[6, 10], [35, 10], [6, 130]]
        tissues_chain, last_si, results = build_initial_tissues(
            [{"segments": segs, "si_after_min": 960}])
        legs = multilevel_legs(segs, AIR)
        r = simulate_dive(legs, saturated_tissues(), gas=AIR, gf_low=85, gf_high=85,
                          safety_stop=True, extend_last_stop_min=5.0)
        expected = surface_interval(r.ascent.end_tissues, 960, AIR)
        self.assertEqual(last_si, 960.0)
        self.assertEqual(len(results), 1)
        self.assertAlmostEqual(results[0].max_depth, 35.0)
        for a, b in zip(tissues_chain, expected):
            self.assertAlmostEqual(a[0], b[0], places=9)
            self.assertAlmostEqual(a[1], b[1], places=9)

    def test_next_day_plan_with_multilevel_previous(self):
        p = plan({"depth": 30, "bottom_min": 30,
                  "prev_dives": [{"segments": [[6, 10], [35, 10], [6, 130]], "si_after_min": 960}]})
        self.assertEqual(p["result"]["stops_mandatory"], [(6.0, 3.0), (3.0, 12.0)])
        self.assertAlmostEqual(p["ndl_max_bottom_min_at_depth"], 11.4, places=0)
        self.assertFalse(p["is_successive"])  # SI >= 12 h : nouveau jour

    def test_parse_prev_cli_square_and_multilevel(self):
        parsed = _parse_prev("40:20:90,6x10+35x10+6x130@960;32")
        self.assertEqual(parsed[0]["depth"], 40.0)
        self.assertEqual(parsed[1]["segments"], [[6.0, 10.0], [35.0, 10.0], [6.0, 130.0]])
        self.assertEqual(parsed[1]["si_after_min"], 960.0)
        self.assertAlmostEqual(parsed[1]["gas"]["fo2"], 0.32)

    def test_day_counters_derived_from_chain(self):
        # Chaîne de 3 plongées profondes à 120 min d'intervalle, compteurs manuels à 0 :
        # les compteurs effectifs doivent venir de la chaîne.
        p = plan({"depth": 30, "bottom_min": 20,
                  "prev_dives": [
                      {"segments": [[6, 10], [60, 70]], "si_after_min": 120},
                      {"depth": 59, "bottom_min": 30, "si_after_min": 120},
                      {"depth": 56, "bottom_min": 33, "si_after_min": 120}],
                  "dives_today_done": 0, "deco_today_done": 0,
                  "consecutive_days": 3, "hours_since_last_yesterday": 3,
                  "si_since_last_min": 1})
        dc = p["day_counters"]
        self.assertEqual(dc["dives_today_done"], 3)
        self.assertEqual(dc["deco_today_done"], 3)
        self.assertEqual(dc["consecutive_days"], 3)
        self.assertIsNone(dc["hours_since_last_yesterday"])  # successive aujourd'hui : champ hier non applicable
        msgs = [a["message"] for a in p["alerts"]]
        labels = [b["label"] for b in p["risk"]["breakdown"]]
        self.assertIn("Déjà 3 plongées aujourd'hui", labels)
        self.assertIn("Déjà 3 plongées à décompression aujourd'hui", labels)
        self.assertTrue(any("maximum 2 par jour" in m for m in msgs))
        self.assertFalse(any("dernière plongée de la veille" in m for m in msgs))

    def test_day_counters_yesterday_chain(self):
        p = plan({"depth": 30, "bottom_min": 30,
                  "prev_dives": [{"segments": [[6, 10], [35, 10], [6, 130]], "si_after_min": 960}]})
        dc = p["day_counters"]
        self.assertEqual(dc["dives_today_done"], 0)
        self.assertEqual(dc["deco_today_done"], 0)
        self.assertAlmostEqual(dc["hours_since_last_yesterday"], 16.0)
        self.assertEqual(dc["consecutive_days"], 2)  # groupe d'hier + groupe d'aujourd'hui

    def test_day_counters_decrement_after_deleting_a_prev_dive(self):
        # Régression : une valeur auto-remplie puis une ligne supprimée ne doit
        # pas rester collée (l'ancien max(manuel, dérivé) empêchait la descente).
        chain3 = [{"segments": [[6, 10], [60, 70]], "si_after_min": 120},
                  {"depth": 59, "bottom_min": 30, "si_after_min": 120},
                  {"depth": 56, "bottom_min": 33, "si_after_min": 120}]
        p3 = plan({"depth": 30, "bottom_min": 20, "prev_dives": chain3})
        self.assertEqual(p3["day_counters"]["dives_today_done"], 3)
        # Ligne supprimée, mais champ manuel encore à l'ancienne valeur auto-remplie (3) :
        p2 = plan({"depth": 30, "bottom_min": 20, "prev_dives": chain3[:2],
                   "dives_today_done": 3, "deco_today_done": 3})
        self.assertEqual(p2["day_counters"]["dives_today_done"], 2)
        self.assertEqual(p2["day_counters"]["deco_today_done"], 2)

    def test_calendar_counters_and_computed_si(self):
        prev = [
            {"depth": 46, "bottom_min": 20, "start_datetime": "2027-01-04T13:00", "si_after_min": 999},
            {"depth": 52, "bottom_min": 10, "start_datetime": "2027-01-05T09:00", "si_after_min": 999},
            {"depth": 42, "bottom_min": 15, "start_datetime": "2027-01-05T12:00", "si_after_min": 999},
            {"depth": 48, "bottom_min": 10, "start_datetime": "2027-01-06T10:23", "si_after_min": 999},
        ]
        p = plan({"depth": 30, "bottom_min": 20, "prev_dives": prev,
                  "plan_datetime": "2027-01-07T09:00"})
        dc = p["day_counters"]
        self.assertTrue(dc["calendar"]["active"])
        self.assertEqual(dc["dives_today_done"], 0)       # jeudi : première plongée du jour
        self.assertEqual(dc["consecutive_days"], 4)       # lun, mar, mer, jeu
        self.assertGreater(dc["hours_since_last_yesterday"], 12.0)
        # Les SI manuels (999) sont remplacés par les SI calculés depuis les horaires.
        self.assertTrue(all(c["si_computed"] for c in p["prev_computed"]))
        self.assertNotEqual(p["prev_computed"][0]["si_after_min"], 999)
        self.assertTrue(p["planned_exit_datetime"].startswith("2027-01-07T"))
        self.assertTrue(p["flight_ready_datetime"].startswith("2027-01-08T"))
        # Deuxième plongée du mardi : comptage par date calendaire.
        p2 = plan({"depth": 30, "bottom_min": 20, "prev_dives": prev[:2],
                   "plan_datetime": "2027-01-05T12:00"})
        self.assertEqual(p2["day_counters"]["dives_today_done"], 1)
        self.assertEqual(p2["day_counters"]["deco_today_done"], 1)
        # Alerte < 12 h : durée arrondie lisible, pas une longue décimale.
        p3 = plan({"depth": 30, "bottom_min": 20,
                   "prev_dives": [{"depth": 48, "bottom_min": 10, "start_datetime": "2027-01-06T20:00"}],
                   "plan_datetime": "2027-01-07T08:00"})
        self.assertTrue(any("11.5 h" in a["message"] for a in p3["alerts"]))

    def test_overnight_resets_successive(self):
        from planner import is_successive_day
        self.assertTrue(is_successive_day([{"si_after_min": 120}]))
        self.assertFalse(is_successive_day([{"si_after_min": 840}]))
        self.assertFalse(is_successive_day([]))


class TestRiskLayer(unittest.TestCase):
    def _inp(self, **kw):
        base = dict(sleep_hours=8, fatigue=2, stress=2, hydration_ok=True, unwell=False,
                    water_temp_c=20, suit="humide5", cold_previous=False,
                    cold_severe_previous=False, effort="faible",
                    consecutive_days=1, dives_today_done=0, deco_today_done=0,
                    tts_cap_base=25, ndl_margin_base=5)
        base.update(kw)
        return base

    def test_benign_is_low(self):
        r = evaluate_risk(self._inp(), {"runtime_min": 40, "stops_minutes": 0})
        self.assertEqual(r["level"], "faible")
        self.assertTrue(r["policy"]["deco_allowed"])

    def test_cold_and_tired_is_high_no_deco(self):
        r = evaluate_risk(self._inp(sleep_hours=5.5, fatigue=7, water_temp_c=6, suit="humide_fine"),
                          {"runtime_min": 80, "stops_minutes": 30})
        self.assertIn(r["level"], ("eleve", "critique"))
        self.assertFalse(r["policy"]["deco_allowed"])

    def test_extreme_fatigue_cancels(self):
        r = evaluate_risk(self._inp(fatigue=10, sleep_hours=3), {"runtime_min": 40, "stops_minutes": 0})
        self.assertEqual(r["level"], "critique")
        self.assertTrue(r["policy"]["cancel"])

    def test_plan_suggested_no_deco_when_high_risk(self):
        p = plan({"depth": 30, "bottom_min": 40, "water_temp_c": 9, "suit": "humide_fine",
                  "sleep_hours": 6, "fatigue": 6, "stress": 3, "effort": "modere"})
        self.assertIsNotNone(p["suggested"])
        self.assertEqual(p["suggested"]["result"]["stops_mandatory"], [])
        self.assertGreater(p["suggested"]["result"]["safety_stop_min"], 0)

    def test_plan_flags_tts_over_25(self):
        p = plan({"depth": 50, "bottom_min": 30, "water_temp_c": 22, "suit": "humide5",
                  "sleep_hours": 8, "fatigue": 1, "stress": 1, "effort": "faible"})
        refs = [a["ref"] for a in p["alerts"]]
        self.assertIn("MADECO §3.2", refs)


class TestGasTypes(unittest.TestCase):
    def setUp(self):
        self.t0 = saturated_tissues()

    def test_end_air_equals_depth_and_trimix_reduces(self):
        self.assertAlmostEqual(equivalent_narcotic_depth(40, AIR), 40.0, places=1)
        self.assertLess(equivalent_narcotic_depth(50, TX18_45), 25.0)
        self.assertLess(equivalent_narcotic_depth(30, EAN32), 30.0)

    def test_density_air_deep_exceeds_trimix(self):
        self.assertGreater(gas_density(50, AIR), 6.0)
        self.assertLess(gas_density(50, TX18_45), gas_density(50, AIR))

    def test_helium_loaded_in_tissues(self):
        tiss = apply_legs(self.t0, square_legs(40, 20, TX18_45))
        self.assertGreater(tiss[0][1], 1.0)   # He chargé dans le compartiment rapide
        self.assertLess(tiss[0][0], 2.0)      # N2 plus faible qu'à l'air

    def test_custom_gas_validation(self):
        with self.assertRaises(Exception):
            make_gas("Bad", 80, 40)

    def test_cns_rate_table(self):
        self.assertAlmostEqual(cns_rate_per_min(1.6) * 45, 100.0, places=0)
        self.assertEqual(cns_rate_per_min(0.4), 0.0)

    def test_deco_gas_reduces_tts_and_switches(self):
        r = simulate_square(40, 30, self.t0, AIR, gf_low=85, gf_high=85, extend_last_stop_min=5)
        r2 = simulate_square(40, 30, self.t0, AIR, gf_low=85, gf_high=85, extend_last_stop_min=5,
                             deco_gas=EAN50)
        self.assertLess(r2.tts_mandatory, r.tts_mandatory)
        self.assertTrue(r2.ascent.deco_gas_used)
        self.assertAlmostEqual(r2.ascent.gas_switch_depth, 21.9, places=0)

    def test_plan_flags_o2_over_limit_and_caps_suggested_to_mod(self):
        p = plan({"depth": 45, "bottom_min": 25, "gas": EAN36, "water_temp_c": 20,
                  "suit": "humide5", "sleep_hours": 8, "fatigue": 1, "stress": 1, "effort": "faible"})
        self.assertTrue(any(a["ref"] == "gaz/O2" and a["severity"] == "erreur" for a in p["alerts"]))
        self.assertIsNotNone(p["suggested"])
        self.assertLessEqual(p["suggested"]["depth"], 29.5)
        self.assertGreater(p["gas"]["metrics"]["cns_percent_dive"], 100)

    def test_plan_flags_hypoxic_trimix_surface(self):
        p = plan({"depth": 40, "bottom_min": 15, "gas": TX12_70, "water_temp_c": 16,
                  "suit": "etanche", "sleep_hours": 8, "fatigue": 2, "stress": 2, "effort": "faible"})
        self.assertTrue(any(a["ref"] == "gaz/hypoxie" for a in p["alerts"]))
        self.assertTrue(any(r_["title"] == "Hypoxie en surface" for r_ in p["gas"]["risks"]))

    def test_helium_adds_cold_points(self):
        r = evaluate_risk({"sleep_hours": 8, "fatigue": 1, "stress": 1, "hydration_ok": True,
                           "water_temp_c": 18, "suit": "etanche", "fhe": 0.45, "effort": "faible"},
                          {"runtime_min": 30, "stops_minutes": 0})
        self.assertTrue(any("Hélium" in b["label"] for b in r["breakdown"]))


if __name__ == "__main__":
    unittest.main()
