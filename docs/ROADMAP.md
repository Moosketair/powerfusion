# Roadmap

## 00 — Inventaire, audit et qualification initiale

Figer le prototype dans le Git local, reproduire ses preuves, qualifier la plateforme avec le Core exact, corriger les défauts de qualification et documenter les limites. Aucun nouvel estimateur, choix définitif, installation de production, dépôt distant ou publication.

## 01 — Acquisition passive et comparaison sur l'installation

Autorisé après validation du lot 00. Voir le [protocole](PROTOCOL_01.md) et le [rapport chiffré](CHARACTERIZATION_01.md). Les logs réels révèlent des champs EAST et VA changeant séparément malgré leur présence dans chaque payload. Cinq estimateurs comparés sans nouveau réglage ; aucune vérité instantanée indépendante disponible.

## 02 — Caractérisation de la fraîcheur et options d'acquisition, **proposé uniquement**

1. Obtenir, si un accès en lecture seule existe et est autorisé, des observations ciblées au broker et sur le bus HA, puis une provenance de mise à jour par champ au niveau ZLinky/TIC ou Zigbee. Ne pas confondre timestamp de message et âge de chaque champ.
2. Prédéfinir une couverture minimale, séparer par journée et distribution des charges. Évaluer hors production les stratégies de maintien à durée bornée, d'estimation par intervalle et d'abstention. Garder `fixed` et `derivative` comme baselines plutôt que décider sur les chiffres de ce lot.
3. Si une référence active indépendante est déjà accessible, documenter sa réponse aux charges non linéaires, l'incertitude et la synchronisation avant de comparer la précision instantanée. Sans référence, limiter les décisions à l'acquisition, aux bornes et à la cohérence. Pas d'achat imposé ni de pince obligatoire.

## Plus tard, après validation

Décider du modèle à partir des mesures, qualifier les versions Core supportées et préparer licence, propriété du code, URLs, tests CI et contrôle HACS. Ne publier qu'après autorisation.
