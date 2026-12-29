# Planificateur de plongée — ZH-L16C / MADECO LIFRAS 2025

Planificateur de plongée **air, nitrox, trimix, héliox et oxygène de décompression** (les mélanges
à l'hélium sont calculés mais signalés hors domaine MADECO) tenant compte de la profondeur, du temps de fond,
du **temps total de remontée (TTS)**, des **paliers**, de la **NDL**, des plongées précédentes
(répétitives simulées compartiment par compartiment), des règles **MADECO LIFRAS (édition 2025)**,
ainsi que du **froid** et de la **fatigue** — ces deux derniers facteurs étant absents de tout
algorithme de décompression, ils sont traités par une couche de risque heuristique, transparente
et ajustable, au-dessus du modèle.

> **Avertissement.** Outil de planification et d'enseignement. Ne remplace ni un ordinateur de
> plongée validé et entretenu, ni une formation, ni l'avis d'un moniteur ou d'un médecin.
> En plongée, on suit son ordinateur (après planification statique de palanquée) et sa formation.

## Quel algorithme ? Réponse courte

**Bühlmann ZH-L16C + Gradient Factors, réglé GF bas = GF haut = 85/85 par défaut** (curseur 85–90 %),
vitesse de remontée 10 m/min (derniers 3 m ralentis si activé), paliers par tranches de 3 m,
palier de sécurité 5 min à 5 m en NoDeco, prolongement de 5 min du dernier palier en déco.

### Pourquoi pas autre chose ?

| Famille | Principe | Multiniveaux | Répétitives | Position du MADECO / limites |
|---|---|---|---|---|
| **ZH-L16C (« C » = ordinateurs)** | 16 compartiments parallèles, M-values `a,b` de Bühlmann (1995) | Oui, natif (cinétique continue, équation de Schreiner) | Oui, tissus continus (pas de « groupes ») | C'est l'algorithme de la majorité des ordinateurs air/nitrox. Le MADECO encadre son usage (réglages, §4) sans imposer de modèle propriétaire. |
| **ZH-L16C + Gradient Factors** | Même cinétique ; les plafonds sont réduits à GF % de la M-value (surface = GF haut, 1er palier = GF bas) | Oui | Oui | **Recommandation MADECO §4.1.3 : GF bas = GF haut entre 85 % et 90 %.** Des GF très bas (type 30/70, hérités du trimix) créent des paliers profonds déconseillés §4.1.1 pour l'air/nitrox ≤ 60 m (étude NEDU 2011 : davantage d'ADD avec deep stops sur ce type de profil), séparent la palanquée aux paliers, consomment la réserve d'air et allongent le froid aux paliers. L'étude RAND/De Ridder et al. 2023 (citée par le MADECO) rappelle qu'un réglage plus conservateur n'est pas automatiquement plus sûr. |
| Tables carrées (MN90, US Navy, tables LIFRAS historiques) | Temps profonds → paliers prédéfinis, profils carrés | Non (ou approximations « équivalent carré ») | Groupes de répétition grossiers | Format de formation/table de secours utile, mais incompatibles avec la gestion dynamique NDL/TTS exigée par le MADECO §4.3 et avec les ordinateurs de la palanquée (§4.2). |
| Modèles « bulles » (VPM-B, RGBM) | Modélisation de la phase gazeuse, sphères/réduction de gradient | Oui | Oui | Plus conservateurs sur certains profils, paliers plus profonds/longs : à éviter en palanquée mixte non formée à ces modèles (divergence des TTS > 5 min, §4.2), et hors du cadre « air/nitrox ≤ 60 m, TTS ≤ 25 min » du MADECO. |
| DCIEM / USN tables | Tables militaires | Limité | Oui (procédures) | Références historiques/militaires, pas l'écosystème ordinateur récréatif européen visé par le MADECO. |

