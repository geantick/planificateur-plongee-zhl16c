/* Moteur Bühlmann ZH-L16C + couche LIFRAS/MADECO — équivalent JS de buhlmann.py/planner.py.
   Gaz : air, nitrox, trimix, héliox, oxygène ; gaz de déco optionnel avec bascule.
   Utilisable dans le navigateur (index.html) et sous Node (tests). */
'use strict';

const HALF_TIMES_N2 = [5.0, 8.0, 12.5, 18.5, 27.0, 38.3, 54.3, 77.0, 109.0, 146.0, 187.0, 239.0, 305.0, 390.0, 498.0, 635.0];
const A_N2 = [1.1696, 1.0000, 0.8618, 0.7562, 0.6200, 0.5043, 0.4410, 0.4000, 0.3750, 0.3500, 0.3295, 0.3065, 0.2835, 0.2610, 0.2480, 0.2327];
const B_N2 = [0.5578, 0.6514, 0.7222, 0.7825, 0.8126, 0.8434, 0.8693, 0.8910, 0.9092, 0.9222, 0.9319, 0.9403, 0.9477, 0.9544, 0.9602, 0.9653];
const HALF_TIMES_HE = [1.88, 3.02, 4.72, 6.99, 10.21, 14.48, 20.53, 29.11, 41.20, 55.19, 70.69, 90.34, 115.29, 147.42, 188.24, 240.03];
const A_HE = [1.6189, 1.3830, 1.1919, 1.0458, 0.9220, 0.8205, 0.7305, 0.6502, 0.5950, 0.5545, 0.5333, 0.5189, 0.5181, 0.5176, 0.5172, 0.5119];
const B_HE = [0.4770, 0.5747, 0.6527, 0.7223, 0.7582, 0.7957, 0.8279, 0.8553, 0.8757, 0.8903, 0.8997, 0.9073, 0.9122, 0.9171, 0.9217, 0.9267];
const HALF_TIMES = HALF_TIMES_N2, A_COEF = A_N2, B_COEF = B_N2;
const PH2O = 0.0627, BAR_PER_M = 0.1, P_SURFACE = 1.01325, FN2_AIR = 0.79;

/* ---------------- Gaz ---------------- */
function makeGas(name, fo2, fhe = 0) {
  if (!(fo2 > 0 && fo2 <= 1)) throw new Error('FO2 doit être dans ]0,1]');
  if (!(fhe >= 0 && fhe < 1)) throw new Error('FHe doit être dans [0,1[');
  if (fo2 + fhe > 1 + 1e-9) throw new Error('FO2+FHe ne peut pas dépasser 100 %');
  return { name, fo2, fhe, fn2: Math.max(0, 1 - fo2 - fhe) };
}
const GAS_CATALOG = {
  air: makeGas('Air', 0.21), ean28: makeGas('EAN28', 0.28), ean32: makeGas('EAN32', 0.32),
  ean36: makeGas('EAN36', 0.36), ean40: makeGas('EAN40', 0.40), ean50: makeGas('EAN50', 0.50),
  ean80: makeGas('EAN80', 0.80), oxygen: makeGas('Oxygène pur (déco)', 1.0),
  'tx21-35': makeGas('Trimix 21/35', 0.21, 0.35), 'tx18-45': makeGas('Trimix 18/45', 0.18, 0.45),
  'tx15-60': makeGas('Trimix 15/60', 0.15, 0.60), 'tx12-70': makeGas('Trimix 12/70', 0.12, 0.70),
  heliox21: makeGas('Héliox 21/79', 0.21, 0.79), heliox18: makeGas('Héliox 18/82', 0.18, 0.82),
  heliox16: makeGas('Héliox 16/84', 0.16, 0.84),
};
const AIR = GAS_CATALOG.air;
function coerceGas(value, def = AIR) {
  if (value === null || value === undefined) return def;
  if (typeof value === 'number') return makeGas('O2=' + Math.round(value * 100) + '%', value, 0);
  if (typeof value === 'string') {
    const g = GAS_CATALOG[value.trim().toLowerCase()];
    if (!g) throw new Error('Gaz inconnu : ' + value);
    return g;
  }
  if (typeof value === 'object' && 'fo2' in value) return makeGas(value.name || 'Personnalisé', +value.fo2, +(value.fhe || 0));
  return def;
}

const pressureAt = (d, ps = P_SURFACE) => ps + BAR_PER_M * d;
function ppO2(depth, gasOrFo2, ps = P_SURFACE) {
  const fo2 = (gasOrFo2 && typeof gasOrFo2 === 'object') ? gasOrFo2.fo2 : +gasOrFo2;
  return pressureAt(depth, ps) * fo2;
}
const inspiredPn2 = (d, gas, ps = P_SURFACE) => (pressureAt(d, ps) - PH2O) * coerceGas(gas).fn2;
const inspiredPhe = (d, gas, ps = P_SURFACE) => (pressureAt(d, ps) - PH2O) * coerceGas(gas).fhe;
const saturatedTissues = (ps = P_SURFACE) => Array.from({ length: 16 }, () => [(ps - PH2O) * FN2_AIR, 0]);

function schreiner(pt, ht, pp0, pp1, dt) {
  if (dt <= 0) return pt;
  const k = Math.log(2) / ht, r = (pp1 - pp0) / dt;
  return pp0 + r * dt - r / k + (pt - pp0 + r / k) * Math.exp(-k * dt);
}
/* Tissus : tableau de [PN2, PHe] */
function applyLeg(tissues, d0, d1, dt, gas, ps = P_SURFACE) {
  if (dt <= 0) return tissues.map(x => x.slice());
  const g = coerceGas(gas);
  const n0 = inspiredPn2(d0, g, ps), n1 = inspiredPn2(d1, g, ps);
  const h0 = inspiredPhe(d0, g, ps), h1 = inspiredPhe(d1, g, ps);
  return tissues.map(([tn2, the], i) => [
    schreiner(tn2, HALF_TIMES_N2[i], n0, n1, dt),
    schreiner(the, HALF_TIMES_HE[i], h0, h1, dt),
  ]);
}
const surfaceInterval = (tissues, minutes, gas = AIR, ps = P_SURFACE) => applyLeg(tissues, 0, 0, minutes, gas, ps);

function toleratedPressure(tissues, gf) {
  let best = -1e18, idx = 0;
  for (let i = 0; i < 16; i++) {
    const [pn2, phe] = tissues[i], total = pn2 + phe;
    let a, b;
    if (total > 1e-12) {
      a = (A_N2[i] * pn2 + A_HE[i] * phe) / total;
      b = (B_N2[i] * pn2 + B_HE[i] * phe) / total;
    } else { a = A_N2[i]; b = B_N2[i]; }
    const p = (total - gf * a) / (1 - gf + gf / b);
    if (p > best) { best = p; idx = i; }
  }
  return [best, idx];
}
function ceilingDepth(tissues, gfLow = 85, gfHigh = 85, ps = P_SURFACE) {
  const gl = gfLow > 1 ? gfLow / 100 : gfLow;
  const gh = gfHigh > 1 ? gfHigh / 100 : gfHigh;
  let [pTol, idx] = toleratedPressure(tissues, gl);
  let dFirst = (pTol - ps) / BAR_PER_M;
  if (dFirst <= 0 || Math.abs(gl - gh) < 1e-12) return [dFirst, idx];
  let depth = dFirst;
  for (let it = 0; it < 25; it++) {
    const frac = Math.min(Math.max(depth / dFirst, 0), 1);
    const gf = gh + (gl - gh) * frac;
    [pTol, idx] = toleratedPressure(tissues, gf);
    const nd = (pTol - ps) / BAR_PER_M;
    if (Math.abs(nd - depth) < 1e-6) { depth = nd; break; }
    depth = nd;
  }
  return [depth, idx];
}
const ceilToStop = (d, step = 3) => d <= 0 ? 0 : Math.ceil(d / step - 1e-9) * step;

function squareLegs(maxDepth, bottomMin, gas = AIR, descentRate = 18) {
  const g = coerceGas(gas), legs = [];
  if (maxDepth > 0) legs.push({ kind: 'descente', ds: 0, de: maxDepth, dur: maxDepth / descentRate, gas: g });
  legs.push({ kind: 'fond', ds: maxDepth, de: maxDepth, dur: bottomMin, gas: g });
  return legs;
}
function multilevelLegs(points, gas = AIR, descentRate = 18, transitRate = 10) {
  const g = coerceGas(gas), legs = []; let cur = 0;
  let pts = points.slice();
  if (pts.length && pts[0][0] > 0) {
    legs.push({ kind: 'descente', ds: 0, de: pts[0][0], dur: pts[0][0] / descentRate, gas: g });
    cur = pts[0][0];
    legs.push({ kind: 'fond', ds: cur, de: cur, dur: pts[0][1], gas: g });
    pts = pts.slice(1);
  }
  for (const [depth, dur] of pts) {
    if (depth !== cur) {
      const rate = depth > cur ? descentRate : transitRate;
      legs.push({ kind: 'transit', ds: cur, de: depth, dur: Math.abs(depth - cur) / rate, gas: g });
      cur = depth;
    }
    legs.push({ kind: 'fond', ds: cur, de: cur, dur, gas: g });
  }
  return legs;
}
function applyLegs(tissues, legs, ps = P_SURFACE) {
  let t = tissues.map(x => x.slice());
  for (const l of legs) t = applyLeg(t, l.ds, l.de, l.dur, l.gas, ps);
  return t;
}

