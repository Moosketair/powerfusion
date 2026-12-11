# Contrôle énergétique — candidat local 0.1.0-alpha.3

**EAST reste la référence.** Toute comparaison se fait sur les mêmes bornes de **réception Home Assistant**, et non sur des dates d’acquisition au compteur. EAST alimente aussi l’estimateur : ce contrôle ne démontre ni sa précision instantanée ni sa précision métrologique.

## Dernier bloc valide

Les deux capteurs de contrôle conservent leurs identifiants et portent le même bloc : écart signé `(calculé − EAST)` en kWh et erreur `100 × écart / EAST` en %. Le bloc exige au moins 300 s, 100 % de couverture et 10 quanta EAST. Avant le premier bloc valide, l'état HA est `unknown`, jamais zéro ; les attributs restent consultables. Zéro est possible uniquement comme résultat calculé.

| Attribut | Signification |
|---|---|
| `last_valid_at`, `block_start`, `block_end` | Dates UTC du calcul et des deux réceptions EAST. |
| `window_s`, `coverage_pct` | Durée monotone et couverture du dernier bloc, pas de la session. |
| `age_s` | Âge en secondes à la publication de l’attribut ; `null` si inconnu. |
| `freshness` | `fresh`, `historical` ou `no_result`. Une interruption, un bloc rejeté, un redémarrage/rechargement ou un âge de 600 s rend le résultat historique. |
| `control_state`, `control_reason` | État du contrôle **en cours** : attente de puissance ou d'une borne EAST, collecte, suspension (horloge) ; le motif peut indiquer preuve périmée, trou, saut d'horloge ou delta EAST insuffisant. |
| `longitudinal_started_at`, `horizons_as_of` | Date réelle du début du suivi et date de la vue des horizons. Un ajout à alpha.2 commence au premier chargement alpha.3 ; aucun rattrapage ou recours à Recorder. |

Une valeur historique n’est pas un nouveau contrôle. `null` signifie inconnu/non calculable. Les dates, l'âge et les vues sont locaux. Les attributs sont actualisés environ toutes les cinq minutes, ainsi qu'au nouveau bloc et aux changements de fraîcheur/validité d'horloge ; le motif immédiatement connu est disponible dans les diagnostics. Il n'y a pas de cadence supplémentaire pour l'acquisition.

## Horizons

`horizons.hour`, `.day`, `.week`, `.since_start` visent 1 h, 24 h, 7 jours et depuis `longitudinal_started_at`. `requested_start/end` décrivent la période demandée (limitée à l’ancienneté du suivi) ; `comparison_start/end` donnent les premières et dernières bornes réellement comparées. `coverage_pct` est le temps couvert par la puissance **sur des intervalles à référence EAST observable**, rapporté à la période demandée. `uncovered_s` comprend les trous et les bords non comparés. `reference_observed_s` donne la durée avec un delta EAST exploitable, même sans puissance.

Les sommes ne contiennent que des intervalles EAST entiers. Le cumul calculé est lu aux bornes de réception dans le moteur, avant l'éventuel délai d'écriture du cumul public. Les tranches basculent à des réceptions observées (classes UTC de 5 min pour l’heure, 30 min pour les horizons longs). Au bord glissant, une tranche à cheval n’est pas incluse et son énergie n'est jamais proratisée. Le résultat `bounded` couvre intégralement **les bornes réellement affichées**, pas nécessairement toute la période demandée. `reference_gaps` signifie qu’une coupure de référence se trouve entre ces bornes ; `no_comparable_bounds` qu'il n'y a aucune paire exploitable. Un retour d'horloge qui recouvre des bornes déjà enregistrées suspend les nouveaux contrôles jusqu'à retrouver des dates non superposées.

| Objet dans chaque horizon | Signification |
|---|---|
| `global` | Sommes `estimated_kwh`, `east_kwh`, `deviation_kwh` et `error_pct` sur toute la **période bornée** si EAST est continu. Inclut les conséquences des abstentions. `null` si la référence est rompue sur la période. |
| `coherence` | Les mêmes sommes, mais seulement sur les intervalles EAST intégralement couverts par la puissance. `compared_s` est la durée de ces intervalles, éventuellement disjoints. |
| `missing` | `east_kwh` mesuré sur les intervalles à la fois entièrement dépourvus de puissance et entièrement bornés par EAST ; `observed_s` donne leur durée. `partial` : il peut manquer une part indéterminée ; `known` : valeur déterminée aux bornes, éventuellement zéro si ces bornes sont entièrement couvertes. |

