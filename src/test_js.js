/* Tests Node du moteur JS — valeurs attendues issues du moteur Python validé.
   Lancement : node test_js.js */
'use strict';
const assert = require('assert');
const B = require('./planner.js');

// Vecteur de référence publié : 40 m, 20 min depuis la surface (descente 18 m/min), GF 100/100
{
  const legs = B.squareLegs(40, 20 - 40 / 18, B.AIR);
  const tiss = B.applyLegs(B.saturatedTissues(), legs);
  assert(Math.abs(tiss[1][0] - 3.2949) < 0.001, `comp2=${tiss[1][0]}`);
  assert(Math.abs(tiss[1][1]) < 1e-9, 'He doit être nul à l’air');
  const [ceil, lead] = B.ceilingDepth(tiss, 100, 100);
  assert(Math.abs(ceil - 4.8) < 0.1, `ceil=${ceil}`);
  assert.strictEqual(lead + 1, 2);
  console.log('ok vecteur de référence (40 m/20 min)');
}

// NDL fond max hors descente, GF 85/85, air (valeurs Python)
{
  const t0 = B.saturatedTissues();
  const cases = [[30, 11.4], [40, 5.7], [18, 43.1]];
  for (const [d, exp] of cases) {
    const v = B.maxBottomNoDeco(d, t0, 85, 85);
    assert(Math.abs(v - exp) < 0.6, `NDL ${d} m: ${v} vs ${exp}`);
  }
  console.log('ok NDL GF85');
}

