# Changelog

## 0.1.0-alpha.5 — pré-release expérimentale

- G optimisée utilise une correction additive bornée et un ratio validé. Le traitement temporaire du déphasage conserve une échéance stricte.
- La minuterie peut reprendre sur une moyenne EAST indépendante et récente à expiration des VA. Aucune intégration rétroactive.
- Quatre entités, identifiants et format de stockage conservés depuis alpha.4. De nouvelles valeurs de l’attribut `method` sont possibles.
- Voir la [recette R04 et ses limites](docs/RECETTE_07.md) et le [guide de mise à jour](docs/INSTALLATION.md). EAST reste la référence pour les kWh.

## 0.1.0-alpha.4 — pré-release expérimentale

- En cas d'incompatibilité active/apparente, essaie une ancre EAST plus récente réellement observée ; borne droite, exigences de preuve et seuils inchangés.
- Sépare les rejets EAST courts, EAST sur fenêtre et active/apparente. Si aucune fenêtre n'est compatible, coupe et exige un nouveau ratio avant tout repli.
- Conserve le ledger et le suivi longitudinal alpha.3, les quatre entités et les diagnostics existants.
- Migration et retour arrière qualifiés sur Core 2026.12.1 et 2026.12.2 isolés. Voir les [limites](docs/FENETRES_06.md) et le [guide HACS/Marketplace](docs/INSTALLATION.md).

## 0.1.0-alpha.3 — pré-release expérimentale

- Conserve le dernier bloc de contrôle valable avec âge, bornes et fraîcheur ; le cumul et les quatre identifiants sont inchangés.
- Ajoute les horizons 1 h, 24 h, 7 j et depuis le début du nouveau suivi, en séparant bilan global, cohérence sur intervalles couverts et EAST mesuré pendant les interruptions.
- Étend le checkpoint privé et les diagnostics agrégés sans historique Recorder requis. Le moteur de puissance, ses seuils et ses conditions d'abstention sont inchangés.

## 0.1.0-alpha.2 — pré-version expérimentale

- Démarrage sans état SINSTS : le repli EAST n'attend plus une variation de SINSTS si aucune interruption explicite n'a été observée. Au démarrage natif de Core, après le retour de SINSTS à un état numérique non restauré, seul le repli peut repartir sur de nouvelles progressions EAST. Le premier nombre et les égalités ne deviennent jamais des preuves SINSTS.
- Conservation du ratio asynchrone du lot 03, du maintien borné et du contrôle énergétique signé. Pas de nouveau seuil, de changement de format du ledger, ni de migration v2 supplémentaire.
- Quatre seules sorties par compteur, configuration et libellés FR/EN, paquet source reproductible et instructions pour le Marketplace (HACS) de Core 2026.12.1.
- Alpha expérimentale : aucune référence de puissance indépendante synchronisée. EAST reste l'index de référence. Ni la puissance estimée ni le cumul calculé ne servent à la protection ou à la facturation.
- Préparation L01 : licence MIT, références GitHub et garde-fou de publication ; aucun changement d'algorithme ou de données persistées. La disponibilité en production reste à mesurer.

L'alpha.1 était le prototype local, conservé dans `8a78db6` ; pas de version distante antérieure présumée.
