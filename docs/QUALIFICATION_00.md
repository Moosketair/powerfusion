# Registre du macro-lot 00

**Verdict : PASS AVEC RÉSERVES.** Qualification technique réussie sur le vrai Core 2026.12.1 en labo isolé. Ni fraîcheur au compteur ni précision instantanée sur l'installation ne sont démontrées. Ce verdict n'autorise pas de déploiement.

Audit indépendant initial : **FAIL**, deux constats P1 et quatre P2 dans la capture, le rejeu, la documentation de la métrique ou le nettoyage du labo. Après corrections et nouveaux tests, contre-audit ciblé cycle 1 : **PASS** sur les six constats. Aucun nouveau cycle.

## État de départ

Prototype 0.1.0-alpha.1, 19 fichiers, aucun dépôt Git préexistant. Cinq comparateurs Python, deux modèles exposés, six entités par entrée, acquisition par lecture de snapshots toutes les secondes, diagnostic RAM, capture REST optionnelle et deux simulations déterministes. Manifeste de composant local sans dépendances externes et structure HACS non publiée. Pas de preuve Core réel fournie initialement, de trace ZLinky exploitable ni de référence instantanée.

Base initiale conservée dans `8a78db6` (`main`). Aucun algorithme dans `estimator.py` n'a été changé. Aucun remote, push, déploiement, publication, ni montage de configuration de production.

## Anomalies

| Niveau | Constat | Traitement |
|---|---|---|
| P0 | Aucune anomalie critique identifiée dans le périmètre. | Intégration passive, essais hors production. |
| P1 | Des valeurs anciennes peuvent acquérir un nouveau timestamp HA ; des publications MQTT identiques peuvent au contraire être supprimées avant toute écriture HA. | Réserve ouverte ; pas de moyen générique de prouver la fraîcheur physique à partir de ces seules entités. Cas reproduits en labo, configuration réelle inchangée. |
| P1 | Pas de référence de puissance active indépendante, donc aucune preuve de précision instantanée réelle. | Réserve ouverte ; protocole de référence à autoriser avant le lot 01. |
| P1 | L'outil REST optionnel pouvait transmettre le jeton à un proxy ambiant et manquer une baisse d'EAST hors paire. | Proxies explicitement désactivés ; la baisse est vérifiée à chaque nouvelle lecture EAST fraîche, avant de lire les VA. Test avec deux serveurs HTTP locaux et scénarios de baisse hors paire. |
| P2 | Sondage par snapshots : pertes possibles entre ticks, snapshots au rechargement, expiration calculée à partir du milieu de la paire, reset énergétique découvert seulement au prochain appariement. | Remplacé par des événements ciblés (y compris les écritures identiques réellement émises), une expiration depuis la plus ancienne observation et une segmentation dès rupture détectée. |
| P2 | Diagnostic v1 : un reset pouvait révéler l'ancien index absolu par le décalage global ; le rejeu ignorait le quantum et les coupures brèves connues. Diagnostic indisponible si le runtime avait été retiré. | Offset par segment, quantum transmis et respecté, rejeu des formats v1 et v2 ; réponse vide si l'entrée n'est pas chargée. |
| P2 | La capture REST peut manquer les écritures identiques (timestamp JSON sérialisé en cache sur ce Core). Le CSV pouvait aussi hériter de permissions trop larges. | Limite de fraîcheur documentée ; création exclusive privée, sans écriture de trace si les droits ne peuvent pas être garantis. |
| P2 | Le rejeu pouvait traiter un v2 incomplet comme un v1 ; l'intégration sur les milieux des paires n'est pas celle des publications HA. | Segment exigé dans un v2 ; vraie fixture v1 encore lisible. Axe de cohérence et limites de causalité temporelle du rejeu précisés. |
| P2 | Synthèse conditionnelle aux résultats présents ; profils du banc ni physiques ni externes, synchronisation parfaite des deux variables en entrée, absence de latence acquisition. | Réserve ouverte ; conservé comme banc de comparaison reproductible et non validation. |
| P2 | Le piège de nettoyage du labo pouvait interrompre ses retraits au premier échec Docker. | Les trois ressources sont traitées indépendamment et l'échec reste visible, vérifié avec un Docker factice. |
| P3 | Quantum non fini potentiellement accepté par coercition ; dossier HACS incomplet et compatibilité 2026.11 non démontrée. | Validation du quantum en UI ; publication et validation d'autres versions hors lot. |

## Reproductibilité

- Au commit initial : **15/15** tests. Après les corrections : **33/33** tests Python, plus validation syntaxique Python/JSON et shell. Les 33 tests incluent les scénarios d'origine (adaptés à l'interface événementielle pour l'acquisition) et 18 cas supplémentaires.
- SHA-256 :
  - `benchmark.csv`, graine 701 : `dadf0b3371353c520e97a521d5287a5334327109ef7dbf86983f6c15b84f91ce`
  - `benchmark_validation.csv`, graine 12345 : `05884c674b580d88fe7d3d0f464240f2afb05daac77778d81b173043af35690c`
