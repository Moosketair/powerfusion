# Roadmap

## 00 — Inventaire, audit et qualification initiale

Figer le prototype dans le Git local, reproduire ses preuves, qualifier la plateforme avec le Core exact, corriger les défauts de qualification et documenter les limites. Aucun nouvel estimateur, choix définitif, installation de production, dépôt distant ou publication.

## 01 — Protocole d'acquisition et référence, **proposé uniquement**

1. Obtenir l'accord pour l'acquisition passive sur l'installation et définir la durée, la confidentialité et les fenêtres de test. Capturer si possible les événements sources séparément, les unités, les pertes et une provenance par valeur (timestamp ou séquence émise par le compteur), sans supposer que le timestamp du message MQTT certifie la fraîcheur de chaque champ.
2. Identifier un wattmètre de puissance active indépendant, étalonné ou de précision vérifiable pour les charges non linéaires ; établir un budget d'incertitude et une synchro/latence vérifiables. Ne pas utiliser les PJ-1203A comme vérité terrain.
3. Prédéfinir l'évaluation avant réglage : minimum de couverture, erreur instantanée en W et biais/P95, faible charge, transitions, PAC en modulation, changements de PF à VA constantes, stabilité, quantification et cohérence EAST. Séparer jeux de réglage et validation par charge/journée ; vérifier l'incertitude de la référence et les non-estimations.
4. Mesurer l'impact des critères de fraîcheur et de l'appariement (latence, couverture, rejets) sur des traces représentatives avant toute adaptation des paramètres.

## Plus tard, après validation

Décider du modèle à partir des mesures, qualifier les versions Core supportées et préparer licence, propriété du code, URLs, tests CI et contrôle HACS. Ne publier qu'après autorisation.