function generateAscent(t0, startDepth, gas = AIR, gfLow = 85, gfHigh = 85, ascentRate = 10,
                        slowLast3 = true, safetyStop = true, extendLast = 0,
                        safetyDepth = 5, safetyMinutes = 5, ps = P_SURFACE,
                        decoGas = null, decoPpLimit = 1.6) {
  let tissues = t0.map(x => x.slice());
  const timeline = [], stops = new Map(), order = [];
  let current = startDepth, travel = 0, mandatoryMin = 0;
  let curGas = coerceGas(gas);
  const dgas = decoGas ? coerceGas(decoGas) : null;
  const swDepth = dgas ? (decoPpLimit / dgas.fo2 - ps) / BAR_PER_M : null;
  let switched = false;
  function maybeSwitch() {
    if (dgas && !switched && swDepth !== null && current <= swDepth + 1e-9) { curGas = dgas; switched = true; }
  }
  const rateAt = (d) => (slowLast3 && d <= 3.0) ? ascentRate * 0.5 : ascentRate;
  function moveTo(target) {
    while (current > target + 1e-9) {
      maybeSwitch();
      const step = Math.min(1.0, current - target), nd = current - step, dt = step / rateAt(current);
      tissues = applyLeg(tissues, current, nd, dt, curGas, ps);
      timeline.push({ kind: 'remontee', ds: current, de: nd, dur: dt, gas: curGas });
      travel += dt; current = nd;
    }
  }
  function stay(depth, minutes, kind, countMandatory = false) {
    maybeSwitch();
    tissues = applyLeg(tissues, depth, depth, minutes, curGas, ps);
    timeline.push({ kind, ds: depth, de: depth, dur: minutes, gas: curGas });
    if (countMandatory) mandatoryMin += minutes;
  }
  let guard = 0;
  while (true) {
    if (++guard > 2000) break;
    const [ceil] = ceilingDepth(tissues, gfLow, gfHigh, ps);
    if (ceil <= 0) break;
    const stopDepth = ceilToStop(ceil);
    if (stopDepth >= current) {
      stay(current, 1, 'palier', true);
      if (!stops.has(current)) order.push(current);
      stops.set(current, (stops.get(current) || 0) + 1);
      continue;
    }
    moveTo(stopDepth);
    while (true) {
      if (++guard > 2000) break;
      stay(stopDepth, 1, 'palier', true);
      if (!stops.has(stopDepth)) { order.push(stopDepth); stops.set(stopDepth, 0); }
      stops.set(stopDepth, stops.get(stopDepth) + 1);
      const [ceil2] = ceilingDepth(tissues, gfLow, gfHigh, ps);
      if (stopDepth <= 3.0 + 1e-9) { if (ceil2 <= 0) break; }
      else if (ceil2 <= stopDepth - 3.0 + 1e-9) break;
    }
  }
  const stopsList = order.map(d => [d, stops.get(d)]);
  const hasMandatory = stopsList.length > 0;
  let extended = 0, safetyDone = 0;
  if (hasMandatory) {
    if (extendLast > 0) {
      const lastDepth = order[order.length - 1];
      if (current > lastDepth) moveTo(lastDepth);
      stay(lastDepth, extendLast, 'palier', false);
      extended = extendLast;
    }
    moveTo(0);
  } else if (safetyStop && current > 0) {
    const sDepth = Math.min(safetyDepth, current);
    if (sDepth < current - 1e-9) moveTo(sDepth);
    stay(sDepth, safetyMinutes, 'securite', false);
    safetyDone = safetyMinutes;
    moveTo(0);
  } else {
    moveTo(0);
  }
  const display = stopsList.map(([d, m], i) => [d, m + (hasMandatory && extended > 0 && i === stopsList.length - 1 ? extended : 0)]);
  return {
    stops: stopsList, stopsDisplay: display,
    ttsMandatory: travel + mandatoryMin,
    ascentTimeTotal: travel + mandatoryMin + extended + safetyDone,
    safetyMinutes: safetyDone, extendedMinutes: extended,
    endTissues: tissues.map(x => x.slice()), timeline,
    decoGasUsed: switched,
    gasSwitchDepth: switched && swDepth !== null ? Math.max(0, swDepth) : null,
  };
}

function simulateDive(legs, initialTissues, o = {}) {
  const ps = o.pSurface ?? P_SURFACE;
  const tissues = applyLegs(initialTissues, legs, ps);
  const maxDepth = Math.max(0, ...legs.map(l => l.de));
  const bottomAtMax = legs.filter(l => l.kind === 'fond' && Math.abs(l.de - maxDepth) < 1e-9).reduce((s, l) => s + l.dur, 0);
  const runtimeBefore = legs.reduce((s, l) => s + l.dur, 0);
  const endDepth = legs.length ? legs[legs.length - 1].de : 0;
  const bgas = coerceGas(o.gas ?? (legs.length ? legs[legs.length - 1].gas : AIR));
  const [ceil, lead] = ceilingDepth(tissues, o.gfLow ?? 85, o.gfHigh ?? 85, ps);
  const ascent = generateAscent(tissues, endDepth, bgas, o.gfLow ?? 85, o.gfHigh ?? 85,
    o.ascentRate ?? 10, o.slowLast3 ?? true, o.safetyStop ?? true, o.extendLastStopMin ?? 0, 5, 5, ps,
    o.decoGas ?? null, o.decoPpLimit ?? 1.6);
  return {
    maxDepth, bottomTimeAtMax: bottomAtMax, runtimeBeforeAscent: runtimeBefore, endDepth,
    tissuesAtBottomEnd: tissues, leadingCompartment: lead + 1, ceilingAtBottomEnd: ceil,
    ascent, timeline: legs.concat(ascent.timeline),
    totalRuntime: runtimeBefore + ascent.ascentTimeTotal,
    ttsMandatory: ascent.ttsMandatory, initialTissues: initialTissues.map(x => x.slice()),
    gas: bgas, decoGas: o.decoGas ? coerceGas(o.decoGas) : null,
  };
}
function simulateSquare(maxDepth, bottomMin, tissues0, gas = AIR, descentRate = 18, o = {}) {
  const g = coerceGas(gas);
  return simulateDive(squareLegs(maxDepth, bottomMin, g, descentRate), tissues0, { ...o, gas: g });
}

