# Architecture

| Fichier | Responsabilité |
|---|---|
| `manifest.json`, `hacs.json` | Métadonnées de l'intégration personnalisée, structure HACS héritée ; pas de publication, licence/URLs/codeowners restant à préparer. |
| `config_flow.py`, `strings.json`, `translations/` | Deux sélecteurs `sensor`, unités et nature de l'index contrôlées, quantum fini ; identité par paire et abandon du doublon. Impossible de valider la provenance du compteur par les unités seules. |
| `__init__.py` | `entry.runtime_data` dédié ; charge et décharge la plateforme capteur. Aucun apprentissage persistant. |
| `sensor.py` | Écoute les changements **et** les écritures identiques de deux entités précises ; timer d'expiration sans lecture réseau. Désabonnements et timer rattachés à l'entrée ; un capteur ne publie que tant qu'il est ajouté. |
| `sampling.py` | Conversion, validation des temps/états, appariement et segmentation. |
| `estimator.py` | Cinq comparateurs causaux en Python pur ; seuls `fixed` et `regime` alimentent les capteurs. |
| `diagnostics.py` | Téléchargement à la demande : trace RAM bornée, index décalé à zéro par segment et temps relatif ; enveloppe HA à vérifier avant partage. |
| `tools/benchmark.py`, `tools/capture.py` | Banc et rejeu hors ligne ; outil REST séparé et volontaire, non équivalent à une trace événementielle. |

## Acquisition par entrée

1. Les états déjà en mémoire à l'installation/rechargement ne sont pas relus. Un état HA marqué `restored`, supprimé ou indisponible ne constitue pas un rapport valide. Les deux types d'événements HA sont disjoints sur le Core testé.
2. Chaque rapport reçoit le timestamp de l'événement HA. La borne d'âge est 30 s, le futur est refusé ; un timestamp non croissant sur la même source est ignoré. Une marche arrière d'horloge de plus d'une seconde abandonne trace et historiques pour repartir sur une nouvelle chronologie.
3. Garder le plus récent non consommé de chaque source. Si l'écart de réception est ≤2,5 s, consommer ensemble ; sinon écarter le plus ancien. Un rapport n'est jamais interpolé ni réutilisé. Ce couplage causal n'est ni une optimisation globale ni une garantie de même cycle TIC.
4. L'expiration de la dernière paire utilise le rapport le plus ancien, vérifié au plus tard au tick suivant dans un Core non bloqué. Arrêt des estimations après expiration, état invalide/indisponible ou baisse de l'index ; le retour reconstruit la fenêtre. Un résultat provisoire peut exister avec des preuves limitées. Une rupture est signalisée par un changement de segment du diagnostic.

Le filtre ne prouve que de nouvelles **écritures HA** ; un message transportant une valeur ancienne ou remise en cache peut les provoquer. À l'inverse, le capteur MQTT Core avec ses réglages par défaut peut supprimer une écriture pour une publication identique ; un rapport absent du bus est inutilisable sans changer le contrat d'acquisition. Pas de filtrage arbitraire des valeurs égales qui parviennent effectivement au bus : il retirerait précisément les vrais rapports EAST aux faibles charges. Aucune modification de la configuration des sources réelles ; la qualification compare les deux comportements dans le labo seulement.

## Sorties

Six capteurs, groupés par entrée : deux puissances estimées (`estimated: true`), moyenne EAST sur la fenêtre effective, facteur estimé en %, durée en s et état de l'estimation. Les puissances ont les métadonnées `power`, `measurement`, `W` pour historique et statistiques HA. `available` signifie « résultat disponible selon le modèle », et non « puissance mesurée » ni « fraîcheur compteur certifiée ».
