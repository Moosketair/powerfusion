# Décisions — macro-lot 00

| Décision | Motif et limite |
|---|---|
| Conserver le prototype dans le commit racine `8a78db6`. | L'original reste intact en privé ; la copie publique neutralise les données identifiantes et sécurise la capture REST historique. Les CSV et `TEST_RESULTS.txt` livrés ne sont pas réécrits. |
| Utiliser l'image effective de production pour le Core de qualification, sans ses données. | Reproductibilité et exactitude de version sans risque sur l'installation. La configuration et les appareils réels ne sont pas qualifiés. |
| Passer du sondage de snapshots aux deux événements ciblés du Core. | Ne pas perdre des écritures entre ticks, considérer les valeurs égales et ne pas réutiliser les snapshots. L'expiration reste temporisée. |
| Garder 2,5 s, 30 s et les comparateurs du prototype. | Aucun étalonnage ni choix définitif sans traces et mesure indépendante. Préférer une absence de résultat à la réutilisation d'un ancien rapport détectable. |
| Ne pas rejeter un EAST identique sur sa seule valeur. | C'est un cas normal à 1 Wh. Un cache invisible nécessite une preuve de provenance par champ ; cette limite demeure et est testée au niveau MQTT/HA. |
| Diagnostics v2 segmentés et sans état absolu d'index. | Pas de fuite d'index de vie lors d'un reset, pas de calcul traversant une coupure connue ; outil de rejeu compatible avec l'ancien format, sans lui inventer des ruptures. |
| Aucune sélection de modèle ni nouvelle cible de précision. | Le gain synthétique de MAE de `regime` ne démontre ni sa supériorité générale ni un gain réel. |
| Pas de publication ni de déploiement. | Le lot 00 est local. Le macro-lot 01 exige une validation humaine et un périmètre distinct. |

## Macro-lot 01

| Décision | Motif et limite |
|---|---|
| Analyser Recorder et les journaux d'émission en lecture seule, sans reprendre les identifiants MQTT existants. | Le broker refuse les connexions anonymes. Les deux canaux acquis sont réels mais ne couvrent ni la réception directe au broker ni le bus HA complet. |
| Conserver séparément les horloges et les fenêtres chronologiques. Aucune calibration des modèles. | Les changements de cadence de Recorder et les champs reportés en cache biaisent l'échantillon disponible. |
| Ne pas utiliser `active_power` ni les PJ-1203A comme référence. | Provenance, cadence par champ, synchronisation et métrologie insuffisantes ; pas de MAE réelle. |
| Garder le code de production intact. | Le risque principal révélé par l'étude est en acquisition ; un gain apparent sur les blocs disponibles ne justifie ni un seuil définitif ni le choix d'un estimateur. |
| Ne prescrire que l'ouverture d'un instantané autonome immuable hors production ; sceller les exports terminés avec un manifeste de fenêtre et d'intégrité. | Une ouverture SQL seule ne garantit pas l'absence d'écriture auxiliaire en mode WAL. Un préfixe JSONL valide ne prouve pas qu'une collecte est terminée. |

## Macro-lot 02

- **Décision pilote :** ZLinky/TIC seul, sans pince même expérimentale, sans apprentissage automatique ou persistant ni calibration prolongée. Les preuves 00/01 sont historiques ; les orientations incompatibles y restent archivées sans s'appliquer au lot 02.
- Acquisition événementielle, délais monotones et refus de prolonger une preuve sur égalité faute de provenance. Ce choix peut fortement réduire la couverture réelle, notamment à VA constants ; il n'est pas compensé par un maintien prolongé.
- Le ratio 60 s asynchrone est le **candidat embarqué provisoire** ; alternatives et ablation des égalités hors interface. L'intérêt est évalué sur blocs comparables, pas interprété comme une meilleure précision réelle. Aucun réglage guidé par la validation ni choix définitif.
- Flux énergétique calculé par intégration du signal estimé au temps de réception, sans rattrapage. Checkpoint privé atomique avant publication du total, sans PF, horodatage ni index persistant. Contrôle signé seulement sur une fenêtre EAST complètement couverte, sans corriger le cumul. Quatre entités publiques, conservation de l'ID `fixed` et retrait des autres identités v1.
