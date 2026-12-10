# Macro-lot 04 — Première alpha utilisable

**Verdict du lot : PASS AVEC RÉSERVES — NO GO LIVRAISON ALPHA.** Le paquet est utilisable en laboratoire sur le Core qualifié. Ce verdict ne permet ni redistribution ni installation depuis un dépôt distant non encore validé.

Base `aaf3604`, `main` propre, lot 03 validé avec réserves. Aucune opération de livraison. [Protocole](PROTOCOL_04.md) et [procédure conditionnelle](LIVRAISON_ALPHA.md).

## Initialisation et modèle retenu

Le calcul reste celui du lot 03 : ratio glissant asynchrone prioritaire sur 60 s (extension conditionnelle ≤300 s), repli `east_mean`, et 30 s de maintien maximum par preuve. Le changement est dans l'adaptateur HA, pas dans les seuils, le modèle, le contrôle ni le ledger. Ce candidat est retenu pour la **qualification de l'alpha expérimentale**, pas comme choix métrologique définitif.

| État initial ou interruption | Lot 04 et comparaison pertinente |
|---|---|
| Première installation avec deux valeurs visibles / rechargement | Un snapshot numérique n'amorce rien. L'interface ajoute quatre entités et la première progression EAST, puis au moins 10 s et 2 quanta sur deux observations admissibles, autorisent une première sortie. Aucun ratio ne découle d'une égalité. |
| SINSTS absent de HA à l'attachement, EAST disponible | Le lot 03 restait verrouillé jusqu'à une variation de SINSTS. Le lot 04 permet `east_mean` après deux observations EAST admissibles séparées de ≥10 s et ≥2 quanta ; premier nombre SINSTS (même zéro) et répétitions n'établissent ni ratio ni échéance SINSTS. Le test du paquet atteint environ 10,2 s depuis la première observation EAST, délai provoqué par la fixture et non mesuré sur l'installation. |
| SINSTS avant EAST | Pas de sortie en l'absence de progression EAST. Le premier nombre EAST issu de l'absence n'établit pas l'ancre ; le test vérifie abstention à un seul quantum, puis estimation lorsque la deuxième condition est satisfaite. Une preuve SINSTS expire normalement. |
| Redémarrage natif de Core avec état SINSTS initial négatif | Le labo a d'abord reproduit le verrou persistant de 03 avec retour MQTT à VA constants. Pour ce seul démarrage, avant tout état SINSTS numérique en session, le retour observé vers un état HA numérique non restauré ouvre une **nouvelle** collecte EAST. Il ne valide aucun nombre SINSTS, et ne restaure ni puissance, ni échéance, ni contrôle. |
| `unknown`, `unavailable`, restauré au rechargement ordinaire, perte après la reprise ou changement de liaison | Coupure et verrou, première valeur numérique non assimilée à une acquisition, rétablissement par une variation admissible du champ. Ce chemin n'est pas assimilé à « pas encore d'état ». Une source désactivée dans le registre est refusée. Une suppression annule l'exception native et un verrou déjà posé survit en RAM au rechargement dans le même Core ; à la reprise, aucune preuve positive ne survit. |
| Silence d'EAST, zéro ou faible consommation | Aucun zéro déduit d'un index immobile. À 1 Wh, intervalle moyen idéal d'un quantum `3600/P` s. Dans les fixtures 03 reproduites, à VA fixes : 0 % à 0 W, 20,0 % à 25 W, 63,1 % à 75 W, 84,2 % à 100 W, 100 % de 150 à 12 000 W **en régime établi et sans verrou explicite**. 150 W n'est pas un minimum réel établi. |

Une moyenne calculée sur EAST ne suit pas nécessairement les changements de PF à VA constants. La durée d'attente n'est pas bornée si la progression requise ou la reprise numérique après interruption manque. Ne pas utiliser pour la protection ou la facturation.

## Observation réelle passive

Suivi en temps réel pendant **600 s**, des journaux d'émission de Zigbee2MQTT **2.14.4**. Pas de pilotage ni de changement de configuration ; aucun nouveau contact avec le broker (accès anonyme refusé aux lots précédents), pas de Recorder actif ni d'accès authentifié au bus HA. Seuls le temps relatif, EAST et SINSTS du ZLinky sont utilisés. La fenêtre déjà suivie a ensuite été relue pour appliquer le filtre définitif qui n'amorce pas le calcul avec le premier JSON. Les journaux bruts n'ont pas été enregistrés par le lot.

