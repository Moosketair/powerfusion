# Lot 06 — Fenêtres asynchrones et disponibilité

Référence : alpha.3 publique (`c71bf1d`). Correction : alpha.4 expérimentale. EAST reste la référence ; aucune mesure indépendante de puissance instantanée sur l'installation.

## Enquête et témoin

Alpha.3 fusionne, dans `window_envelope`, l'EAST hors enveloppe sur la fenêtre moyenne et `ΔEAST > ΔVAh + 2q` sur la fenêtre du ratio. Les deux ancres ne sont pas forcément identiques. La pente EAST hors enveloppe entre deux réceptions consécutives est une autre branche (`east_step_envelope`). Pour chaque rejet, la coupure globale efface le maintien, l'ancre de contrôle courant, les preuves et les fenêtres ; le dernier contrôle historique reste conservé. Les énergies en réception ne sont pas les intégrales sur des dates de mesure connues : le maintien de SINSTS commence à la réception traitée, tandis que le changement EAST peut réunir une progression accumulée avant sa réception. Une durée effective plus grande d'une seconde pour EAST représente environ 2,8 Wh à 10 kW, déjà au-delà des deux quanta usuels.

Deux extraits locaux de sept minutes autour des incidents demandés (139 et 148 publications EAST/SINSTS) ont été minimisés hors Git : temps relatifs, index décalé, VA ; aucun topic, adresse ni date brute. En rejouant les publications, les égalités ne renouvellent pas les preuves. Alpha.3 rejette respectivement 4 et 5 fenêtres sur la condition active/apparente, plus un rejet EAST court dans le premier extrait. Ce ne sont ni les notifications HA originales, ni des dates d'acquisition physique. Aucun instantané Recorder immuable contemporain exploitable n'a été identifié ; la base active et la configuration de production n'ont pas été ouvertes. On ne peut attribuer chaque interruption R02, incriminer Zigbee, le compteur ou une version de Core. Les chiffres de session et de bilan horaire ne portent pas sur le même dénominateur.

Le témoin synthétique produit un import constant, un SINSTS compatible et des réceptions EAST déphasées : la première ancre peut juxtaposer une acquisition retardée et une acquisition plus récente peu retardée, d'où un surplus apparent malgré `P ≤ S` dans la vérité du banc. Le désalignement seul suffit à reproduire le défaut sur alpha.3 ; sa distribution réelle n'est pas mesurée.

## Correction retenue

La moyenne EAST conserve sa sélection. Le ratio privilégie toujours son ancre nominale. Si seul `ΔEAST ≤ ΔVAh + 2q` échoue, essayer les ancres EAST **plus récentes**, plus longues admissibles d'abord. La borne droite et les réceptions ne bougent pas. Chaque tentative exige ≥10 s, ≥2 quanta, couverture SINSTS intégrale non nulle, preuve SINSTS encore valide, et vérifie sur **ses propres bornes** `ΔEAST ≤ (36000/3600) Δt + 2q` et `ΔEAST ≤ ΔVAh + 2q`. Comparaisons décimales de l'index et des bornes ; l'intégrale apparente reste l'intégrale flottante du moteur, convertie pour la comparaison. Le ratio accepté reste `min(1, ΔEAST/ΔVAh)` ; échéance au plus tôt des deux preuves, sans prolongation. Une autre ancre compatible n'est **pas** une preuve de synchronisation physique.

Un EAST court hors enveloppe (y compris certains rapports regroupés) ou une fenêtre EAST retenue hors enveloppe coupe comme avant. Un état invalide connu coupe également l'estimation même s'il est traité tardivement : c'est une preuve négative, pas une borne. Un invalide EAST coupe aussi la chaîne indépendante de comparaison, contrairement à un invalide SINSTS. Une fenêtre entièrement couverte par un SINSTS nul ne permet pas de diviser, mais peut contredire une progression EAST au-delà de deux quanta. Un SINSTS positif reçu à la borne droite n'ajoute aucune aire à la fenêtre qui s'y termine, quel que soit l'ordre de traitement des deux rapports cohorodatés. Sans ancre admissible après une contradiction, la coupure complète est conservée. Le repli ne redémarre pas tant qu'un nouveau ratio n'a pas levé cette contradiction : reconstruire une couverture partielle SINSTS après la coupure n'est pas une preuve de résolution. Sans contradiction établie, le repli ordinaire reste inchangé. Le verrou négatif traverse un rechargement dans le même processus Core, en RAM, sans transmettre de preuve positive ; un redémarrage de Core repart à neuf. Une perte explicite, une liaison modifiée, une preuve périmée ou un index rompu ne deviennent pas des preuves positives. Aucune correction rétroactive, aucun changement du calcul longitudinal EAST ni du format de stockage.