- 40 lignes de résultats par graine (8 scénarios × 5 modes). Chaque mode : 83 blocs par graine (11 pour 7 scénarios, 6 pour `outages`). Chaque valeur du tableau est une moyenne non pondérée des 8 scénarios, pas un score sur une installation.

| Mode | MAE W 701 / 12345 | Moy. des P95 W 701 / 12345 | Écart absolu énergie blocs % 701 / 12345 |
|---|---:|---:|---:|
| `derivative` | 109,81 / 109,41 | 492,50 / 510,10 | 10,02 / 9,99 |
| `fixed` | 44,41 / 44,18 | 147,76 / 147,44 | 3,36 / 3,27 |
| `multiscale` | 48,94 / 48,15 | 140,71 / 137,96 | 3,57 / 3,27 |
| `adaptive` | 49,85 / 49,19 | 177,83 / 175,05 | 5,82 / 5,31 |
| `regime` | 43,24 / 41,69 | 163,11 / 154,19 | 4,24 / 3,81 |

Exemple : sur `hidden_pf` en graine 12345, `fixed` donne 51,5 W de MAE contre 83,9 W pour `regime`. Aucun classement définitif. Voir la [méthode](SCIENTIFIC_METHOD.md) pour les biais, formules et axes non mesurés.

## Core et isolement

Version production relevée par commande de version seule : **2026.12.1**. Image locale identique au Core de qualification : `sha256:af38cf2f6674a6337d1a16fd7f8ec9f27bea24152d278c341afeed2cc40f78a9` (`ghcr.io/home-assistant/home-assistant@sha256:fabc5f84d03dec802ed41cf744f6b66440d5b02a93ab5760d30e6b18d0abd630`), Python 3.14.10. Le scénario `bash tests/ha_lab/run.sh` a validé tous les contrôles ci-dessous (code de sortie 0). Protocole dans [TESTING.md](TESTING.md).

| Contrôle | Critère contrôlé par le scénario Docker |
|---|---|
| Chargement et configuration | API de flux UI, validation des unités/sources et du quantum, doublon refusé ; deux entrées chargées, douze identifiants distincts. |
| États et unités | Publications MQTT décalées, égalité réellement écrite sur le bus, valeurs et métadonnées W/%, s ; copie d'un cache publiée et suppression par MQTT par défaut distinguées de la simple égalité de valeur. |
| Recorder | Lecture d'un historique non nul puis vérification des unités et de la présence des moyennes à cinq minutes compilées par le vrai Recorder SQLite. |
| Ruptures | Appariement refusé hors seuil puis reprise, état indisponible, reset d'index, expiration lors d'un silence réel ; pas de continuité fictive. |
| Cycle de vie | Deux rechargements, désactivation/réactivation, redémarrage du processus, retrait des entrées puis des fichiers. Les identifiants sont stables au rechargement ; le probe compte les deux familles de callbacks et le timer de chaque entrée jusqu'au démontage complet. |
| Diagnostics | Téléchargement HA v2 avec temps relatifs, delta par segment, pas de référence absolue d'index ou de nom des sources dans la charge utile ; aucune trace pour une entrée désactivée. |

## Suite recommandée

Mesurer séparément fréquence des écrits HA et fréquence des rapports physiques, caractériser la politique de cache/quantification réellement vue pour EAST et SINSTS, puis obtenir une référence active indépendante synchronisée. Préenregistrer les métriques et critères de couverture avant toute adaptation ou sélection de modèle. Aucune opération du macro-lot 01 autorisée par le présent rapport.

## Fichiers du lot

- Intégration : `sampling.py`, `sensor.py`, `config_flow.py`, `diagnostics.py`, `strings.json`, `translations/en.json` et `translations/fr.json` dans `custom_components/powerfusion/`.
- Outils : `tools/benchmark.py` et `tools/capture.py`. Tests : `tests/test_estimator.py`, `tests/test_diagnostics.py`, `tests/test_capture.py`, `tests/test_replay.py`, `tests/test_ha_cleanup.py` et le scénario isolé sous `tests/ha_lab/`.
- Documentation : `README.md`, `AGENTS.md`, les documents sous `docs/`, et `.gitignore` pour les caches Python, la capture REST au nom par défaut et le dossier de données locales. Ni le fichier des estimateurs, ni le manifeste, ni HACS, ni les CSV d'origine n'ont été modifiés.

Depuis `main`, `git diff --name-status 8a78db6 HEAD` indique la liste exacte des fichiers consolidés dans Git. Le volume FUSE peut nécessiter `git -c safe.directory="$PWD"` à la place de `git` depuis la racine.