// Scénarios plan() complets (parité Python)
{
  const p1 = B.plan({ depth: 30, bottomMin: 40, waterTempC: 10, suit: 'humide5', sleepHours: 7, fatigue: 4, stress: 2, effort: 'modere' });
  assert(Math.abs(p1.result.ttsMandatoryMin - 33.3) < 0.15, `TTS=${p1.result.ttsMandatoryMin}`);
  assert.deepStrictEqual(p1.result.stopsMandatory, [[9, 1], [6, 7], [3, 22]]);
  assert.deepStrictEqual(p1.result.stopsDisplay, [[9, 1], [6, 7], [3, 27]]);
  assert.strictEqual(p1.risk.level, 'eleve');
  assert(p1.suggested && p1.suggested.depth === 20 && p1.suggested.bottomMin === 22, JSON.stringify(p1.suggested));
  assert.deepStrictEqual(p1.suggested.result.stopsMandatory, []);
  console.log('ok scénario froid 30 m/40 min + plan ajusté NoDeco');

  const p2 = B.plan({ depth: 18, bottomMin: 55, prevDives: [{ depth: 40, bottomMin: 20, siAfterMin: 90 }],
    waterTempC: 18, suit: 'humide7', sleepHours: 7.5, fatigue: 3, stress: 2, effort: 'modere', divesTodayDone: 1 });
  assert(Math.abs(p2.result.ttsMandatoryMin - 11.1) < 0.15, `TTS rep=${p2.result.ttsMandatoryMin}`);
  assert.deepStrictEqual(p2.result.stopsDisplay, [[3, 14]]);
  assert(p2.alerts.some(a => a.message.includes('90 min')), 'alerte SI');
  console.log('ok scénario répétitif');

  const p3 = B.plan({ mode: 'multiniveaux', segments: [[40, 10], [30, 15], [20, 15]], waterTempC: 16, suit: 'etanche', sleepHours: 7.5, fatigue: 3, stress: 2, effort: 'modere' });
  assert(Math.abs(p3.result.ttsMandatoryMin - 26.3) < 0.2, `TTS multi=${p3.result.ttsMandatoryMin}`);
  assert.deepStrictEqual(p3.result.stopsDisplay, [[6, 3], [3, 26]]);
  console.log('ok scénario multiniveaux');

  const p4 = B.plan({ depth: 15, bottomMin: 30, waterTempC: 22, suit: 'humide5', sleepHours: 8, fatigue: 2, stress: 2, effort: 'faible' });
  assert.deepStrictEqual(p4.result.stopsMandatory, []);
  assert.strictEqual(p4.result.safetyStopMin, 5);
  console.log('ok scénario NoDeco + palier de sécurité');
}
// Gaz : END, densité, CNS, bascule déco, hypoxie, MOD (parité Python)
{
  const t0 = B.saturatedTissues();
  assert(Math.abs(B.equivalentNarcoticDepth(40, B.AIR) - 40) < 0.2);
  assert(B.equivalentNarcoticDepth(50, B.GAS_CATALOG['tx18-45']) < 25);
  assert(B.gasDensity(50, B.AIR) > 6.0);
  assert(Math.abs(B.cnsRatePerMin(1.6) * 45 - 100) < 1);
  const r = B.simulateSquare(40, 30, t0, B.AIR, 18, { gfLow: 85, gfHigh: 85, extendLastStopMin: 5 });
  const r2 = B.simulateSquare(40, 30, t0, B.AIR, 18, { gfLow: 85, gfHigh: 85, extendLastStopMin: 5, decoGas: B.GAS_CATALOG.ean50 });
  assert(Math.abs(r.ttsMandatory - 46.3) < 0.2, `TTS sans déco=${r.ttsMandatory}`);
  assert(Math.abs(r2.ttsMandatory - 29.3) < 0.3, `TTS avec déco=${r2.ttsMandatory}`);
  assert(r2.ascent.decoGasUsed);
  const tissTx = B.applyLegs(t0, B.squareLegs(40, 20, B.GAS_CATALOG['tx18-45']));
  assert(tissTx[0][1] > 1.0, 'He chargé en trimix');
  const pHyp = B.plan({ depth: 40, bottomMin: 15, gas: 'tx12-70', waterTempC: 16, suit: 'etanche', sleepHours: 8, fatigue: 2, stress: 2, effort: 'faible' });
  assert(pHyp.alerts.some(a => a.ref === 'gaz/hypoxie'), 'alerte hypoxie');
  const pMod = B.plan({ depth: 45, bottomMin: 25, gas: 'ean36', waterTempC: 20, suit: 'humide5', sleepHours: 8, fatigue: 1, stress: 1, effort: 'faible' });
  assert(pMod.alerts.some(a => a.ref === 'gaz/O2' && a.severity === 'erreur'), 'alerte PpO2');
  assert(pMod.suggested && pMod.suggested.depth <= 29.5, 'MOD cap ' + JSON.stringify(pMod.suggested));
  assert(pMod.gas.metrics.cnsPercentDive > 100, 'CNS');
  assert(pMod.gas.risks.length >= 4);
  console.log('ok gaz (END/densité/CNS/déco/hypoxie/MOD)');
}
// Plongée précédente multiniveaux (veille) -> plongée du lendemain (parité Python)
{
  const p = B.plan({ depth: 30, bottomMin: 30, gas: 'air',
    prevDives: [{ segments: [[6, 10], [35, 10], [6, 130]], siAfterMin: 960, gas: 'air' }] });
  assert.deepStrictEqual(p.result.stopsMandatory, [[6, 3], [3, 12]], `stops=${JSON.stringify(p.result.stopsMandatory)}`);
  assert(Math.abs(p.ndlMaxBottomMinAtDepth - 11.4) < 0.6, `NDL=${p.ndlMaxBottomMinAtDepth}`);
  assert.strictEqual(p.isSuccessive, false);
  const built = B.buildInitialTissues([{ segments: [[6, 10], [35, 10], [6, 130]], siAfterMin: 960, gas: 'air' }]);
  assert.strictEqual(built.results.length, 1);
  assert(Math.abs(built.results[0].maxDepth - 35) < 1e-9);
  console.log('ok plongée précédente multiniveaux');
}
// Compteurs de journée automatiques déduits de la chaîne (parité Python)
{
  const p = B.plan({ depth: 30, bottomMin: 20, gas: 'air',
    prevDives: [
      { segments: [[6, 10], [60, 70]], siAfterMin: 120, gas: 'air' },
      { depth: 59, bottomMin: 30, siAfterMin: 120, gas: 'air' },
      { depth: 56, bottomMin: 33, siAfterMin: 120, gas: 'air' }],
    divesTodayDone: 0, decoTodayDone: 0, consecutiveDays: 3, hoursSinceLastYesterday: 3, siSinceLastMin: 1 });
  assert.strictEqual(p.dayCounters.divesTodayDone, 3);
  assert.strictEqual(p.dayCounters.decoTodayDone, 3);
  assert.strictEqual(p.dayCounters.consecutiveDays, 3);
  assert.strictEqual(p.dayCounters.hoursSinceLastYesterday, null);
  assert(p.risk.breakdown.some(b => b.label === "Déjà 3 plongées aujourd'hui"), 'libellé plongées du jour dynamique');
  assert(p.risk.breakdown.some(b => b.label === "Déjà 3 plongées à décompression aujourd'hui"), 'libellé déco du jour dynamique');
  assert(p.alerts.some(a => a.message.includes('maximum 2 par jour')), 'alerte max 2 déco/jour');
  assert(!p.alerts.some(a => a.message.includes('dernière plongée de la veille')), 'pas d’alerte hier incohérente');
  assert(Math.abs(p.residualMaxExcessBar - 0.429) < 0.01, `residuel=${p.residualMaxExcessBar}`);
  assert.strictEqual(p.tissuesAtStartBar.length, 16);
  assert(Math.abs(p.tissuesAtStartBar[15][0] - 1.18) < 0.02, `comp16=${p.tissuesAtStartBar[15][0]}`);
  console.log('ok compteurs automatiques + saturation N2 résiduelle');
  // Régression suppression : avec une chaîne de 2 (au lieu de 3) et des champs
  // manuels encore à 3, les compteurs doivent redescendre à 2.
  const pDel = B.plan({ depth: 30, bottomMin: 20, gas: 'air',
    prevDives: [
      { segments: [[6, 10], [60, 70]], siAfterMin: 120, gas: 'air' },
      { depth: 59, bottomMin: 30, siAfterMin: 120, gas: 'air' }],
    divesTodayDone: 3, decoTodayDone: 3 });
  assert.strictEqual(pDel.dayCounters.divesTodayDone, 2);
  assert.strictEqual(pDel.dayCounters.decoTodayDone, 2);
  console.log('ok décrément des compteurs après suppression');
}
// Mode calendrier : SI calculés depuis les horodatages + compteurs par date
{
  const p = B.plan({ depth: 30, bottomMin: 30, gas: 'air', planDatetime: '2027-01-05T09:00',
    prevDives: [{ segments: [[6, 10], [35, 10], [6, 130]], siAfterMin: 999, startDatetime: '2027-01-04T13:00', gas: 'air' }] });
  assert(p.dayCounters.calendar && p.dayCounters.calendar.active, 'calendrier actif');
  assert.strictEqual(p.dayCounters.divesTodayDone, 0);
  assert.strictEqual(p.dayCounters.consecutiveDays, 2);
  assert(p.dayCounters.hoursSinceLastYesterday > 12, `heures=${p.dayCounters.hoursSinceLastYesterday}`);
  assert.strictEqual(p.prevComputed[0].siComputed, true);
  assert(p.prevComputed[0].siAfterMin > 900 && p.prevComputed[0].siAfterMin < 1200, `SI calculé=${p.prevComputed[0].siAfterMin}`);
  assert(p.flightReadyDatetime.startsWith('2027-01-06'), `vol=${p.flightReadyDatetime}`);
  console.log('ok mode calendrier (SI calculés, streak, vol)');
  const pAlert = B.plan({ depth: 30, bottomMin: 20, gas: 'air', planDatetime: '2027-01-07T08:00',
    prevDives: [{ depth: 48, bottomMin: 10, startDatetime: '2027-01-06T20:00', gas: 'air' }] });
  const msgH = pAlert.alerts.map(a => a.message).find(m => m.includes('dernière plongée de la veille'));
  assert(msgH && msgH.includes('11.5 h'), `alerte heures=${msgH}`);
}
console.log('\nTous les tests JS passent.');
