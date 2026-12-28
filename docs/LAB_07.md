# PowerFusion — lot 07, laboratoire Python

Le laboratoire compare deux corrections causales, G et H, sur les mêmes arrivées EAST et SINSTS. La référence de cette étude est l’alpha.4. Le [candidat optimisé](LAB_G_07.md) a ensuite été intégré à l’alpha.5. Deux méthodes internes extraient le calcul du ratio et son application sans modifier les règles du moteur de référence. Le code expérimental reste dans `tools/`. Ces outils autonomes ne chargent ni le registre HA ni la persistance.

## Calcul

S désigne les VA, E la progression EAST en Wh, A l’intégrale temporelle de S en VAh, T la durée en heures et R l’intégrale de √S en heures multipliées par √VA. F est le produit de S par le ratio accepté, borné à 1. Les corrections sont empiriques. A − E ne constitue pas une mesure de puissance réactive.

- G donne max(F/2, S − max(0, A − E)/T).
- H donne max(F/2, S − max(0, A − E) × √S / R).
- Le coefficient prend la plus longue fenêtre entièrement couverte allant de 30 à 120 s. Si la moyenne apparente sur 30 à 45 s diffère de la moyenne longue d’au moins 1 000 VA et de 20 % du maximum des deux, et si S est à 10 % du maximum de S et de la moyenne courte autour de celle-ci, la fenêtre courte est privilégiée si elle est admissible. En l’absence de fenêtre de correction admissible, la sortie conserve F. Les délais et la moyenne EAST à VA stables restent ceux du moteur de référence.
- Le ratio nominal et les alternatives plus récentes d’alpha.4 sont prioritaires. Si toutes échouent, une extension vers une ancre plus ancienne peut être tentée. Il faut une progression locale compatible de 60 s au plus acceptée depuis moins de 30 s, une fenêtre récente de 30 à 60 s et un excès récent au plus égal à deux quanta plus 8 s au maximum de S courant et de la moyenne récente. Les 8 s forment un filtre expérimental de refus. Toute extension doit passer la borne originale de deux quanta, la couverture intégrale et l’enveloppe EAST. Les plages essayées vont de plus de 60 à 120 s puis de plus de 120 à 300 s. Une extension ne repousse jamais l’échéance de la preuve locale. La voie historique pour les faibles progressions sans ratio court reste distincte.
- En cas de rejet après une validation locale de moins de 15 s et avec au moins 30 s d’historique récent, la sortie s’interrompt immédiatement. La VA encore valide peut être conservée pour amorcer la reprise. Toutes les ancres précédentes, les paramètres et les corrections sont supprimés. Seule la borne droite démarre le segment suivant. Une preuve de ratio admissible est indispensable pour lever le verrou. Les autres échecs conservent la coupure complète historique.

L’intégration de la puissance reste prospective. Aucune valeur future, écriture sur les sources, pince, compensation de cumul ou phase d’apprentissage. Les états identiques sans preuve ne renouvellent aucune échéance. Une absence n’ajoute aucune énergie.

## Reproduction hors ligne

Depuis la racine du dépôt, avec Python 3.12 et la bibliothèque standard.

```sh
python3 -m unittest discover -s tests
python3 tools/trial07.py
python3 tools/profiles_07.py
python3 tools/ratio_check_07.py
```

Le premier banc exécute 42 scénarios, dont les paliers, transitoires, contradictions et arrivées groupées du lot 06 sur quatre graines, et deux essais de VA fixes. Il note les 1 680 dernières secondes de chaque essai de 1 800 s. Les comparaisons des méthodes sur les intersections sont calculées par paire. La latence synthétique correspond au premier franchissement de la mi-hauteur après chaque échelon. Le second banc reprend les sept profils du criblage initial sur huit déphasages, deux heures dont cinq minutes d’amorçage. Le troisième documente le test écarté de retour automatique au ratio proportionnel.

Le rejeu privé exige les originaux minimisés dont les empreintes sont épinglées dans le programme. Ils sont volontairement exclus du code et des livrables. L’option `--private DOSSIER` relit `in.dat` et `bins.json`. L’option `--fresh DOSSIER` de `trial07.py` relit `fresh.dat` et `fresh.json`. Chaque segment du fichier texte commence par `# numéro début_ms fin_ms`, puis des lignes `temps_ms canal valeur`. Les canaux e et v sont l’index décalé en Wh et la puissance apparente en VA. Le préfixe s indique un instantané et le signe ? une indisponibilité. Les JSON contiennent pour chaque segment des blocs de cinq minutes avec delta EAST en Wh, Wh et secondes sans valeur pour alpha.4, puis Wh et secondes sans valeur pour l’hybride. Ces deux références n’entrent jamais dans le moteur. Le contrôle des empreintes évite de publier comme une reproduction un rejeu sur des entrées différentes.

Les états initiaux et la première valeur numérique après invalidation sont traités de manière prudente. Les résultats reflètent les changements d’état enregistrés, avec horodatage ramené à la milliseconde. L’heure de réception ne date pas la mesure physique. Les essais ne couvrent ni la livraison HACS ni le fonctionnement du prototype dans Home Assistant.