Le taux est dérivé des sommes de chaque objet, jamais de la moyenne des pourcentages ; il vaut `null` pour un EAST total strictement inférieur à 10 quanta. Les sommes EAST restent en décimal jusqu’à cette comparaison. Un saut plausible mais indétectable entre deux rapports ne peut être distingué de la réalité physique. Une rupture d’index, un état EAST invalide (même tardif), une liaison interrompue, une longue absence d’EAST (>300 s entre variations observables), un saut d’horloge ou le redémarrage coupe la chaîne de comparaison : on ne réutilise ni ancre absolue ni valeur d’avant. Le contrôle vérifie la plausibilité des deltas EAST ; une contradiction avec SINSTS seule ne suffit pas à couper cette référence. Aucune borne de début de semaine, de redémarrage ou de coupure n’est interpolée.

**Exemple synthétique.** Sur les mêmes bornes, EAST = 0,400 kWh et le cumul PowerFusion augmente de 0,330 kWh : `global` donne −0,070 kWh (−17,5 %). Sur les seuls intervalles entièrement comparables, 0,315 kWh calculés contre 0,300 kWh EAST donnent +0,015 kWh (+5 %). Une interruption entièrement bornée peut expliquer 0,050 kWh ; une interruption qui n’occupe qu’une partie d’un delta EAST n’est pas chiffrée. L’écart global n’est donc pas l’erreur propre de l’estimateur.

## Persistance et diagnostics

Le checkpoint atomique privé du cumul reste en version 1 côté alpha.2 ; un champ optionnel versionné contient les agrégats compressés et le dernier bloc sur le **même** checkpoint. La partie longitudinale réunit des sommes d'intervalles, des bornes et des durées, sans stocker d’index absolu EAST, de valeurs de puissance, de noms de sources ou de traces brutes. Les fenêtres sont bornées en taille ; `since_start` tient dans une seule somme. Tant qu’un agrégat évolue, le fichier peut être remplacé toutes les 15 s, même quand la puissance s’abstient et que le cumul ne change pas. Un crash perd au plus la tranche non confirmée en fonctionnement normal (davantage si le disque était en erreur) ; l'état publié du contrôle peut précéder le dernier checkpoint. Il n’y a ni rejeu ni double comptage. Le contrôle historique est restauré avec le dernier checkpoint ; le moteur, ses preuves et les ancres de comparaison repartent sans historique.

Alpha.2 ignore l’extension et conserve le cumul, l’entrée et ses quatre identifiants. Si elle enregistre à nouveau le cumul, elle réécrit le format simple : le suivi longitudinal reprendra à zéro **sans** remettre le cumul à zéro lors d'une nouvelle migration. Une extension présente mais corrompue est laissée intacte ; la restauration alpha.3 de l’entrée échoue plutôt que de présenter un contrôle remis à zéro. Le retour arrière est un test de laboratoire, pas une autorisation de changer la production.

Les diagnostics téléchargeables v4 exposent des agrégats **de la session** : réceptions par champ/type de notification HA, calculs par mode, écritures de puissance observées (changement numérique ou attributs compris selon le compteur), fréquence numérique et intervalles médian/P95 (bornes de classes), disponibilité par méthode, nombre et durée des pannes, raison observée du manque de preuve, expirations et rejets, tentatives de contrôle et erreurs d’écriture. Ils n’incluent ni horizons, ni nombres issus du compteur, ni dates de contrôle, ni traces. Les causes sont des symptômes observés, pas des diagnostics physiques. Les compteurs de coupures incluent l'attente de départ ; les intervalles entre publications numériques peuvent traverser des coupures.

## Exemple Lovelace

Adaptez l'identifiant local. L’affichage signale aussi bien un résultat historique qu’un delta horaire indisponible :

```yaml
type: markdown
title: PowerFusion — contrôle
content: |
  {% set entity = 'sensor.powerfusion_ecart_energetique_signe' %}
  {% set h = (state_attr(entity, 'horizons') or {}).get('hour', {}) %}
  {% set bilan = h.get('global') %}
  Dernier bloc : {{ states(entity) }} kWh — {{ state_attr(entity, 'freshness') or 'no_result' }}.

  {% if bilan %}
    Heure (bornes : {{ h.comparison_start }} → {{ h.comparison_end }}) :
    {{ bilan.deviation_kwh | round(4) }} kWh ; couverture {{ h.coverage_pct }} %.
  {% else %}
    Bilan global horaire indisponible ({{ h.get('status', 'pas encore de bornes') }}).
  {% endif %}
```