function ndlRemaining(tissues, depth, gfLow = 85, gfHigh = 85, gas = AIR, ps = P_SURFACE) {
  const g = coerceGas(gas);
  const [ceil] = ceilingDepth(tissues, gfLow, gfLow, ps);
  if (ceil > 0) return 0;
  const ceilAfter = (t) => ceilingDepth(applyLeg(tissues, depth, depth, t, g, ps), gfLow, gfLow, ps)[0];
  let lo = 0, hi = 1;
  while (ceilAfter(hi) <= 0 && hi < 600) { lo = hi; hi *= 2; }
  if (hi >= 600) return Infinity;
  for (let i = 0; i < 40; i++) {
    const mid = 0.5 * (lo + hi);
    if (ceilAfter(mid) <= 0) lo = mid; else hi = mid;
  }
  return lo;
}
function bisectMax(feasible, hiStart = 5, hiMax = 1200, tol = 0.05) {
  if (!feasible(0)) return 0;
  let lo = 0, hi = hiStart;
  while (feasible(hi) && hi < hiMax) { lo = hi; hi *= 2; }
  if (hi >= hiMax) return hiMax;
  while (hi - lo > tol) {
    const mid = 0.5 * (lo + hi);
    if (feasible(mid)) lo = mid; else hi = mid;
  }
  return lo;
}
function maxBottomNoDeco(maxDepth, tissues0, gfLow = 85, gfHigh = 85, { gas = AIR, descentRate = 18, pSurface = P_SURFACE } = {}) {
  const g = coerceGas(gas);
  return bisectMax((t) => ceilingDepth(applyLegs(tissues0, squareLegs(maxDepth, t, g, descentRate), pSurface), gfLow, gfLow, pSurface)[0] <= 0);
}
function maxBottomForTTS(maxDepth, tissues0, ttsCap, gfLow = 85, gfHigh = 85, { gas = AIR, descentRate = 18, ascentRate = 10, slowLast3 = true, pSurface = P_SURFACE, decoGas = null, decoPpLimit = 1.6 } = {}) {
  const g = coerceGas(gas);
  return bisectMax((t) => simulateSquare(maxDepth, t, tissues0, g, descentRate,
    { gfLow, gfHigh, ascentRate, slowLast3, safetyStop: false, extendLastStopMin: 0, pSurface, decoGas, decoPpLimit }).ttsMandatory <= ttsCap + 1e-9);
}
function maxBottomWithMargin(maxDepth, tissues0, margin, gfLow = 85, gfHigh = 85, { gas = AIR, descentRate = 18, ascentRate = 10, slowLast3 = true, pSurface = P_SURFACE } = {}) {
  const g = coerceGas(gas);
  return bisectMax((t) => {
    const tiss = applyLegs(tissues0, squareLegs(maxDepth, t, g, descentRate), pSurface);
    if (ceilingDepth(tiss, gfLow, gfLow, pSurface)[0] > 0) return false;
    return ndlRemaining(tiss, maxDepth, gfLow, gfHigh, g, pSurface) >= margin - 1e-9;
  });
}
function gasConsumed(timeline, rmv = 15, ps = P_SURFACE) {
  return timeline.reduce((s, l) => s + rmv * (0.5 * (pressureAt(l.ds, ps) + pressureAt(l.de, ps)) / ps) * l.dur, 0);
}
const modDepth = (gasOrFo2, pp = 1.4, ps = P_SURFACE) => {
  const fo2 = (gasOrFo2 && typeof gasOrFo2 === 'object') ? gasOrFo2.fo2 : +gasOrFo2;
  return fo2 > 0 ? (pp / fo2 - ps) / BAR_PER_M : Infinity;
};
function equivalentNarcoticDepth(depth, gas, ps = P_SURFACE) {
  const g = coerceGas(gas);
  const pn2 = inspiredPn2(depth, g, ps);
  return (pn2 / FN2_AIR + PH2O - ps) / BAR_PER_M;
}
function gasDensity(depth, gas, ps = P_SURFACE) {
  const g = coerceGas(gas);
  const molar = 32 * g.fo2 + 4.0026 * g.fhe + 28.013 * g.fn2;
  return (molar / 24.045) * pressureAt(depth, ps) / ps;
}
function minDepthForPpo2(gas, target = 0.21, ps = P_SURFACE) {
  const g = coerceGas(gas);
  if (g.fo2 >= target / ps) return 0;
  return Math.max(0, (target / g.fo2 - ps) / BAR_PER_M);
}
const CNS_POINTS = [[0.5, 0], [0.6, 100 / 720], [0.7, 100 / 570], [0.8, 100 / 450], [0.9, 100 / 360],
  [1.0, 100 / 300], [1.1, 100 / 240], [1.2, 100 / 210], [1.3, 100 / 180], [1.4, 100 / 150], [1.5, 100 / 120], [1.6, 100 / 45]];
function cnsRatePerMin(pp) {
  if (pp < 0.6) return 0;
  const pts = CNS_POINTS, last = pts[pts.length - 1];
  if (pp >= last[0]) {
    const prev = pts[pts.length - 2];
    const slope = (last[1] - prev[1]) / (last[0] - prev[0]);
    return Math.min(10, last[1] + slope * (pp - last[0]));
  }
  for (let i = 0; i < pts.length - 1; i++) {
    const [x0, y0] = pts[i], [x1, y1] = pts[i + 1];
    if (pp >= x0 && pp <= x1) return y0 + (y1 - y0) * (pp - x0) / (x1 - x0);
  }
  return 0;
}
const otuRatePerMin = (pp) => pp <= 0.5 ? 0 : Math.pow((pp - 0.5) / 0.5, 0.83);
function gasMetrics(timeline, ps = P_SURFACE) {
  let maxPpBottom = 0, maxPpAscent = 0, maxDensity = 0, cns = 0, otu = 0, maxDepth = 0, inAscent = false;
  for (const leg of timeline) {
    if (['remontee', 'palier', 'securite'].includes(leg.kind)) inAscent = true;
    const g = leg.gas;
    const dAvg = 0.5 * (leg.ds + leg.de), dMax = Math.max(leg.ds, leg.de);
    const pp = ppO2(dAvg, g, ps), ppMax = ppO2(dMax, g, ps);
    if (inAscent) maxPpAscent = Math.max(maxPpAscent, ppMax); else maxPpBottom = Math.max(maxPpBottom, ppMax);
    maxDensity = Math.max(maxDensity, gasDensity(dMax, g, ps));
    maxDepth = Math.max(maxDepth, leg.ds, leg.de);
    cns += cnsRatePerMin(pp) * leg.dur;
    otu += otuRatePerMin(pp) * leg.dur;
  }
  return {
    maxPpO2BottomBar: Math.round(maxPpBottom * 100) / 100,
    maxPpO2AscentBar: Math.round(maxPpAscent * 100) / 100,
    cnsPercentDive: Math.round(cns * 10) / 10,
    otuDive: Math.round(otu),
    maxDensityGPerL: Math.round(maxDensity * 10) / 10,
    maxDepthM: maxDepth,
  };
}

/* ---------------- Couche risque / MADECO (parité avec planner.py) ---------------- */
const SUITS = { etanche: 'Étanché bien ajusté + sous-vêtements', humide7: 'Humide 7 mm + gants/capuche', humide5: 'Humide 5 mm', humide_fine: 'Humide fine / peu couvrante', 'inadaptée': 'Protection inadaptée' };
const EFFORTS = { faible: 'Faible', modere: 'Modéré', fort: 'Fort (courant/effort)' };

function evaluateRisk(inp, exposure) {
  const breakdown = [], redFlags = [];
  const sleep = +inp.sleepHours || 0;
  const ptsSleep = sleep >= 8 ? 0 : sleep >= 7 ? 4 : sleep >= 6 ? 8 : sleep >= 5 ? 14 : sleep >= 4 ? 20 : 28;
  const fatigue = +inp.fatigue || 0, stress = +inp.stress || 0;
  let fatigueRaw = ptsSleep + fatigue * 2 + stress;
  breakdown.push([`Sommeil ${sleep} h`, ptsSleep], [`Fatigue ressentie ${fatigue}/10`, fatigue * 2], [`Stress ${stress}/10`, stress]);
  if (!inp.hydrationOk) { fatigueRaw += 5; breakdown.push(['Hydratation insuffisante', 5]); }
  if (inp.unwell) { fatigueRaw += 20; breakdown.push(['Je ne me sens pas bien', 20]); redFlags.push('Malaise / état de santé altéré déclaré : ne pas plonger sans avis médical/moniteur.'); }
  if (fatigue >= 9) redFlags.push('Fatigue importante déclarée (MADECO §5.3 : annuler la plongée).');
  if (stress >= 9) redFlags.push('Stress important déclaré (MADECO §5.3 : annuler la plongée).');
  if (sleep < 4) redFlags.push('Moins de 4 h de sommeil : dette de sommeil majeure.');
  const fatiguePts = Math.min(40, fatigueRaw);

  const wt = +inp.waterTempC;
  const ptsT = wt >= 22 ? 0 : wt >= 18 ? 2 : wt >= 14 ? 6 : wt >= 10 ? 12 : wt >= 6 ? 18 : wt >= 2 ? 24 : 30;
  const suitPts = { etanche: 0, humide7: 5, humide5: 10, humide_fine: 18, 'inadaptée': 26 }[inp.suit] ?? 10;
  breakdown.push([`Eau à ${wt} °C`, ptsT], [`Protection : ${SUITS[inp.suit] || inp.suit}`, suitPts]);
  let coldPts = ptsT + suitPts;
  const fhe = +inp.fhe || 0;
  if (fhe >= 0.25) { coldPts += 5; breakdown.push([`Hélium (${Math.round(fhe * 100)} %) : pertes thermiques respiratoires accrues`, 5]); }
  if (inp.coldPrevious) { coldPts += 12; breakdown.push(['Froid lors de la plongée précédente', 12]); }
  if (inp.coldSeverePrevious) { coldPts += 10; breakdown.push(['Frissons persistants/claquement de dents à la plongée précédente', 10]); redFlags.push('Froid sévère à la plongée précédente : une nouvelle plongée à décompression est déconseillée (MADECO §6.5).'); }
  coldPts = Math.min(40, coldPts);

  let expPts = 0;
  const runtime = exposure.runtimeMin || 0, stopsMin = exposure.stopsMinutes || 0;
  if (runtime > 105) expPts += 8; else if (runtime > 75) expPts += 4;
  if (stopsMin >= 30) expPts += 7; else if (stopsMin >= 15) expPts += 4;
  if (expPts) { breakdown.push([`Exposition prévue longue (runtime ${Math.round(runtime)} min, paliers ${Math.round(stopsMin)} min)`, expPts]); coldPts = Math.min(40, coldPts + expPts); }

  const effortPts = { faible: 0, modere: 4, fort: 10 }[inp.effort] ?? 4;
  breakdown.push([`Effort / courant : ${EFFORTS[inp.effort] || inp.effort}`, effortPts]);
  let ctxPts = 0;
  if ((+inp.consecutiveDays || 1) >= 5) { ctxPts += 6; breakdown.push([`${inp.consecutiveDays} jours de plongée consécutifs`, 6]); }
  if ((+inp.divesTodayDone || 0) >= 2) { ctxPts += 5; breakdown.push([`Déjà ${+inp.divesTodayDone} plongées aujourd'hui`, 5]); }
  if ((+inp.decoTodayDone || 0) >= 1) { const nd = +inp.decoTodayDone; ctxPts += 5; breakdown.push([`Déjà ${nd} plongée${nd > 1 ? 's' : ''} à décompression aujourd'hui`, 5]); }
  ctxPts = Math.min(10, ctxPts);

  const score = fatiguePts + coldPts + effortPts + ctxPts;
  let level = score < 25 ? 'faible' : score < 50 ? 'modere' : score < 75 ? 'eleve' : 'critique';
  if (inp.coldSeverePrevious && (level === 'faible' || level === 'modere')) level = 'eleve';
  if (redFlags.length) {
    const severe = fatigue >= 9 || stress >= 9 || inp.unwell || sleep < 4;
    level = severe ? 'critique' : (level === 'eleve' || level === 'critique' ? level : 'eleve');
  }
  const baseTts = +inp.ttsCapBase || 25, baseNdl = inp.ndlMarginBase ?? 5;
  const policies = {
    faible: { ttsCap: baseTts, ndlMargin: baseNdl, decoAllowed: true, depthReductionM: 0, depthCapM: 60, extraSiMin: 0, cancel: false },
    modere: { ttsCap: Math.min(baseTts, 20), ndlMargin: Math.max(baseNdl, 10), decoAllowed: true, depthReductionM: 5, depthCapM: 60, extraSiMin: 60, cancel: false },
    eleve: { ttsCap: 0, ndlMargin: Math.max(baseNdl, 10), decoAllowed: false, depthReductionM: 10, depthCapM: 30, extraSiMin: 120, cancel: false },
    critique: { ttsCap: 0, ndlMargin: Math.max(baseNdl, 10), decoAllowed: false, depthReductionM: 0, depthCapM: 0, extraSiMin: 0, cancel: true },
  };
  const labels = { faible: 'Faible', modere: 'Modéré', eleve: 'Élevé', critique: 'Critique' };
  return {
    score: Math.round(score * 10) / 10, level, levelLabel: labels[level],
    fatiguePts, coldPts, effortPts, contextPts: ctxPts,
    breakdown: breakdown.map(([label, points]) => ({ label, points })),
    redFlags, policy: policies[level],
  };
}

