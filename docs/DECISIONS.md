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
