# Méthode et limites scientifiques

## Équations et unités

Pour des sources de même périmètre et même sens, `0 ≤ P ≤ S` et `PF = P/S` pour `S > 0`, avec `P` en W, `S` en VA et un facteur de puissance vrai, incluant la distorsion, **pas** nécessairement le cosinus du déphasage fondamental. À `S = 0`, la sortie est 0 si l'algorithme dispose d'un intervalle ; ce n'est pas une validation métrologique de la source. Une borne violée avant clipping peut indiquer distorsion de l'appariement, quantification, sources incompatibles ou mesure imparfaite. Clipper ne valide pas les données.

Pour chaque fenêtre d'observations acceptées :

- `P_moy = 3600 × ΔE_Wh / Δt_s`. C'est une moyenne sur les bornes, pas une puissance instantanée. `derivative` borne cette moyenne à `S` courant ; le capteur **moyenne EAST** est distinct, non borné à `S` courant.
- `A_VAh ≈ Σ[(S[i−1]+S[i])/2 × (t[i]−t[i−1])/3600]`. L'algorithme est trapézoïdal, pas une intégration au milieu ; il suppose un comportement moyen entre rapports, non garanti pour des marches et pics. Le cas fréquent d'une transition proche d'une borne peut avoir un biais de signe opposé d'une transition proche de l'autre borne.
- `PF_fenêtre = ΔE_Wh / ΔA_VAh` (si `ΔA > 0`) est un **facteur moyen pondéré par les VA**, si timestamps et intégrales correspondent. `P_est = S_courant × clip(PF_estimé,0,1)` suppose que ce facteur passé représente le facteur actuel. Les méthodes combinent des fenêtres ou des priors ; le span affiché de `regime` identifie une fenêtre principale, pas la totalité de l'historique utilisé.
- Les fenêtres reprennent les mêmes **paires**, en temps de réception moyen HA ; chaque borne peut contenir deux observations distantes de 2,5 s, avec latence de transport inconnue pour chacune. Aligner des fenêtres en temps d'arrivée ne synchronise pas physiquement EAST/SINSTS. La première observation après la borne nominale est retenue, sans interpolation : 60 s est un maximum nominal, pas une durée fixe réelle.

À quantum de 1 Wh, deux lectures de l'index tronqué donnent une erreur de différence de module inférieur à 1 Wh (hors source arrondie, bruit, reset ou décalage d'horloge ; ne pas confondre quantum déclaré et effectivement transmis). Un pas sur `ΔE` représente 720 W à 5 s, 120 W à 30 s, 60 W à 60 s. Une valeur d'index répétée n'implique pas `P = 0` : 75 W pendant 5 s n'ajoutent qu'environ 0,10 Wh. À VA constants un changement de PF peut rester invisible sur de nombreux rapports ; même une cohérence énergétique exacte ne suffit pas à retrouver la trajectoire.

## Causalité et biais du banc

- `Estimator.add` n'utilise que le point reçu et son historique. Le trapèze incluant la borne droite n'est évalué qu'à réception de celle-ci. Le midpoint d'une paire n'est pas la date à laquelle le résultat devient observable : la sortie arrive après le second rapport. Pas de décalage rétrospectif des valeurs de puissance pour simuler de la réactivité.
- Le banc génère les trajectoires avant de les observer ; l'EAST à l'instant `t` intègre le passé du simulateur entre deux points, avec part de l'ancien/nouveau régime tirée dans l'intervalle. La vérité à `t` reste hors des entrées de l'estimateur. Le maintien de `P_est(t)` pour intégrer l'intervalle suivant est causal ; la sélection des blocs vérifie aussi la disponibilité au bout de l'intervalle et peut écarter a posteriori des instants difficiles. C'est un biais de couverture, pas une entrée future du modèle.
- Un rejeu diagnostique ou REST place les paires sur l'axe de leurs **milieux**, seul axe exporté. Son écart énergétique décrit une cohérence sur cet axe, pas l'intégrale des sorties publiées par HA : le début du maintien est avancé d'une demi-différence de réception (jusqu'à 1,25 s pour les paires acceptées, hors délai de publication) et sa durée peut changer si l'écart de réception varie. Ce rejeu ne mesure pas la latence ni l'énergie intégrée en ligne.
- 8 familles × 2 graines ; la seconde réutilise les mêmes formes synthétiques. Le scénario nommé `resistive_steps` fait aussi changer le PF (0,65/0,92), et `inverter` n'est pas un modèle vérifié de PAC Samsung. Les VA sont idéalisés puis arrondis, l'EAST tronqué, les trous du scénario `outages` retirés ; ni Zigbee, ni retained/cache, ni vérités bruitées, ni désalignement par champ ne sont simulés par ce banc. Il mesure le modèle et non l'acquisition. Pas de validation externe, de veille très basse réaliste ni de courbe de réponse mesurée.
- MAE et P95 sont conditionnels aux résultats présents à partir de 300 s, par observation et non pondérés par durée. P95 utilise le rang plafond. Pour l'énergie, seuls des blocs contigus complets d'au moins 300 s comptent ; la somme des écarts absolus est divisée par la somme EAST dans ces blocs. Le même EAST sert à estimer et à évaluer cette cohérence. L'indice des blocs ne valide ni les trous ni une exactitude instantanée.

## Cinq axes à mesurer séparément

| Axe | Preuve recherchée |
|---|---|
| Précision instantanée | Erreur signée, MAE/P95 en W contre un wattmètre indépendant synchronisé avec incertitude instrumentale documentée. |
| Cohérence énergétique | Biais et écarts absolus par blocs EAST, avec couverture et traitement des segments explicités. Ne pas remplacer EAST. |
| Réactivité | Latence entre une transition de référence et la sortie réellement publiée, avec séparation acquisition/calcul. |
| Stabilité | Dispersion sous charge stable, clipping et inversions ; distinguer fluctuations physiques de la quantification. |
| Disponibilité | Fréquence et durée des résultats présents, causes de trou, taux de paires et provenance de la fraîcheur. Ne pas inclure les trous comme erreurs nulles. |

## Contrôle et limites du lot 02

Les anciennes fenêtres et les CSV ci-dessus sont conservés comme **références historiques**. Le nouveau candidat intègre les VA par maintien causal borné en temps de réception monotone. Les VA sont valides pour cette politique, pas physiquement certifiés. Les périodes de très faible consommation peuvent manquer de deux quanta dans la fenêtre soutenue.

Le cumul de kWh est l'intégrale du niveau de P estimé de chaque intervalle valide, borné à l'échéance même si le timer HA s'exécute plus tard. Il ne contient aucun terme d'ajustement à EAST. Le contrôle utilise deux écritures EAST sur la **même horloge et aux mêmes bornes** que l'intégrale, pas une fenêtre physique du compteur dont les horodatages sont inconnus. Le résidu est `kWh_calculés − ΔEAST_kWh`, et le taux `100 × résidu / ΔEAST_kWh` seulement à couverture complète et ≥10 quanta. `ΔEAST` a déjà informé le modèle : c'est un contrôle interne, non une validation statistiquement indépendante ou une mesure de précision instantanée.