function prevDiveGas(pd) {
  return pd.gas ? coerceGas(pd.gas) : makeGas(pd.gasName || 'Personnalisé', +(pd.fo2 ?? 0.21), +(pd.fhe || 0));
}

function simulatePrevDive(pd, tissues, { gfLow = 85, gfHigh = 85, ascentRate = 10, descentRate = 18, slowLast3 = true, ps = P_SURFACE } = {}) {
  const g = prevDiveGas(pd);
  const common = { gfLow, gfHigh, ascentRate, slowLast3, safetyStop: true, extendLastStopMin: 5, pSurface: ps };
  if (Array.isArray(pd.segments) && pd.segments.length) {
    const legs = multilevelLegs(pd.segments.map(s => [+s[0], +s[1]]), g, descentRate, 10);
    return simulateDive(legs, tissues, { ...common, gas: g });
  }
  return simulateSquare(+pd.depth, +pd.bottomMin, tissues, g, descentRate, common);
}

function parseLocalDT(s) {
  if (!s) return null;
  const d = new Date(s);
  return isNaN(d.getTime()) ? null : d;
}
function formatLocalDT(d) {
  if (!d) return null;
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}
const ymdLocal = (d) => formatLocalDT(d).slice(0, 10);

/* Chaîne de plongées précédentes avec horodatages optionnels.
   Si la mise à l'eau suivante (ou planifiée) est datée, l'intervalle de
   surface est calculé : sortie simulée = mise à l'eau + durée totale simulée. */
function simulatePrevChain(prevDives, opts = {}, planStartDT = null) {
  const ps = opts.ps ?? P_SURFACE;
  let tissues = saturatedTissues(ps); const results = []; const computed = []; const issues = [];
  let lastSi = null;
  const list = prevDives || [];
  const starts = list.map((pd) => {
    const raw = pd.startDatetime;
    const dt = parseLocalDT(raw);
    if (raw && !dt) issues.push({ severity: 'attention', ref: 'dates', message: `Date/heure invalide ignorée pour une plongée précédente : ${raw}` });
    return dt;
  });
  const exits = [];
  list.forEach((pd, i) => {
    const r = simulatePrevDive(pd, tissues, opts);
    results.push(r); tissues = r.ascent.endTissues.map(x => x.slice());
    const exitDT = starts[i] ? new Date(starts[i].getTime() + r.totalRuntime * 60000) : null;
    exits.push(exitDT);
    const nextStart = (i + 1 < list.length) ? starts[i + 1] : planStartDT;
    let si, siComputed = false;
    if (exitDT && nextStart) {
      si = (nextStart - exitDT) / 60000; siComputed = true;
      if (si < 0) {
        issues.push({ severity: 'erreur', ref: 'dates', message: `Chevauchement chronologique : mise à l’eau suivante avant la sortie simulée de la plongée précédente n°${i + 1} (SI forcé à 0).` });
        si = 0;
      }
    } else {
      si = +pd.siAfterMin || 0;
    }
    if (si > 0) tissues = surfaceInterval(tissues, si, AIR, ps);
    lastSi = si;
    computed.push({
      startDatetime: formatLocalDT(starts[i]),
      exitDatetime: formatLocalDT(exitDT),
      siAfterMin: Math.round(si * 10) / 10,
      siComputed,
    });
  });
  return { tissues, lastSi, results, computed, issues, starts, exits };
}

function buildInitialTissues(prevDives, gfLow = 85, gfHigh = 85, ascentRate = 10, descentRate = 18, slowLast3 = true, ps = P_SURFACE, planDatetime = null) {
  const chain = simulatePrevChain(prevDives || [], { gfLow, gfHigh, ascentRate, descentRate, slowLast3, ps }, parseLocalDT(planDatetime));
  return { tissues: chain.tissues, lastSi: chain.lastSi, results: chain.results, computed: chain.computed, issues: chain.issues };
}

function isSuccessiveDay(prevDives) {
  if (!prevDives || !prevDives.length) return false;
  return (+prevDives[prevDives.length - 1].siAfterMin || 0) < 720;
}

const alert = (severity, ref, message) => ({ severity, ref, message });

function serializeDive(r) {
  if (!r) return null;
  return {
    maxDepth: r.maxDepth, bottomTimeAtMaxMin: Math.round(r.bottomTimeAtMax * 10) / 10,
    runtimeBeforeAscentMin: Math.round(r.runtimeBeforeAscent * 10) / 10,
    totalRuntimeMin: Math.round(r.totalRuntime * 10) / 10,
    ttsMandatoryMin: Math.round(r.ttsMandatory * 10) / 10,
    ceilingAtBottomEndM: Math.round(r.ceilingAtBottomEnd * 10) / 10,
    leadingCompartment: r.leadingCompartment,
    stopsMandatory: r.ascent.stops.map(([d, m]) => [d, Math.round(m * 10) / 10]),
    stopsDisplay: r.ascent.stopsDisplay.map(([d, m]) => [d, Math.round(m * 10) / 10]),
    safetyStopMin: r.ascent.safetyMinutes, extendedLastStopMin: r.ascent.extendedMinutes,
    decoGasUsed: !!r.ascent.decoGasUsed,
    gasSwitchDepthM: r.ascent.gasSwitchDepth !== null && r.ascent.gasSwitchDepth !== undefined ? Math.round(r.ascent.gasSwitchDepth * 10) / 10 : null,
  };
}

