# Lot 07 — dernière optimisation expérimentale de G

Le point de départ est décrit dans [LAB_07.md](LAB_07.md). La classe `PhaseG` vit uniquement dans le laboratoire Python. Elle estime une seule puissance à partir d’EAST et SINSTS, sans apprentissage, sans entité hybride ou pince comme entrée, sans réécriture du cumul et sans accès à HA. Cette étude précède l’intégration. La version alpha.5 embarque son équivalent spécialisé `GuardedG`, sans les variantes ni les interrupteurs du banc. Voir la [recette R04](RECETTE_07.md).

## Chronologie et conditions

Une notification marque un instant de réception. L’état courant s’applique uniquement à la durée suivante, jusqu’à sa propre échéance. L’intégrateur coupe exactement à cette date, y compris si un rappel arrive en retard.

1. Un rejet active/apparente peut ouvrir une phase transitoire uniquement après échec des alternatives de G, sur une fenêtre couverte de 10 à 60 s, avec VA positives, puissance en cours et ancienne calibration locale encore valide. La borne droite amorce un nouveau segment. Le moteur purge les anciennes ancres et le coefficient à ajuster. L’index rejeté ne sert plus que de point de départ. Le dernier coefficient validé est isolé en mémoire et ne peut pas se renouveler pendant cette phase.
2. Pour une VA ayant changé dans les huit dernières secondes, le moteur vérifie l’excès actif et la dernière progression EAST. Avec S en VA, d la durée entre les deux dernières arrivées EAST et r la hausse positive de S, le plafond de déphasage au-delà des deux quanta vaut (4 × S + min(d, 12) × r) / 3 600 Wh. La dernière progression doit elle-même rester sous S × (d + 4) / 3 600 Wh plus deux quanta. Ces filtres empiriques servent à décider si le coefficient antérieur reste utilisable. Les bornes d’admission d’une nouvelle calibration sont inchangées.
3. En l’absence de confirmation immédiate, le moteur peut conserver brièvement la puissance précédente. Il faut une progression inférieure ou égale à max(3 600 VA, S) × (d + 4) / 3 600 plus deux quanta. L’attente s’arrête à la première des deux limites, deux secondes depuis la réception HA validée d’EAST ou l’échéance précédente. La notification SINSTS doit être reçue et traitée dans ce délai. Une VA différente arrivée dans les deux secondes, avec preuve temporelle admissible et les deux filtres ci-dessus satisfaits, peut déclencher une estimation à partir de sa réception. Aucune valeur n’est insérée pendant une absence passée.
4. Durant la phase transitoire, la puissance suit les VA avec la calibration isolée. Elle reste bornée par les VA actives et expire au plus tard 30 s après la dernière preuve locale, même si les VA changent encore. Le verrou de contradiction interdit la moyenne de secours et un enchaînement de prolongations. Une nouvelle calibration admise sur le nouveau segment clôt la phase. Une nouvelle contradiction rejetée coupe la sortie. Zéro, perte explicite, recul de compteur et rupture de source sont testés.
5. Hors phase transitoire, si les VA expirent, une minuterie peut utiliser la moyenne d’EAST encore valide et indépendante des VA. Le dernier niveau apparent sert uniquement de filtre de refus. La moyenne doit rester sous ce niveau et à moins de max(120 W, 25 % de la puissance précédente) de la dernière estimation. L’échéance est celle de la preuve EAST. Une perte explicite, une contradiction ou une prolongation par fenêtre longue interdit le passage par minuterie.
6. Si la correction additive donnerait une puissance faible, une pondération continue réduit la sensibilité à une soustraction excessive. Avec P la valeur de G avant cette étape, S les VA courantes et f le ratio admis, le poids vaut max(0, 1 − 2P/S) × min(1, 2 × (1 − f)). La sortie vaut P + poids × (fS − P). À partir de P ≥ S/2, elle reste identique à G. Le poids est calculé à chaque événement sans ajustement d’après le cumul.

La phase transitoire accepte le risque d’une indication temporairement erronée sur un décalage ambigu. Un écart compatible avec les filtres ne démontre ni l’heure du relevé ni une puissance connue. Les seuils de 2, 4, 8 et 12 secondes, le filtre d’attente et les seuils de stabilité sont expérimentaux. La règle des 30 s n’est jamais repoussée par un maintien. Une notification identique admissible après échéance peut servir de réveil pour la seule moyenne EAST encore valable. Elle ne renouvelle aucune preuve.

## Reproduire les essais

Depuis la racine du dépôt, sur Python 3.12 avec la bibliothèque standard.

```sh
python3 -m unittest discover -s tests
python3 tools/compare_g07.py --ablation
```

Le commutateur `--ablation` compare le témoin `G`, la minuterie seule `timer`, le traitement du déphasage avec minuterie `no_blend` et le candidat complet `new`. Les profils à huit déphasages sont évalués sur les secondes disponibles de chaque méthode. Les essais du lot 06 donnent aussi les intersections deux à deux. La réactivité est le délai avant le premier franchissement de la mi-hauteur, sur des échelons dont l’heure réelle est connue en simulation.

Pour le seul détenteur des quatre fichiers privés minimisés décrits dans LAB_07.md, dont les empreintes sont vérifiées avant lecture.

```sh
python3 tools/compare_g07.py --private DOSSIER --ablation
python3 tools/compare_g07.py --private DOSSIER --delay 1
```

Les notifications passent avant un rappel au même instant. Les bornes de mesure sont passives, y compris entre une échéance et un rappel retardé. Le banc vérifie que le cumul et la durée couverte concordent avec la chronologie des sorties, et que chaque référence Recorder est alignée sur le delta EAST du bloc. L’option de retard s’applique au rejeu privé.

- `overall` donne le bilan sur l’horizon sélectionné et les erreurs par bloc admissible, absences incluses. `high` concerne les blocs d’au moins 5 kW de moyenne EAST, `low` ceux d’au plus 500 W. L’unité des erreurs de bloc est le Wh.
- `paired` retient les blocs couverts par G, le candidat et l’hybride. `both` retient les deux G. `regained` et `lost` distinguent les blocs récupérés des blocs perdus. Les sous-ensembles excluent les blocs sans comparaison EAST admissible.
- `week_minimum` additionne deux intervalles disjoints. Après une indisponibilité explicite, le moteur attend de nouvelles preuves des sources, puis un nouveau point EAST et une progression de deux quanta en au moins 10 s. En dehors de ces reprises, il ne peut rien intégrer au-delà de 30 s après le dernier changement d’EAST admissible sur ces traces. Cette borne dépend des choix du rejeu et ne prédit pas la disponibilité en production.
