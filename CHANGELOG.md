# Changelog

## 0.1.0-alpha.2 — pré-version expérimentale

- Démarrage sans état SINSTS : le repli EAST n'attend plus une variation de SINSTS si aucune interruption explicite n'a été observée. Au démarrage natif de Core, après le retour de SINSTS à un état numérique non restauré, seul le repli peut repartir sur de nouvelles progressions EAST. Le premier nombre et les égalités ne deviennent jamais des preuves SINSTS.
- Conservation du ratio asynchrone du lot 03, du maintien borné et du contrôle énergétique signé. Pas de nouveau seuil, de changement de format du ledger, ni de migration v2 supplémentaire.
- Quatre seules sorties par compteur, configuration et libellés FR/EN, paquet source reproductible et instructions pour le Marketplace (HACS) de Core 2026.12.1.
- Alpha expérimentale : aucune référence de puissance indépendante synchronisée. EAST reste l'index de référence. Ni la puissance estimée ni le cumul calculé ne servent à la protection ou à la facturation.
- Préparation L01 : licence MIT, références GitHub et garde-fou de publication ; aucun changement d'algorithme ou de données persistées. La disponibilité en production reste à mesurer.

L'alpha.1 était le prototype local, conservé dans `8a78db6` ; pas de version distante antérieure présumée.