| Mesure | Résultat et interprétation |
|---|---|
| Émissions | 169 publications valides ; 77 transitions EAST seul, 75 SINSTS seul, 16 sans changement, aucune avec les deux. Intervalles médiane/P95/max : 3,51/7,04/20,12 s. Aucun âge par champ ni réception HA déduits. |
| Ombre 03/04 sur cette même fenêtre | Même noyau, même sortie sur ces entrées, sans les états initiaux propres à HA. Première estimation 13,06 s après la première publication, seul trou de 18,68 s depuis le début de la fenêtre. Couverture **96,89 %** (581,32 s), dont **6,03 s** en repli EAST (1,04 % du temps couvert). |
| Cadence / variations naturelles | Changements de W/méthode/échéance en continuité : médiane/P95 **6,00/7,05 s** (146 intervalles ; 13,0 % entre 1 et 5 s). Sur 14 sauts SINSTS admissibles avec sortie préalable, réaction dans le même événement d'émission (0 s sur cet axe). Ce n'est pas la latence de HA ou de la puissance active réelle. |
| Charge constante et plage | Aucun palier complet de 60 s au sens du protocole ; pas de qualification réelle à charge constante, à zéro ou à faible charge. Les 581,32 s estimées sont dans la **bande d'estimation** 150–12 000 W ; cela ne prouve ni le minimum, ni le maximum, ni la couverture réelle de cette plage. |
| Cohérence énergétique | Un bloc ≥300 s éligible sur grille calée dès le début, **aucun** intégralement couvert à cause de l'amorçage. Le contrôle causal ancré lorsque l'estimation existe couvre séparément **305,65 s** à **100 %**, écart signé **−0,67 %**. Un seul bloc, EAST déjà utilisé par le modèle, sans étalon indépendant. |

Il n'est donc pas possible de chiffrer la disponibilité, les trous, le délai de démarrage ou la précision instantanée **en production HA**. Le rapprochement honnête avec le lot 03 est la non-régression bit à bit des rejeux et l'égalité 03/04 sur le même flux d'émission ; comparer les pourcentages de fenêtres réelles différentes n'isole pas un effet. Agrégat privé final : SHA-256 `ea4de164e142fcc0e900f61d51f4e2031e88fc2bc5caf4b6efbbfdbf7dca9336`.

## Comptabilité et sorties

Les quatre sorties restent **puissance active estimée (W)**, **énergie calculée (kWh)**, **écart énergétique signé (kWh)** et **erreur énergétique signée (%)**. Identités d'entrée et des capteurs conservées pour les entrées v2. Le ledger confirme un total absolu sur disque, sans intégrer les trous ni reprendre EAST pour combler ou corriger. Le contrôle utilise les mêmes bornes EAST pour le calcul et la référence, seulement pour des blocs ≥300 s avec ≥10 quanta et 100 % de couverture. Les kWh EAST restent la référence officielle ; la cohérence calculée ne valide pas la précision active instantanée.

## Paquet, compatibilité et diffusion

Version **0.1.0-alpha.2**, minimum déclaré et seul qualifié **Core 2026.12.1**, qui livre le Marketplace successeur de HACS. Structure et métadonnées compatibles avec l'archive source GitHub ; icône originale 256×256 ; FR/EN ; dépendances externes de l'intégration : aucune. Le ZIP local est déterministe, sur liste blanche, sans données privées. Le test isolé utilise le véritable lecteur d'archive Marketplace du Core pour lire les métadonnées, résoudre l'arbre et extraire l'intégration ; le téléchargement GitHub, la découverte du dépôt distant et le parcours UI Marketplace intégral ne sont pas exécutables sans une publication distincte.

- ZIP local : `$PF_PRIVATE_EVIDENCE/powerfusion-0.1.0-alpha.2.zip` (72 878 octets, 20 fichiers). SHA-256 `d2c0424775dfd4b4769becced46770da6af548140d4992e1614160dc369bda37`, identique entre deux builds hôte et le Python 3.14.10 de l'image Core. Ne pas redistribuer ce ZIP.