function gasRiskPanel(gas, decoGas, decoPpLimit, metrics, cnsDay, otuDay, endM, densityMax, prelim, ps) {
  const risks = [];
  const ppb = metrics.maxPpO2BottomBar;
  risks.push({
    title: 'Oxygène (toxicité aiguë)', level: ppb > 1.6 ? 'erreur' : ppb > 1.4 ? 'attention' : 'info',
    detail: `PpO2 fond ≈ ${ppb.toFixed(2)} bar · MOD 1,4 bar = ${Math.max(0, modDepth(gas, 1.4, ps)).toFixed(0)} m, MOD 1,6 bar = ${Math.max(0, modDepth(gas, 1.6, ps)).toFixed(0)} m. ` +
      (ppb > 1.4 ? "Limiter l'effort et ne pas dépasser la MOD (risque convulsif sans signe avant-coureur fiable)." : 'Rester sous la MOD de travail 1,4 bar.'),
  });
  risks.push({
    title: 'Oxygène (CNS / pulmonaire)', level: cnsDay > 100 ? 'erreur' : (cnsDay > 80 || otuDay > 615) ? 'attention' : 'info',
    detail: `Horloge CNS estimée : plongée ${metrics.cnsPercentDive.toFixed(0)} %, jour ≈ ${cnsDay.toFixed(0)} % (seuil 100 %) · OTU plongée ${metrics.otuDive.toFixed(0)}, jour ≈ ${otuDay.toFixed(0)} (repère pulmonaire 615/jour). Estimation NOAA, sans crédit de récupération en surface.`,
  });
  risks.push({
    title: 'Azote (narcose)', level: endM > 40 ? 'attention' : 'info',
    detail: `END ≈ ${endM.toFixed(0)} m pour ${prelim.maxDepth.toFixed(0)} m réels (gaz : FN2 ${(gas.fn2 * 100).toFixed(0)} %). ` +
      (endM > 40 ? 'Narcose marquée : plan simplifié, tâches critiques limitées.' : endM > 30 ? 'Narcose modérée à prévoir.' : 'Narcose limitée à cette profondeur avec ce gaz.'),
  });
  risks.push({
    title: 'Densité / CO2', level: densityMax > 6.0 ? 'attention' : 'info',
    detail: `Densité max ≈ ${densityMax.toFixed(1)} g/L (repère 6 g/L). ` +
      (densityMax > 6.0 ? 'Effort respiratoire élevé : risque de rétention de CO2, surtout avec effort/courant.' : 'Densité contenue : travail respiratoire acceptable.'),
  });
  if (gas.fo2 < 0.21) {
    const ppSurf = gas.fo2 * ps;
    risks.push({
      title: 'Hypoxie en surface', level: ppSurf < 0.16 ? 'erreur' : 'attention',
      detail: `PpO2 en surface ≈ ${ppSurf.toFixed(2)} bar. Gaz respirable (PpO2 ≥ 0,21) seulement vers ${minDepthForPpo2(gas, 0.21, ps).toFixed(0)} m : gaz de voyage oxygéné requis pour la mise à l'eau et les débuts de plongée.`,
    });
  }
  if (gas.fhe > 0.001) {
    risks.push({
      title: 'Hélium (spécificités)', level: 'info',
      detail: `FHe ${(gas.fhe * 100).toFixed(0)} % : réduit narcose et densité, mais pertes thermiques accrues (intégrées au score froid), voix déformée (communications prévues), HPNS aux très grandes profondeurs, coût et logistique. Hors domaine MADECO (air/nitrox) : formation trimix requise.`,
    });
  }
  if (decoGas) {
    risks.push({
      title: 'Gaz de décompression', level: 'info',
      detail: `${decoGas.name} (O2 ${(decoGas.fo2 * 100).toFixed(0)} %${decoGas.fhe ? ', He ' + (decoGas.fhe * 100).toFixed(0) + ' %' : ''}) : bascule à PpO2 ≤ ${decoPpLimit} bar, soit ≈ ${Math.max(0, (decoPpLimit / decoGas.fo2 - ps) / 0.1).toFixed(0)} m` +
        (prelim.ascent.decoGasUsed ? `, utilisée à ≈ ${prelim.ascent.gasSwitchDepth.toFixed(0)} m sur ce plan.` : ' (non utilisée sur ce profil).') +
        ' Ne jamais respirer ce gaz plus profond que la bascule.',
    });
  }
  return risks;
}

function deriveDayCounters(prevDives, prevResults, manual = {}, ctx = {}) {
  const n = prevDives.length;
  const siOf = (i) => (ctx.effectiveSi && ctx.effectiveSi[i] !== undefined && ctx.effectiveSi[i] !== null) ? +ctx.effectiveSi[i] : (+prevDives[i].siAfterMin || 0);
  // Groupe du jour courant : plongées précédentes reliées à la plongée planifiée
  // par des intervalles < 12 h (même convention que isSuccessiveDay).
  let trailing = 0, decoTrailing = 0;
  if (n && siOf(n - 1) < 720) {
    let i = n - 1;
    while (true) {
      trailing++;
      if (prevResults[i] && prevResults[i].ascent.stops.length) decoTrailing++;
      if (i === 0 || siOf(i - 1) >= 720) break;
      i--;
    }
  }
  let groupsPrev = 0;
  for (let i = 0; i < n; i++) {
    if (i === 0 || siOf(i - 1) >= 720) groupsPrev++;
  }
  const plannedNewGroup = n === 0 || siOf(n - 1) >= 720;
  const derivedConsec = n === 0 ? 1 : groupsPrev + (plannedNewGroup ? 1 : 0);
  const derivedHours = (n > 0 && plannedNewGroup) ? siOf(n - 1) / 60 : null;
  const manualHours = (manual.hoursSinceLastYesterday === null || manual.hoursSinceLastYesterday === undefined || manual.hoursSinceLastYesterday === '') ? null : +manual.hoursSinceLastYesterday;
  const hasChain = n > 0;
  // Mode calendrier : si la plongée planifiée et au moins une précédente sont
  // datées, les compteurs du jour viennent des dates de mise à l'eau.
  let calendar = null;
  const planStartDT = ctx.planStartDT || null;
  const starts = ctx.starts || [];
  if (planStartDT && starts.some(Boolean)) {
    const planDay = ymdLocal(planStartDT);
    let calDives = 0, calDeco = 0;
    starts.forEach((st, i) => {
      if (st && ymdLocal(st) === planDay) { calDives++; if (prevResults[i] && prevResults[i].ascent.stops.length) calDeco++; }
    });
    const dateSet = new Set(starts.filter(Boolean).map(ymdLocal));
    let streak = 1;
    const cursor = new Date(planStartDT.getFullYear(), planStartDT.getMonth(), planStartDT.getDate());
    while (true) {
      cursor.setDate(cursor.getDate() - 1);
      if (!dateSet.has(ymdLocal(cursor))) break;
      streak++;
    }
    let calHours = null;
    if (calDives === 0) {
      let lastDated = -1;
      starts.forEach((st, i) => { if (st) lastDated = i; });
      if (lastDated === n - 1 && ctx.exits && ctx.exits[lastDated]) calHours = (planStartDT - ctx.exits[lastDated]) / 3600000;
    }
    calendar = {
      active: true,
      divesTodayDone: calDives,
      decoTodayDone: calDeco,
      consecutiveDays: streak,
      hoursSinceLastYesterday: calDives === 0 ? calHours : null,
    };
  }
  if (calendar) {
    return {
      divesTodayDone: calendar.divesTodayDone,
      decoTodayDone: calendar.decoTodayDone,
      consecutiveDays: Math.max(calendar.consecutiveDays, +manual.consecutiveDays || 1),
      hoursSinceLastYesterday: calendar.hoursSinceLastYesterday,
      siSinceLastMin: n ? siOf(n - 1) : (manual.siSinceLastMin ?? null),
      derived: { divesTodayDone: trailing, decoTodayDone: decoTrailing, consecutiveDays: derivedConsec, hoursSinceLastYesterday: derivedHours },
      calendar,
    };
  }
  return {
    // Chaîne présente : compteurs uniquement déduits de la chaîne (sinon une
    // valeur auto-remplie resterait collée après suppression d'une ligne).
    // Sans chaîne détaillée : saisie manuelle.
    divesTodayDone: hasChain ? trailing : (+manual.divesTodayDone || 0),
    decoTodayDone: hasChain ? decoTrailing : (+manual.decoTodayDone || 0),
    // Jours consécutifs : la chaîne peut être partielle (ex. jour courant seul),
    // la valeur manuelle reste donc plancher du calcul.
    consecutiveDays: Math.max(derivedConsec, +manual.consecutiveDays || 1),
    hoursSinceLastYesterday: trailing > 0 ? null : (derivedHours !== null ? derivedHours : manualHours),
    siSinceLastMin: n ? siOf(n - 1) : (manual.siSinceLastMin ?? null),
    derived: { divesTodayDone: trailing, decoTodayDone: decoTrailing, consecutiveDays: derivedConsec, hoursSinceLastYesterday: derivedHours },
    calendar: null,
  };
}