**Décision retenue : ZH-L16C (coefficients C de Baker, d'après Bühlmann 1995), GF 85/85 par défaut.**
C'est le modèle que le plongeur retrouvera — aux réglages près — sur la plupart des ordinateurs de
sa palanquée, ce qui rend possible la planification statique du MADECO §4.2 (TTS compatibles à ±5 min).

## Gaz : types et risques spécifiques

Sélecteur de **gaz de fond** (air, EAN28/32/36/40, trimix 21/35, 18/45, 15/60, 12/70, héliox 21/79,
18/82, 16/84, personnalisé O₂/He), **gaz de décompression** optionnel (EAN36/50/80, O₂ pur, personnalisé,
bascule automatique à la PpO₂ limite, défaut 1,6 bar) et gaz propre à chaque plongée précédente.
Pour les mélanges, les tensions N₂ et He sont suivies séparément dans les 16 compartiments et les
coefficients a/b sont pondérés par les tensions tissulaires (formulation de Baker reprise par Subsurface).

| Gaz | Bénéfice principal | Risques spécifiques surveillés par le planificateur |
|---|---|---|
| **Air** | Simple, universel | Narcose (END = profondeur), densité > 6 g/L au-delà d'environ 40 m (effort respiratoire, rétention de CO₂), PpO₂ 1,47 bar à 60 m |
| **Nitrox (EAN28–40…)** | NDL allongée, déco raccourcie, moins de narcose à profondeur donnée | **PpO₂/MOD** (1,4 bar de travail, 1,6 bar de contingence), **horloge CNS** et **OTU** (toxicité pulmonaire) cumulés du jour, analyse du mélange obligatoire avant immersion (procédure, hors moteur) |
| **Trimix (O₂/He/N₂)** | Réduit narcose (END ≪ profondeur) et densité respirée | **Hypoxie en surface** si O₂ < 21 % (gaz de voyage requis, profondeur minimale de respiration calculée), pertes thermiques accrues liées à l'hélium (intégrées au score froid), voix déformée, décompression très longue **sans gaz de déco**, hors domaine MADECO |
| **Héliox (O₂/He)** | Narcose azote quasi nulle, densité très faible | Mêmes points hélium + choix strict de la fraction d'O₂ (hypoxique ou hyperoxique selon profondeur/surface), HPNS aux très grandes profondeurs |
| **Oxygène pur (déco)** | Off-gassing maximal aux paliers shallow | PpO₂ 1,6 bar dès ≈ 6 m, CNS rapide : **jamais en gaz de fond profond** (alerte dédiée), propreté oxygène du matériel (procédure) |

Risques quantifiés pour chaque plan (panneau « Gaz » de l'interface et de la CLI) :
**PpO₂ max au fond et en déco, MOD 1,4/1,6 bar, CNS %** (table NOAA interpolée, cumul du jour sans
crédit de récupération en surface), **OTU** (formule de Wright, repère 615/jour), **END** (narcose,
basée sur le seul N₂), **densité du gaz** (repère 6 g/L, risque CO₂), **PpO₂ en surface** des gaz
hypoxiques, et **profondeur de bascule** du gaz de déco. Le plan ajusté conseille aussi une
profondeur plafonnée à la MOD 1,4 bar pour les gaz de fond suroxygénés.

### Ce que ZH-L16C ne sait pas (et que ce planificateur ajoute)

ZH-L16C ne connaît ni la température, ni la fatigue, ni le sommeil, ni le stress, ni l'effort.
Or le MADECO §5.3 et §6.5 font de ces facteurs des critères d'adaptation, voire d'annulation.
Le planificateur les traduit donc en **marges opérationnelles** (voir § « Couche risque » ci-dessous),
sans prétendre modifier la cinétique des tissus.

## Architecture (3 couches)

```
Entrées : profil (carré ou multiniveaux), gaz, GF, vitesses,
          plongées précédentes + intervalles de surface,
          froid/fatigue/effort, contexte de journée
   │
Couche 1  Décompression ZH-L16C : simulation Schreiner des 16 compartiments,
          plafond GF, NDL, génération des paliers, TTS, consommations.
   │
Couche 2  Conformité MADECO : domaine ≤60 m / TTS ≤25 min, GF 85–90 égaux,
          NDL dynamique ≥ marge, plongées successives, autonomie, vol/altitude…
   │
Couche 3  Risque froid/fatigue (heuristique §5.3/§6.5) → niveau, plafond de TTS,
          marge NDL, profondeur conseillée, interdiction de déco, annulation.
   │
Sorties : plan demandé (paliers, TTS, runtime), alertes sourcées (§ du MADECO),
          plan ajusté conseillé si le profil demandé viole la couche 2/3.
```

## Définitions utilisées (important pour comparer aux ordinateurs)

- **Temps de fond** : minutes passées **à la profondeur max** (hors descente). Le runtime total affiché inclut descente, transits, remontée et paliers.
- **NDL au fond d'un profil carré** : temps de fond maximal (hors descente) avant l'apparition du premier palier selon le **GF bas**. Avec GF 85/85, ce critère coïncide avec le critère « surface » (GF haut).
- **NDL restante** : temps restant à la profondeur actuelle avant le 1er palier (recherche binaire sur les tensions). À 0 min, si le profil impose déjà des paliers, l'interface affiche ce zéro en rouge avec « NDL épuisée — palier obligatoire » ; la NDL maximale reste neutre. En NoDeco, NDL restante < 5 min est rouge (marge MADECO §4.3.1), et une valeur sous la marge personnalisée de prudence peut être orange.
- **TTS** (*time to surface*) : temps de remontée à la vitesse paramétrée **+ paliers obligatoires**, depuis la fin du fond. Le palier de sécurité (NoDeco) et le prolongement du dernier palier (déco) sont **affichés séparément** et exclus du TTS « obligatoire » — les deux valeurs sont données.
- **Paliers** : niveaux de 3 m, durées en minutes entières (minimum 1 min par niveau atteint). Gaz de fond pendant les paliers, sauf **bascule vers le gaz de déco** dès que la profondeur autorisée par sa PpO₂ limite (défaut 1,6 bar) est atteinte pendant la remontée. La bascule est signalée (profondeur, gaz) dans le résultat.
- **Vitesses** : descente 18 m/min, remontée 10 m/min par défaut (référence MADECO §6.3.1), derniers 3 m à moitié vitesse si « ralentir les 3 derniers mètres » est activé (§5.1). Paramétrables.
- **Intervalles de surface** : respirés à l'air, en surface (1,013 bar), désaturation Schreiner exacte à profondeur constante.
- **Froid/fatigue** : score 0–100 **heuristique** (voir tableau plus bas). Il ne s'agit ni d'une probabilité d'accident de décompression, ni d'un diagnostic médical.

## Règles LIFRAS/MADECO implémentées

Source : *MADECO — Commission de l'Enseignement LIFRAS, édition 2025*
(https://nemodiving.be/images/documents/madeco.pdf).

| § | Règle | Implémentation |
|---|---|---|
| 3.2 | Domaine : ≤ 60 m, TTS ≤ 25 min (air/nitrox) | Alerte « erreur » hors domaine |
| 4.1.1 | Pas de paliers profonds (deep stops/PDIS) | Aucun palier profond ajouté ; alerte si GF bas < GF haut |
| 4.1.2 | Pas de paliers « personnalisables » opaques ; adapter le plan à la situation | Conservatisme explicite (marges ci-dessous), pas de coefficient caché |
| 4.1.3 | GF bas = GF haut ∈ [85 %, 90 %] | Défaut 85/85 ; alerte sinon |
| 4.1.4 / 5.1 | Palier de sécurité 5 min à 5 m (NoDeco) ; prolonger le dernier palier de 5 min (déco) | Appliqués par défaut, durées affichées |
| 4.2 | Planification statique : TTS de palanquée compatibles à ±5 min | Champ « TTS du binôme » → alerte si écart > 5 min |
| 4.3.1 | Gestion dynamique NoDeco : NDL ≥ 5 min en permanence | Marge NDL (base 5 min) ; plan ajusté si franchie |
| 4.3.2 | TTS max + réserve d'air compatibles, définis au briefing | Estimation de consommation (RMV paramétrable) + alerte réserve |
| 5.1 | Profil : max en début, pas de redescente en fin, pas de yoyos, ralentir les 3 derniers m | Détection redescente/yoyo (multiniveaux) ; option derniers 3 m |
| 5.2 | Successives : 12 h nuit ; déco ≤ 2/jour, SI ≥ 3 h (4 h stage intensif) ; NoDeco SI ≥ 2 h ; 1 jour de repos / 5 jours | Alertes dédiées (SI lus depuis la chaîne de plongées précédentes ou champ explicite) |
| 5.3 | Conservatisme *choisi selon la situation* ; annuler si fatigue importante/stress | Couche risque ci-dessous |
| 6.2 | Changement d'ordinateur : attendre 24 h | Case dédiée → alerte |
| 6.5 | Mauvaises conditions (effort, froid, houle) : limiter temps/paliers ou annuler ; questions froid | Score froid + check-list §6.5 dans l'interface web |
| 6.6 | Vol/altitude : ≥ 12 h (NoDeco unitaire), ≥ 24 h (déco ou successives) | Délai calculé et affiché |

Non implémentés dans le moteur (procédures à connaître, hors planification) : panne d'ordinateur
(§6.1), remontée trop rapide et interruption de palier (§6.3–6.4) — les alertes de production
rappellent les durées de référence (10 m/min, prolongements 5/10 min selon TTS max en cas d'incident)
sans les appliquer au plan nominal.

## Couche risque froid / fatigue (heuristique, points affichés)

Barème (seuils choisis pour être lisibles et auditables — un moniteur peut recalibrer via
TTS max / marge NDL de base) :

- **Fatigue** (plafonnée à 40) : sommeil (≥8 h:0, 7 h:4, 6 h:8, 5 h:14, 4 h:20, <4 h:28),
  fatigue ressentie ×2, stress ×1, hydratation insuffisante +5, « je ne me sens pas bien » +20.
- **Froid** (plafonné à 40) : température (≥22 °C:0 … <2 °C:30), protection (étanche:0, humide 7 mm:5,
  5 mm:10, fine:18, inadaptée:26), froid à la plongée précédente +12, frissons persistants +10,
  exposition prévue longue (runtime/paliers du plan préliminaire) +0 à +15.
- **Effort/courant** : 0 / 4 / 10. **Contexte** : ≥5 jours consécutifs +6, déjà 2 plongées +5,
  déjà 1 plongée à déco +5 (plafond 10).

| Niveau | Score | Politique appliquée |
|---|---|---|
| Faible | < 25 | TTS max = base (25), marge NDL = base (5), déco autorisée |
| Modéré | 25–49 | TTS max 20, marge NDL 10, profondeur conseillée −5 m, SI conseillé +60 min |
| Élevé | 50–74 | **NoDeco uniquement conseillée**, marge NDL 10, profondeur ≤ 30 m et −10 m |
| Critique | ≥ 75 ou drapeau rouge grave¹ | **Annuler la plongée** |

¹ Fatigue ≥ 9/10, stress ≥ 9/10, malaise déclaré, sommeil < 4 h. Un froid sévère à la plongée
précédente impose au minimum le niveau « élevé » (MADECO §6.5).

Si le profil demandé viole la politique (TTS ou marge NDL dépassés, profondeur conseillée dépassée),
le planificateur calcule par recherche binaire un **plan ajusté** (temps de fond maximal compatible,
arrondi **à la minute inférieure**) et l'affiche avec ses paliers. En mode multiniveaux, il se contente
d'alerter (raccourcir les segments).

### Répétitives : pourquoi l'effet est parfois « invisible » sur la NDL profonde

Les compartiments rapides (5–18 min) pilotent la NDL courte et profonde : après 1 h de surface, ils sont
revenus à l'équilibre et la NDL à 30–40 m est quasi inchangée. L'effet résiduel porte sur les
compartiments lents (77–635 min) : il raccourcit nettement la NDL des plongées longues/peu profondes
et **allonge les paliers** de la plongée suivante. Exemple vérifié (40 m/20 min, SI 60 min, puis 18 m/60 min) :
palier au 3 m de 8 min obligatoires (13 min avec prolongement) en plongée « fraîche » →
19 min obligatoires (24 min avec prolongement) en plongée résiduelle ; TTS 10,1 → 21,1 min. Le planificateur affiche
la **sursaturation N2 résiduelle max au départ** pour rendre ce phénomène visible.

Les plongées déjà faites et à décompression aujourd'hui (ainsi que l'intervalle depuis la dernière plongée de la
veille si la plongée planifiée ouvre un nouveau jour) sont **déduites automatiquement** de la chaîne des plongées
précédentes, par groupes séparés par des intervalles ≥ 12 h — supprimer une ligne de la chaîne les fait donc
redescendre ; sans chaîne détaillée, elles restent saisissables manuellement. Les jours consécutifs effectifs sont
le maximum entre la valeur manuelle et le nombre de groupes de jours présents dans la chaîne (une chaîne partielle
ne suffit pas à les déduire).

**Mode calendrier (optionnel)** : en renseignant la date/heure de mise à l'eau de chaque plongée précédente et
celle de la plongée planifiée, les intervalles de surface sont **calculés** (sortie simulée = mise à l'eau + durée
totale simulée ; les SI manuels sont ignorés pour les transitions datées, un chevauchement est signalé) et les
compteurs deviennent calendaires : plongées par date de mise à l'eau, série de jours consécutifs sans trou se
terminant à la date planifiée, CNS du jour par date, heure de sortie et heure de vol autorisé affichées. Sans
horodatages complets, le mode par groupes de 12 h ci-dessus s'applique. CLI :
`--prev "2027-01-04T13:00|46:20:999,…" --plan-datetime "2027-01-07T09:00"`. L'interface contient
en outre un panneau repliable, fermé par défaut, donnant pour les 16 compartiments les tensions N2/He au départ et leur
pourcentage par rapport à l'équilibre de surface à l'air (≈ 0,751 bar de PN2).

## Utilisation

### Interface web (double-clic)

Ouvrir `index.html` **dans son dossier** (avec `planner.js` au même endroit). Aucun serveur requis.
Le calcul se met à jour à chaque modification. Bouton « Imprimer » pour archiver le plan.

**Interface v1.1 (hybride)** : deux colonnes sur ordinateur — à gauche, onglets de saisie
`Plongée` / `Précédentes` / `État` / `Journée` (avec badges d’attention) ; à droite, le
**résultat principal reste toujours visible** pendant les modifications, avec Gaz, Risque et Alertes
en onglets secondaires. Sur mobile, une barre épinglée résume TTS, paliers et alertes pendant la saisie.
À l’impression, tous les panneaux sont dépliés. Navigation clavier des onglets : flèches, Accueil, Fin.

**Smartphone Android / partage** : voir `PARTAGE.md` — PWA installable (hébergement HTTPS du dossier,
icône écran d'accueil, hors-ligne), APK direct prêt à envoyer, et les autres livrables dans `../dist-plongee/`.

### Ligne de commande

```powershell
python planner.py --depth 30 --bottom 40 --water-temp 10 --suit humide5 --fatigue 4 --sleep 7
python planner.py --multilevel "40:10,30:15,20:15" --suit etanche --water-temp 16
python planner.py --depth 18 --bottom 55 --prev "40:20:90" --dives-today 1 --table
python planner.py --depth 25 --bottom 30 --fo2 0.32 --json
python planner.py --depth 40 --bottom 25 --gas ean32 --deco-gas ean50
python planner.py --depth 55 --bottom 20 --gas tx18-45 --deco-gas ean80
```

- `--gas` : catalogue (`air`, `ean28`…`ean40`, `tx21-35`, `tx18-45`, `tx15-60`, `tx12-70`, `heliox21/18/16`, `ean50`, `ean80`, `oxygen`) ; `--fo2`/`--fhe` : fractions personnalisées prioritaires. `--deco-gas` + `--deco-pp-limit` : gaz de décompression et PpO₂ de bascule.
- `--prev "prof:fond:SImin[:O2%[:He%]],…"` : plongées précédentes **carrées** chronologiques (avec leur gaz) et intervalle de surface **ensuite** (min) ; air respiré en surface.
- Plongée précédente **multiniveaux** (même syntaxe d’entrées, séparées par des virgules) : `"6x10+35x10+6x130@960"` = segments profondeur×minutes, puis `@SImin`, gaz optionnel après `;` (ex. `;32` ou `;18:45`). Exemple complet : `--prev "6x10+35x10+6x130@960"`. Dans l’interface, chaque plongée précédente a un sélecteur **Carré / Multiniveaux** ; pour une plongée de la veille suivie d’une plongée le lendemain, saisissez ses segments exacts et l’intervalle réel entre la sortie de l’eau et la mise à l’eau suivante.
- `--table` : NDL (temps de fond max hors descente) par profondeur, état résiduel inclus.
- `--json` : sortie structurée complète (moteur, risque, alertes, plan ajusté).

### Exemples vérifiés

1. **30 m / 40 min fond, air, GF 85/85, eau 10 °C, humide 5 mm, fatigue 4/10** →
   paliers obligatoires 9 m×1, 6 m×7, 3 m×22 (+5 min au dernier palier = 27), TTS 33,3 min
   (**hors domaine MADECO > 25 min**), risque **élevé** (51/100) →
   plan ajusté conseillé **20 m / 22 min NoDeco** (runtime 30,4 min).
2. **Multiniveaux 40 m×10, 30 m×15, 20 m×15, étanche, 16 °C** → paliers 6 m×3, 3 m×21 (+5 = 26),
   TTS 26,3 min (alerte domaine), risque modéré.
3. **Répétitive : 40 m/20 min, SI 90 min, puis 18 m/55 min** → alerte SI < 3 h avant successive à déco,
   TTS 11,1 min, palier 3 m×9 (+5 = 14).
4. **EAN36 à 45 m/25 min** → PpO₂ fond 1,98 bar (**erreur** > 1,6 bar, MOD 1,4 = 29 m), CNS ≈ 200 %
   (erreur), densité 6,7 g/L (attention CO₂) ; le plan ajusté plafonne la profondeur à la MOD 1,4 bar.
5. **Trimix 12/70, 55 m/20 min, déco EAN80** → END ≈ 5 m et densité 3,1 g/L (vs 55 m / ~7,7 g/L à l'air),
   mais alerte **hypoxie en surface** (PpO₂ 0,12 bar, respirable seulement vers 7 m) et TTS 63,8 min
   avec bascule EAN80 (221,8 min sur gaz de fond seul — d'où l'alerte « gaz de déco » du planificateur).

## Validation

- **Vecteur publié** (Baker/Bühlmann) : descente 18 m/min à 40 m, 20 min depuis la surface, GF 100/100, air →
  tension du compartiment 2 = **3,2949 bar**, plafond **4,8 m** (compartiment 2). Le moteur reproduit ces deux valeurs.
- **Tests Python** : `python -m unittest test_planner -v` (29 tests : vecteur de référence, monotonies
  profondeur/GF/nitrox/temps, prolongement du dernier palier, recherches TTS/NDL, répétitives carrées
  et multiniveaux, compteurs de journée déduits de la chaîne, risque, gaz — END, densité, CNS, bascule de déco, hypoxie trimix, plafond MOD).
- **Tests JS / parité** : `node test_js.js` (mêmes vecteurs et scénarios que le moteur Python, à 0,1 min près).
- Coefficients ZH-L16C (Baker) : demi-temps 5…635 min ; `a` = 1,1696, 1,0000, 0,8618, 0,7562, 0,6200,
  0,5043, 0,4410, 0,4000, 0,3750, 0,3500, 0,3295, 0,3065, 0,2835, 0,2610, 0,2480, 0,2327 ;
  `b` = 0,5578, 0,6514, 0,7222, 0,7825, 0,8126, 0,8434, 0,8693, 0,8910, 0,9092, 0,9222,
  0,9319, 0,9403, 0,9477, 0,9544, 0,9602, 0,9653. Pression de vapeur d'eau 0,0627 bar, 0,1 bar/m, surface 1,01325 bar.

## Limites

- Hélium/trimix calculés (ZH-L16C He, coefficients pondérés) mais **hors domaine MADECO** : formation
  trimix, gaz de voyage et procédures de bascule restent indispensables et hors moteur. Un seul gaz de
  déco (pas de relais nitrox → O₂ successifs), bascule approchée au mètre de simulation près.
- CNS/OTU estimés par intégration sur la timeline (table NOAA interpolée, OTU de Wright) : ordres de
  grandeur de briefing — pas de crédit de récupération CNS en surface, seuils usuels (100 %, 615 OTU/j) comme repères.
- END basée sur le seul N₂ (l'O₂ contribuerait légèrement selon certains modèles) ; densité calculée
  à 20 °C en gaz parfait, repère 6 g/L indicatif.
- Profils planifiés et précédents carrés et multiniveaux « par paliers de profondeur » ; pas de plongée altitude fine
  (pression de surface paramétrable dans le moteur Python, pas dans l'UI), pas de plongée sur épave
  avec montées/descentes continues complexes autres que les segments déclarés.
- La consommation est une estimation (RMV constant) : elle sert à vérifier la compatibilité
  TTS/réserve (§4.3.2), pas à prédire une pression réelle.
- Le score froid/fatigue est une **heuristique de cadrage** calée sur les seuils du MADECO
  (§5.3, §6.5) ; il doit être relu au briefing et peut être recalibré (TTS max / marge NDL de base).
- Les ordinateurs réels divergent (arrondis, vitesses, GF, modèles ADT/RGBM…) : d'où la
  compatibilité de palanquée ±5 min (§4.2) et la règle « en plongée, l'ordinateur fait foi ».

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` | Interface web autonome (à ouvrir avec `planner.js`) |
| `manifest.webmanifest`, `sw.js`, `icons/` | PWA installable sur Android (Chrome, HTTPS requis) + fonctionnement hors-ligne |
| `build_single.py` | Génère `planificateur-plongee-a-partager.html`, fichier unique à partager tel quel |
| `build_icons.py` | Régénère les icônes PWA/Android |
| `PARTAGE.md` | Guide de partage : PWA Android, APK, exe Windows portable, fichier unique |
| `../dist-plongee/` | Livrables prêts à envoyer : `PlanificateurPlongee.apk`, `.exe`, HTML unique, `planificateur-web.zip` |
| `planner.js` | Moteur ZH-L16C + couche MADECO en JavaScript pur (navigateur et Node) |
| `buhlmann.py` | Moteur ZH-L16C en Python (Schreiner, plafond GF, NDL, paliers, gaz) |
| `planner.py` | Orchestration MADECO/risque + CLI Python |
| `test_planner.py` / `test_js.js` | Tests unitaires Python / Node (parité incluse) |
| `README.md` | Ce document |