Autres approches examinées : aligner sur le temps physique serait préférable mais non observable ; ni décalage temporel estimé, ni marge croissant avec les VA n'est justifiable sans borne sur les délais par champ. Un repli immédiat sur la moyenne EAST masquerait aussi une incompatibilité persistante avec SINSTS. Le témoin contradictoire du banc montre précisément une sortie injustifiée de l'ancien repli pendant la reconstruction de preuves.

## Diagnostics

`reports` distingue incompatibilité active/apparente (y compris récupérée), autre ancre acceptée, couverture SINSTS insuffisante, intégrale apparente non positive, repli accepté/refusé et coupure complète. `timing.inconsistencies` distingue les trois familles de coupure ; `window_envelope` est conservé comme agrégat historique des deux rejets sur fenêtre (ne pas le sommer avec ses sous-catégories). `window_outage_causes_s` détaille une partie de `outage_causes_s`, sans temps compté deux fois dans le total. Les classes `window_context` portent sur le SINSTS alors utilisable, la durée de la fenêtre et l'excès en quanta, pas sur un retard physique ni sur une série d'échantillons. Expirations, états invalides, horloge monotone et changements de projection UTC restent distincts. Aucune date, valeur brute ni identité de source dans ces ajouts.

## Reproduction

```bash
# WORK : dossier temporaire privé neuf hors Git
git archive v0.1.0-alpha.3 | tar -x -C "$WORK"
PYTHONDONTWRITEBYTECODE=1 python3 tools/replay_06.py --reference "$WORK" --stage design
PYTHONDONTWRITEBYTECODE=1 python3 tools/replay_06.py --reference "$WORK" --stage validation --profile
```

Le banc utilise des graines distinctes de conception et de validation, aucune adaptation sur la validation. Le régime est mesuré après 120 s d'amorçage ; les rejets sont des comptes de session. Les scores temporels utilisent les intersections exactes avec les sorties maintenues et leurs échéances, avec vérité synthétique par seconde. `own` évalue chaque couverture, `common` la même intersection ; le biais global inclut les trous. L'écart type échantillonne à 1 Hz et la réponse est le premier franchissement de la mi-amplitude (60 s max). `--bundle` relit le jeu scellé historique 01 ; `--r02-private` lit `window1.json` et `window2.json` (listes `[temps relatif s, EAST Wh décalé, VA]`, fenêtres de 420 s). Le champ `rejection_causes` ventile les rejets en observant l'appel au rejet **dans la référence alpha.3** ; il n'émule pas sa sélection d'ancre. Ces jeux ne fournissent pas de vérité instantanée et ne sont pas stockés dans Git.

## Recette R03

- Relever localement la version, la date de migration et les diagnostics de session avant/après, sans remise à zéro ni modification des sources. Distinguer une nouvelle session Core du début du suivi longitudinal conservé. Ne pas publier de diagnostics du pilote.
- Observer les périodes naturelles entre 5 et 12 kW. Consigner `session_s`, `session_coverage_pct`, `timing.outages`, `outage_s` et les durées par cause ; relever `timing.inconsistencies` et `reports.ratio_alternate_accepted`. Ne pas additionner `window_envelope` et ses sous-catégories.
- Comparer les temps `power_method_s` et les intervalles `ha_power_interval_median` / `ha_power_interval_p95` entre publications numériques de puissance HA, pas entre mesures du compteur.
- Garder les horizons 1 h, 24 h, 7 j et depuis le début du suivi. Relever séparément le bilan `global`, la `coherence` sur la partie comparable et `missing.east_kwh` sur les interruptions observables. Une valeur manquante n'est pas un zéro ; EAST reste la référence.