function plan(req) {
  const gfLow = +req.gfLow || 85, gfHigh = +req.gfHigh || 85;
  const gas = req.gas ? coerceGas(req.gas)
    : (req.fo2 !== undefined || req.fhe !== undefined) ? makeGas(req.gasName || 'Personnalisé', +(req.fo2 ?? 0.21), +(req.fhe || 0))
    : AIR;
  const decoGas = req.decoGas ? coerceGas(req.decoGas) : null;
  const decoPpLimit = +req.decoPpLimit || 1.6;
  const ascentRate = +req.ascentRate || 10, descentRate = +req.descentRate || 18;
  const slowLast3 = req.slowLast3 !== false, ps = +req.pSurface || P_SURFACE;
  const safetyStop = req.safetyStop !== false, extendLast = req.extendLastStopMin ?? 5;
  const prevDives = req.prevDives || [], mode = req.mode || 'carre', segments = req.segments || [];
  let depth, bottom;
  if (mode === 'carre') { depth = +req.depth || 0; bottom = +req.bottomMin || 0; }
  else { depth = segments.reduce((m, s) => Math.max(m, +s[0]), 0); bottom = segments.reduce((s, x) => s + (+x[1]), 0); }

  const planStartDT = parseLocalDT(req.planDatetime);
  const dateIssues = [];
  if (req.planDatetime && !planStartDT) dateIssues.push({ severity: 'attention', ref: 'dates', message: `Date/heure planifiée invalide ignorée : ${req.planDatetime}` });
  const chain = simulatePrevChain(prevDives, { gfLow, gfHigh, ascentRate, descentRate, slowLast3, ps }, planStartDT);
  const tissues0 = chain.tissues; const lastSi = chain.lastSi; const prevResults = chain.results;
  const prevComputed = chain.computed;
  dateIssues.push(...chain.issues);

  const opts = { gfLow, gfHigh, ascentRate, slowLast3, safetyStop, extendLastStopMin: extendLast, pSurface: ps, decoGas, decoPpLimit };
  function runAt(d, b) {
    if (mode === 'carre') return simulateSquare(d, b, tissues0, gas, descentRate, opts);
    return simulateDive(multilevelLegs(segments.map(s => [+s[0], +s[1]]), gas, descentRate, 10), tissues0, { ...opts, gas });
  }
  const prelim = runAt(depth, bottom);
  const stopsMinutes = prelim.ascent.stops.reduce((s, [, m]) => s + m, 0);
  const dayCounters = deriveDayCounters(prevDives, prevResults, req, { planStartDT, starts: chain.starts, exits: chain.exits, effectiveSi: chain.computed.map(c => c.siAfterMin) });
  const risk = evaluateRisk({ ...req, fhe: req.fhe ?? gas.fhe, divesTodayDone: dayCounters.divesTodayDone, decoTodayDone: dayCounters.decoTodayDone, consecutiveDays: dayCounters.consecutiveDays }, { runtimeMin: prelim.totalRuntime, stopsMinutes });
  const policy = risk.policy;
  const hasDeco = prelim.ascent.stops.length > 0;
  let ndlAtEnd = null;
  if (depth > 0) ndlAtEnd = hasDeco ? 0 : ndlRemaining(prelim.tissuesAtBottomEnd, prelim.endDepth, gfLow, gfHigh, gas, ps);
  let ndlMaxBottom = null;
  if (mode === 'carre') ndlMaxBottom = maxBottomNoDeco(depth, tissues0, gfLow, gfHigh, { gas, descentRate, pSurface: ps });

  const alerts = [];
  for (const iss of dateIssues) alerts.push(alert(iss.severity, iss.ref, iss.message));
  if (depth > 60) alerts.push(alert('erreur', 'MADECO §3.2', `Profondeur ${depth} m > 60 m : hors du domaine du manuel MADECO (≤ 60 m, TTS ≤ 25 min).`));
  if (prelim.ttsMandatory > 25 + 1e-9) alerts.push(alert('erreur', 'MADECO §3.2', `TTS obligatoire ${prelim.ttsMandatory.toFixed(1)} min > 25 min : hors du domaine MADECO. Réduisez profondeur/temps de fond.`));
  if (!(gfLow >= 85 && gfLow <= 90 && gfLow === gfHigh)) alerts.push(alert('attention', 'MADECO §4.1.3', `GF ${gfLow}/${gfHigh} : le MADECO recommande GF bas = GF haut entre 85 % et 90 %. Vérifiez la compatibilité avec la palanquée (§4.2).`));
  if (gfLow < gfHigh - 1e-9) alerts.push(alert('info', 'MADECO §4.1.1', 'GF bas < GF haut : le 1er palier sera plus profond. Le MADECO recommande de ne pas activer les paliers profonds pour l’air/nitrox ≤ 60 m.'));
  if (ascentRate > 10) alerts.push(alert('attention', 'MADECO §6.3.1', `Vitesse de remontée ${ascentRate} m/min > 10 m/min (référence par défaut du MADECO).`));
  if (policy.cancel) alerts.push(alert('erreur', 'MADECO §5.3/§6.5', 'Risque critique (fatigue/stress/santé) : annuler la plongée.'));
  if (!policy.decoAllowed && risk.level === 'eleve') {
    alerts.push(alert('attention', 'MADECO §6.5', 'Risque froid/fatigue élevé : plongée NoDeco uniquement recommandée (limiter temps et paliers, §6.5).'));
    if (hasDeco) alerts.push(alert('erreur', 'risque', 'Le profil demandé impose des paliers alors que le niveau de risque élevé les déconseille : voir le plan ajusté ci-dessous.'));
  }
  if (risk.level === 'modere') alerts.push(alert('attention', 'MADECO §6.5', 'Conditions modérées : limiter le temps de plongée et la durée des paliers, marge NDL portée à 10 min' + (mode === 'carre' ? ' (voir le plan ajusté ci-dessous).' : ' : raccourcissez les segments (surtout les plus profonds) pour repasser sous ces limites.')));

  const successive = isSuccessiveDay(prevDives) || dayCounters.divesTodayDone > 0;
  const decoTodayDone = dayCounters.decoTodayDone;
  const siRef = dayCounters.siSinceLastMin;
  if (dayCounters.consecutiveDays >= 5) alerts.push(alert('attention', 'MADECO §5.2', `${dayCounters.consecutiveDays} jours consécutifs : insérer 1 jour de repos par 5 jours de plongée.`));
  if (req.computerChangedLt24h) alerts.push(alert('erreur', 'MADECO §6.2', 'Changement d’ordinateur il y a moins de 24 h : attendre 24 h avant de plonger avec le nouvel ordinateur.'));
  if (successive) {
    alerts.push(alert('info', 'MADECO §5.2', 'Plongée successive (sur-saturation résiduelle à la mise à l’eau, confirmée par la simulation des plongées précédentes).'));
    if (siRef !== null && siRef !== undefined && siRef !== '') {
      const si = +siRef;
      if (hasDeco) {
        if (decoTodayDone >= 2) alerts.push(alert('erreur', 'MADECO §5.2', 'Plongées successives à décompression : maximum 2 par jour.'));
        const need = req.intensiveStage ? 240 : 180;
        if (si < need) alerts.push(alert('attention', 'MADECO §5.2', `Intervalle de surface de ${si} min < ${need} min requis avant une plongée successive à décompression${req.intensiveStage ? ' (stage intensif).' : '.'}`));
      } else if (si < 120) {
        alerts.push(alert('attention', 'MADECO §5.2', `Intervalle de surface de ${si} min < 120 min pour une successive NoDeco. Un schéma « double tank » (< 2 h) est accidentogène : NDL > 10 min, profondeur limitée, nitrox si breveté.`));
      }
    } else {
      alerts.push(alert('attention', 'MADECO §5.2', 'Plongées successives déclarées sans intervalle de surface renseigné : compléter pour vérifier les minima (2 h NoDeco / 3-4 h déco).'));
    }
  }
  if (dayCounters.hoursSinceLastYesterday !== null && dayCounters.hoursSinceLastYesterday !== undefined && dayCounters.hoursSinceLastYesterday !== '') {
    const h = +dayCounters.hoursSinceLastYesterday;
    if (h < 12) alerts.push(alert('attention', 'MADECO §5.2', `Seulement ${Math.round(h * 10) / 10} h depuis la dernière plongée de la veille : prévoir 12 h entre la dernière plongée de la veille et la 1re du jour.`));
  }
  if (req.buddyTtsMax !== null && req.buddyTtsMax !== undefined && req.buddyTtsMax !== '') {
    const diff = Math.abs(+req.buddyTtsMax - prelim.ttsMandatory);
    if (diff > 5) alerts.push(alert('attention', 'MADECO §4.2', `TTS du binôme/palanquée différent de ${diff.toFixed(1)} min (> 5 min) : décompression jugée incompatible, adapter profondeurs/temps ou composition.`));
    else alerts.push(alert('info', 'MADECO §4.2', 'TTS compatible avec la palanquée (écart ≤ 5 min).'));
  }
  if (mode === 'multiniveaux' && segments.length) {
    const pts = segments.map(s => +s[0]);
    for (let i = 1; i < pts.length; i++) {
      if (pts[i] > pts[i - 1] + 5 && Math.max(...pts.slice(0, i)) - Math.min(...pts.slice(0, i)) >= 10) {
        alerts.push(alert('attention', 'MADECO §5.1', 'Redescente significative en fin de plongée détectée : atteindre la profondeur max en début de plongée, ne pas redescendre en fin de plongée, éviter les « yoyos ».')); break;
      }
    }
    const dirs = [];
    for (let i = 1; i < pts.length; i++) if (Math.abs(pts[i] - pts[i - 1]) > 3) dirs.push(pts[i] - pts[i - 1]);
    let changes = 0; for (let i = 1; i < dirs.length; i++) if (dirs[i - 1] * dirs[i] < 0) changes++;
    if (changes >= 2) alerts.push(alert('attention', 'MADECO §5.1', 'Profil en « yoyos » détecté : à éviter (profil multiniveau descendant ou carré).'));
  }

  /* --- Gaz : métriques et risques spécifiques --- */
  const gmetrics = gasMetrics(prelim.timeline, ps);
  let cnsDay = gmetrics.cnsPercentDive, otuDay = gmetrics.otuDive;
  for (let i = prevResults.length - 1; i >= 0; i--) {
    if (dayCounters.calendar && dayCounters.calendar.active) {
      const st = chain.starts[i];
      if (!st || ymdLocal(st) !== ymdLocal(planStartDT)) continue;
    } else {
      const siAfter = prevComputed[i] ? prevComputed[i].siAfterMin : (+prevDives[i].siAfterMin || 0);
      if (siAfter >= 720) break;
    }
    const pm = gasMetrics(prevResults[i].timeline, ps);
    cnsDay += pm.cnsPercentDive; otuDay += pm.otuDive;
  }
  const endM = equivalentNarcoticDepth(depth, gas, ps);
  const densityMax = gmetrics.maxDensityGPerL;
  const ppBottom = gmetrics.maxPpO2BottomBar;
  if (gas.fhe > 0.001) alerts.push(alert('attention', 'gaz/hélium', `Mélange à l'hélium (${gas.name} : O2 ${(gas.fo2 * 100).toFixed(0)} %, He ${(gas.fhe * 100).toFixed(0)} %) : hors du domaine MADECO (air/nitrox uniquement, §1.1/§3.2). Calcul ZH-L16C hélium à titre de planification — formation trimix/héliox, procédures et gaz de voyage requis.`));
  if (gas.fo2 >= 0.99) alerts.push(alert('attention', 'gaz/O2', "Oxygène pur en gaz de fond : réservé à la décompression peu profonde. À profondeur, la PpO2 dépasse très vite les limites (voir MOD)."));
  if (ppBottom > 1.6) alerts.push(alert('erreur', 'gaz/O2', `PpO2 au fond ${ppBottom.toFixed(2)} bar > 1,6 bar : limite de contingence dépassée (risque convulsif). MOD (1,4 bar) = ${modDepth(gas, 1.4, ps).toFixed(0)} m, MOD (1,6 bar) = ${modDepth(gas, 1.6, ps).toFixed(0)} m.`));
  else if (ppBottom > 1.4) alerts.push(alert('attention', 'gaz/O2', `PpO2 au fond ${ppBottom.toFixed(2)} bar > 1,4 bar (limite usuelle de travail en plongée de loisir). MOD (1,4 bar) = ${Math.max(0, modDepth(gas, 1.4, ps)).toFixed(0)} m.`));
  if (decoGas && prelim.ascent.decoGasUsed) {
    let ppDecoMax = 0;
    for (const leg of prelim.timeline) {
      if (Math.abs(leg.gas.fo2 - decoGas.fo2) < 1e-9 && Math.abs(leg.gas.fhe - decoGas.fhe) < 1e-9) {
        ppDecoMax = Math.max(ppDecoMax, ppO2(Math.max(leg.ds, leg.de), leg.gas, ps));
      }
    }
    if (ppDecoMax > decoPpLimit + 0.1) alerts.push(alert('attention', 'gaz/déco', `PpO2 respirée sur le gaz de déco ${ppDecoMax.toFixed(2)} bar > limite de bascule ${decoPpLimit} bar (bascule trop profonde ou arrondi de simulation).`));
  }
  if (gas.fhe > 0.001 && !decoGas && hasDeco) alerts.push(alert('info', 'gaz/déco', "Mélange à l'hélium sans gaz de décompression : décompression sur gaz de fond très longue (gradient d'off-gassing faible en fin de remontée). Envisagez un nitrox/oxygène de déco avec bascule à la profondeur autorisée."));
  if (cnsDay > 100) alerts.push(alert('erreur', 'gaz/O2 CNS', `Horloge CNS estimée du jour ≈ ${cnsDay.toFixed(0)} % > 100 % (plongée courante ${gmetrics.cnsPercentDive.toFixed(0)} %, sans crédit de récupération en surface). Réduisez PpO2/durée ou rallongez l'intervalle.`));
  else if (cnsDay > 80) alerts.push(alert('attention', 'gaz/O2 CNS', `Horloge CNS estimée du jour ≈ ${cnsDay.toFixed(0)} % (seuil de prudence 80 %) : surveillez cumul et intervalles de surface.`));
  if (otuDay > 615) alerts.push(alert('attention', 'gaz/O2 OTU', `OTU cumulés du jour ≈ ${otuDay.toFixed(0)} > 615 : repère de toxicité pulmonaire pour une exposition continue — envisagez repos oxygène / réduire l'exposition.`));
  if (endM > 40) alerts.push(alert('attention', 'gaz/narcose', `Profondeur équivalente narcotique (END) ≈ ${endM.toFixed(0)} m > 40 m : narcose marquée attendue (tâches complexes dégradées).`));
  else if (endM > 30) alerts.push(alert('info', 'gaz/narcose', `END ≈ ${endM.toFixed(0)} m : narcose présente — simplification du plan et buddy vigilant conseillés.`));
  if (densityMax > 6.0) alerts.push(alert('attention', 'gaz/densité', `Densité du gaz au fond ≈ ${densityMax.toFixed(1)} g/L > 6 g/L : effort respiratoire accru, risque de rétention de CO2 (maux de tête, essoufflement). Réduire la profondeur ou passer à un mélange moins dense (hélium).`));
  if (gas.fo2 < 0.21) {
    const ppSurf = gas.fo2 * ps, dMin = minDepthForPpo2(gas, 0.21, ps);
    if (ppSurf < 0.16) alerts.push(alert('erreur', 'gaz/hypoxie', `Gaz hypoxique en surface (PpO2 ${ppSurf.toFixed(2)} bar < 0,16) : ne jamais le respirer en surface/peu profond. Respirable (PpO2 ≥ 0,21) seulement à partir de ≈ ${dMin.toFixed(0)} m — gaz de voyage indispensable.`));
    else if (ppSurf < 0.19) alerts.push(alert('attention', 'gaz/hypoxie', `PpO2 en surface ≈ ${ppSurf.toFixed(2)} bar : gaz pauvre en O2, à éviter en surface. PpO2 ≥ 0,21 bar seulement vers ${dMin.toFixed(0)} m.`));
  }
  if (gas.fhe >= 0.25) alerts.push(alert('info', 'gaz/hélium', 'Hélium : conduction thermique élevée (sensation de froid accrue, intégrée au score froid), voix déformée (communications à prévoir), risque HPNS aux très grandes profondeurs et coût/logistique.'));
  if (decoGas) {
    if (decoGas.fhe > 0.001) alerts.push(alert('attention', 'gaz/déco', `Gaz de déco contenant de l'hélium (${decoGas.name}) : déconseillé en décompression (ralentit l'off-gassing, risque de diffusion isobare contre-). Choisissez un nitrox/oxygène sans hélium.`));
    if (decoGas.fo2 <= gas.fo2 && decoGas.fhe === 0) alerts.push(alert('info', 'gaz/déco', `Le gaz de déco ${decoGas.name} n'est pas plus oxygéné que le gaz de fond (${gas.name}) : bascule sans bénéfice de décompression attendu.`));
    if (prelim.ascent.decoGasUsed) alerts.push(alert('info', 'gaz/déco', `Bascule vers ${decoGas.name} à ≈ ${prelim.ascent.gasSwitchDepth.toFixed(0)} m (PpO2 ≤ ${decoPpLimit} bar). Ne jamais respirer ce gaz plus profond.`));
    else alerts.push(alert('info', 'gaz/déco', `Gaz de déco ${decoGas.name} non utilisé sur ce profil (bascule théorique à ≈ ${Math.max(0, (decoPpLimit / decoGas.fo2 - ps) / 0.1).toFixed(0)} m non atteinte pendant les paliers).`));
  }

  const rmv = +req.rmvLMin || 15, tankL = +req.tankLitres || 12, tankStart = +req.tankStartBar || 200;
  const consumed = gasConsumed(prelim.timeline, rmv, ps);
  const endBar = tankStart - consumed / tankL;
  const reserveBar = +req.reserveBar ?? 50;
  if (endBar < reserveBar) {
    const usable = Math.max(0, (tankStart - reserveBar) * tankL);
    alerts.push(alert('attention', 'autonomie', `Autonomie estimée insuffisante : besoin ≈ ${Math.round(consumed)} L surface pour ${Math.round(consumed - usable)} L de trop par rapport au disponible jusqu’à la réserve de ${reserveBar} bar (${Math.round(usable)} L ; RMV=${rmv} L/min, bouteille ${tankL} L à ${tankStart} bar). Le TTS max et la réserve d’air doivent être compatibles (MADECO §4.3.2).`));
  }
  if (hasDeco && (+req.waterTempC || 15) < 12) alerts.push(alert('attention', 'MADECO §6.5', 'Paliers en eau froide : vérifier que la durée totale est acceptable avec la protection portée ; prévoir un bout/abri pour les paliers si possible.'));

  let suggested = null;
  if (mode === 'carre' && depth > 0 && !policy.cancel) {
    let depthRec = depth;
    if (policy.depthCapM > 0) depthRec = Math.min(depthRec, policy.depthCapM);
    if (policy.depthReductionM > 0) depthRec = Math.min(depthRec, depth - policy.depthReductionM);
    let modCap = null;
    if (gas.fo2 > 0.21) { modCap = Math.floor(Math.max(0, modDepth(gas, 1.4, ps))); depthRec = Math.min(depthRec, modCap); }
    depthRec = Math.max(0, depthRec);
    const limOpts = { gas, descentRate, ascentRate, slowLast3, pSurface: ps, decoGas, decoPpLimit };
    function limitBottomAt(d) {
      if (!policy.decoAllowed) return maxBottomWithMargin(d, tissues0, policy.ndlMargin, gfLow, gfHigh, limOpts);
      if (prelim.ttsMandatory > policy.ttsCap + 1e-9 && d === depth) return maxBottomForTTS(d, tissues0, policy.ttsCap, gfLow, gfHigh, limOpts);
      if (!hasDeco && ndlAtEnd !== null && ndlAtEnd < policy.ndlMargin) return maxBottomWithMargin(d, tissues0, policy.ndlMargin, gfLow, gfHigh, limOpts);
      if (d !== depth && policy.ttsCap > 0) return maxBottomForTTS(d, tissues0, policy.ttsCap, gfLow, gfHigh, limOpts);
      return bottom;
    }
    let bottomRec = bottom;
    if (depthRec !== depth || !policy.decoAllowed || prelim.ttsMandatory > policy.ttsCap + 1e-9 || (!hasDeco && ndlAtEnd !== null && ndlAtEnd < policy.ndlMargin)) {
      const lim = limitBottomAt(depthRec);
      bottomRec = Number.isFinite(lim) ? Math.min(bottom, Math.floor(lim)) : bottom;
      bottomRec = Math.max(0, bottomRec);
    }
    if (depthRec !== depth || bottomRec !== Math.floor(bottom)) {
      const rRec = depthRec > 0 ? runAt(depthRec, bottomRec) : null;
      suggested = {
        depth: depthRec, bottomMin: bottomRec,
        reason: `Risque ${risk.levelLabel.toLowerCase()} (score ${risk.score}) : ${!policy.decoAllowed ? `plongée NoDeco, marge NDL ${policy.ndlMargin} min` : `TTS max ${policy.ttsCap} min, marge NDL ${policy.ndlMargin} min`}, profondeur conseillée ≤ ${depthRec} m` +
          (modCap !== null && modCap < depth ? ` (plafonnée à la MOD 1,4 bar du gaz : ${modCap.toFixed(0)} m)` : '') + '.',
        result: serializeDive(rRec),
      };
    }
  }

  const isDecoOrSucc = hasDeco || successive || decoTodayDone > 0;
  const flightDelayHours = isDecoOrSucc ? 24 : 12;
  const flightReadyDatetime = planStartDT ? formatLocalDT(new Date(planStartDT.getTime() + prelim.totalRuntime * 60000 + flightDelayHours * 3600000)) : null;
  const plannedExitDatetime = planStartDT ? formatLocalDT(new Date(planStartDT.getTime() + prelim.totalRuntime * 60000)) : null;
  const sat = saturatedTissues(ps);
  const residualExcess = prevDives.length ? Math.max(...tissues0.map((t, i) => (t[0] + t[1]) - (sat[i][0] + sat[i][1]))) : 0;
  const gasDict = (g) => g ? { name: g.name, fo2Percent: Math.round(g.fo2 * 1000) / 10, fhePercent: Math.round(g.fhe * 1000) / 10, fn2Percent: Math.round(g.fn2 * 1000) / 10 } : null;
  const risks = gasRiskPanel(gas, decoGas, decoPpLimit, gmetrics, cnsDay, otuDay, endM, densityMax, prelim, ps);
  return {
    mode, requested: { depth, bottomMin: bottom, fo2: gas.fo2, fhe: gas.fhe, gas: gasDict(gas), gfLow, gfHigh, segments: mode === 'multiniveaux' ? segments : null },
    result: serializeDive(prelim),
    ndlRemainingAtEndMin: ndlAtEnd !== null && Number.isFinite(ndlAtEnd) ? Math.round(ndlAtEnd * 10) / 10 : null,
    ndlMaxBottomMinAtDepth: ndlMaxBottom !== null && Number.isFinite(ndlMaxBottom) ? Math.round(ndlMaxBottom * 10) / 10 : null,
    risk: { score: risk.score, level: risk.level, levelLabel: risk.levelLabel, fatiguePts: risk.fatiguePts, coldPts: risk.coldPts, effortPts: risk.effortPts, contextPts: risk.contextPts, breakdown: risk.breakdown, redFlags: risk.redFlags },
    policy, suggested, dayCounters, isDeco: hasDeco, isSuccessive: successive,
    flightDelayHours,
    flightReadyDatetime,
    plannedExitDatetime,
    prevComputed,
    prevResults: prevResults.map(r => ({ depth: r.maxDepth, bottomMin: r.bottomTimeAtMax })),
    residualMaxExcessBar: Math.round(residualExcess * 1000) / 1000,
    tissuesAtStartBar: tissues0.map(([n, h]) => [Math.round(n * 1000) / 1000, Math.round(h * 1000) / 1000]),
    gas: {
      consumedLitresSurface: Math.round(consumed), estimatedEndBar: Math.round(endBar),
      tankLitres: tankL, tankStartBar: tankStart, rmvLMin: rmv, reserveBar,
      bottomGas: gasDict(gas), decoGas: gasDict(decoGas), decoPpLimitBar: decoPpLimit,
      decoGasUsed: !!prelim.ascent.decoGasUsed,
      gasSwitchDepthM: prelim.ascent.gasSwitchDepth !== null && prelim.ascent.gasSwitchDepth !== undefined ? Math.round(prelim.ascent.gasSwitchDepth * 10) / 10 : null,
      ppO2AtMaxDepth: Math.round(ppO2(depth, gas, ps) * 100) / 100,
      mod14BarM: Math.round(modDepth(gas, 1.4, ps)),
      mod16BarM: Math.round(modDepth(gas, 1.6, ps)),
      endM: Math.round(endM), densityAtMaxDepthGPerL: Math.round(gasDensity(depth, gas, ps) * 10) / 10,
      metrics: gmetrics,
      cnsPercentDayEstimate: Math.round(cnsDay * 10) / 10,
      otuDayEstimate: Math.round(otuDay),
      risks,
    },
    alerts,
  };
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {
    HALF_TIMES_N2, HALF_TIMES_HE, A_N2, B_N2, A_HE, B_HE, pressureAt, saturatedTissues,
    applyLeg, applyLegs, surfaceInterval, ceilingDepth, squareLegs, multilevelLegs,
    generateAscent, simulateDive, simulateSquare, ndlRemaining, maxBottomNoDeco,
    maxBottomForTTS, maxBottomWithMargin, gasConsumed, modDepth, ppO2,
    equivalentNarcoticDepth, gasDensity, minDepthForPpo2, cnsRatePerMin, otuRatePerMin, gasMetrics,
    makeGas, coerceGas, GAS_CATALOG, AIR,
    evaluateRisk, buildInitialTissues, simulatePrevDive, simulatePrevChain, deriveDayCounters, parseLocalDT, formatLocalDT, isSuccessiveDay, plan, serializeDive,
  };
}