Aucun fichier de licence ni attribution de mainteneur/dépôt confirmée dans le dépôt initial. Pas de licence inventée. Les URL en `powerfusion.invalid` sont **délibérément non publiables** ; le garde-fou de livraison refuse le paquet en l'état. L'action HACS et Hassfest sont préparées en CI sans droit d'écriture, sans commentaire distant et sans publication. L'action HACS GitHub nécessite le dépôt effectif ; elle n'a pas été exécutée à distance. Hassfest officiel a validé localement le manifeste, la marque, le flux et les traductions dans un conteneur sans réseau ; le workflow a passé `actionlint 1.7.12`. Aucun autre Core, installation ancienne HACS ou inscription au catalogue par défaut n'est qualifié.

## Références préservées

Les deux CSV historiques sont bit à bit identiques. Les trois partitions du rejeu 03 sont identiques aux preuves scellées (validation `ad096f4a…`), le rejeu 02 reste `493b28da…`. Aucun signal hors ZLinky/TIC n'a été décodé pour l'analyse du lot. Les versions et méthodes des lots 00–03 restent dans Git et les preuves privées restent hors dépôt.

- **82 tests Python** sur l'hôte et le Python 3.14.10 de l'image Core ; **77** sur l'archive Git `aaf3604`. Le scénario 03 historique complet est passé sur cette archive. Les analyses de l'observation live re-filtrée se reproduisent à l'octet près sur la même fenêtre.
- `check_02.py` valide migration v1→v2, refus d'une v1 incompatible, contrôle signé, Recorder, checkpoint concurrent, SIGKILL, reprise et démontage. `check_04.py` utilise le ZIP réel : flux UI, quatre entités, égalité/expiration, sauts de projection, restauration, mémoire des pertes pendant le gel, démarrages, rechargement, retrait et retour au code `aaf3604` avec les mêmes identifiants et le même ledger. Aucun test n'emploie la configuration de production.

## Audit indépendant et décision

| Étape `quality-high` | Verdict et corrections |
|---|---|
| Initial | **FAIL** : source déjà désactivée traitée comme absente ; suppression explicite pouvant emprunter la voie de démarrage ; verrou perdu après rechargement avec SINSTS toujours absent. |
| Contre-audit ciblé cycle 1 | **FAIL** : source désactivée refusée et suppression désarmant l'exception native validées ; restaient le verrou perdu au rechargement (P1) et le témoin natif conditionnel (P2). |
| Contre-audit ciblé cycle 2 | **PASS** : transfert des seuls verrous en RAM après déchargement réussi et voie native exclue au rattachement. Témoin positif exigeant état initial bloqué, compteur de reprise native, puis nouvelles progressions EAST sans preuve SINSTS. Le témoin négatif maintient le verrou, la puissance et le contrôle indisponibles, le dernier cumul et l'encours inchangés. Aucun cycle supplémentaire. |

L'audit indépendant est une revue en lecture seule : pas d'exécution de tests par l'auditeur, ni contrôle indépendant de l'index, du ZIP privé ou des permissions effectives des workflows `.github`. Les résultats de ce rapport et la validation locale du workflow sont les résultats Build. `check_02.py` et `check_04.py` finaux passent sur le vrai Core isolé. Le ZIP vérifié correspond aux 20 fichiers de l'index Git.

| Priorité | Résiduel |
|---|---|
| P0 / P1 | Aucun constat technique démontré après le contre-audit final. |
| P2 — diffusion | Licence, titulaire, dépôt et mainteneurs à confirmer. Le garde-fou de diffusion locale refuse ces métadonnées ; validation HACS/GitHub et installation à distance à réaliser seulement après autorisation. |
| P2 — limites expérimentales | Pas de précision instantanée ni de disponibilité HA démontrée en production. À faible charge ou après une coupure explicite sans variation SINSTS, l'abstention reste possible. Panne disque persistante : la tranche non durable peut être perdue, sans rattrapage. |
| P3 | Compatibilité autres versions non éprouvée ; l'échantillon d'émission est court et ne comporte pas de palier de VA qualifié. |

L'absence de référence instantanée indépendante n'interdit pas, à elle seule, une alpha étiquetée expérimentale. Le **NO GO** vient ici des droits/métadonnées non confirmés et du canal distant non qualifié. La [procédure conditionnelle](LIVRAISON_ALPHA.md) décrit les vérifications restantes. Pas de remote, push, tag, pré-release, publication, déploiement ou lot suivant. La base reste `aaf3604` ; le commit de consolidation locale est celui indiqué avec le présent rapport.
