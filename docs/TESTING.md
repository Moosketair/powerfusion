# Reproduction et qualification

## Tests Python et simulations

Depuis la racine, sans Home Assistant ni dépendance externe :

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 python3 tools/benchmark.py --seed 701 > /tmp/opencode/pf-701.csv
PYTHONDONTWRITEBYTECODE=1 python3 tools/benchmark.py --seed 12345 > /tmp/opencode/pf-12345.csv
cmp benchmark.csv /tmp/opencode/pf-701.csv
cmp benchmark_validation.csv /tmp/opencode/pf-12345.csv
```

Le dossier de sortie peut être remplacé par un dossier temporaire local hors Git. `TEST_RESULTS.txt` est le témoin livré avec le prototype, pas un journal généré à chaque exécution. Le commit racine `8a78db6` conserve les 15 tests d'origine et les CSV bruts. Les nouveaux tests couvrent les rapports asynchrones modélisés, la remise à zéro, les interruptions, la causalité du préfixe et les règles de rejeu segmenté. Les timestamps invalides et le recul horloge sont injectés dans l'unité d'appariement, pas dans l'horloge du serveur.

## Core réel dans un labo Docker

Production : lecture seule de la version (`docker exec homeassistant python -m homeassistant --version`) et de l'identifiant image (`docker inspect --type container --format '{{.Image}}' homeassistant`). Aucun fichier de configuration inspecté.

```bash
bash tests/ha_lab/run.sh
PF_LAB_CHECK=check_03.py bash tests/ha_lab/run.sh
```

Images locales épinglées au Core 2026.12.1 (`af38cf2f…`, Python 3.14.10) et à Mosquitto (`7b68caf9…`). Les variables `PF_CORE_IMAGE` / `PF_BROKER_IMAGE` permettent de référencer les mêmes images locales par identifiant complet. Le test vérifie explicitement la version du Core cible ; le probe utilise des détails internes de cette version. Docker doit supporter un bridge interne en mode `isolated`. Aucun pull, aucune association à un réseau ou volume de production, aucun port publié ; Mosquitto écoute sur le loopback du Core isolé. Le dépôt est monté en lecture seule et la config est créée dans le conteneur. Le script supprime ses seuls conteneurs et son réseau au terme du test.

Le scénario exerce les API REST et WebSocket utilisées par l'interface, pas les clics/rendus du navigateur. Les entrées MQTT factices ne parlent pas au vrai Zigbee2MQTT. Les tests incluent silence de 30 s, réémission d'une valeur en cache, valeurs identiques valides, reprise, redémarrage du processus Core, suppression des entrées puis retrait des fichiers dans le labo. Le probe, copié séparément et jamais fourni dans `custom_components/powerfusion`, compte les vrais abonnements et timers, et demande explicitement une compilation de statistiques Recorder pour éviter d'attendre une frontière de cinq minutes. Il ne valide pas toutes les bases distantes ni les politiques Recorder de production.

Depuis le lot 02, le scénario par défaut est `tests/ha_lab/check_02.py` : deux ZLinky simulés par MQTT, migration à partir de copies privées de la config et du registre au format d'entrée v1 (incluant le refus non destructif et attendu d'une paire incompatible), réattribution de noms à un autre compteur, contrôle avec horizon ramené à 10 s par le probe pour l'interface (300 s testé par intégrale indépendante en Python pur), échéance observable, arrêt brutal pendant un checkpoint en vol, reprise et nettoyage. Une fixture séparée commande le retour de l'exécuteur pour tester le concurrent arrêt/retrait, le refus de décharger après échec disque et le réessai. L'ancien scénario `check.py` et ses preuves appartiennent aux commits 00/01.

`check_03.py` ajoute deux capteurs sur le même JSON MQTT, avec et sans `force_update`, un faux saut de l'horloge murale de projection (pas de changement d'heure système), les égalités observables dès le premier événement, et le repli EAST visible. Le test distingue un SINSTS restauré au rechargement d'un démarrage sans aucun état SINSTS ; dans les deux cas l'entrée attend une variation numérique après le premier nombre. Une perte pendant un checkpoint final en échec ou un aller-retour de liaison dans la même action du labo ne doivent pas être masqués par le repli. Dans le conteneur, un processus auxiliaire est tué avant le renommage puis après, avant la synchronisation du répertoire ; un autre test force l'échec de cette synchronisation et vérifie le réessai sur la valeur absolue. Ces tests ne simulent ni perte d'alimentation ni garantie matérielle du disque.

## Comparaison du lot 03 hors ligne

```bash
PYTHONDONTWRITEBYTECODE=1 python3 tools/replay_03.py --stage validation
PYTHONDONTWRITEBYTECODE=1 python3 tools/replay_03.py --profile
```

Sans `--bundle`, seules les fixtures synthétiques sont utilisées. Pour le jeu privé scellé 01, ajouter `--bundle "$BUNDLE_01"` en lançant séparément `--stage exploration`, `tuning` et `validation`. Les sorties de rejeu réelles restent hors dépôt ; `tools/replay_02.py` reste reproductible indépendamment.

## Paquet et Core du lot 04

```bash
# WORK : dossier temporaire privé neuf, absolu et hors Git
python3 tools/package_alpha.py --out "$WORK/powerfusion-0.1.0-alpha.2.zip"
git archive aaf3604 custom_components/powerfusion | tar -x -C "$WORK"
PF_LAB_CHECK=check_04.py \
  PF_LAB_PACKAGE="$WORK/powerfusion-0.1.0-alpha.2.zip" \
  PF_LAB_ROLLBACK="$WORK/custom_components/powerfusion" bash tests/ha_lab/run.sh
```

Le premier ZIP est lu depuis le montage **lecture seule** par `RepositoryArchive` de Marketplace sur le vrai Core, et ses fichiers sont les seuls fichiers PowerFusion installés par ce test. L'archive 03 ne sert qu'au retour arrière. `bash tests/ha_lab/run.sh` reste la non-régression de migration/stockage. Pour reproduire le scénario 03 complet avec sa politique d'absence ancienne, exécuter `check_03.py` **depuis une archive complète du commit `aaf3604`**. Le scénario 04 réutilise ses vérifications communes, puis teste distinctement le démarrage sans état.

## Lot 05 : alpha.2 → candidat local → retour arrière

```bash
# WORK : dossier temporaire privé neuf, absolu et hors Git
git archive v0.1.0-alpha.2 | tar -x -C "$WORK"
(cd "$WORK" && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -q)
python3 tools/package_alpha.py --release-repository Moosketair/powerfusion --out "$WORK/candidate.zip"
PF_LAB_CHECK=check_05.py PF_LAB_PACKAGE="$WORK/candidate.zip" \
  PF_LAB_ROLLBACK="$WORK/custom_components/powerfusion" bash tests/ha_lab/run.sh
```

Le scénario démarre le code de l'alpha.2 publique, produit un cumul non nul et migre vers le ZIP exact du candidat par le lecteur Marketplace. Il vérifie les valeurs historiques, les quatre identifiants, les sauts UTC, un état EAST invalide traité tard, le redémarrage, le retour arrière, la reprise après réécriture alpha.2 et le retrait. Il mesure séparément les lignes Recorder et les remplacements/octets du ledger sur une fenêtre d'au moins 47 s pendant laquelle EAST progresse, la puissance s'abstient et le cumul ne bouge pas. Il injecte des interruptions autour du remplacement atomique et de la synchronisation du répertoire. La fenêtre ramenée à 10 s par le probe n'affecte que le labo ; le test pur garde les 300 s réels. Ni OAuth ni catalogue/installation HACS distante du candidat ne sont exercés sans livraison.

Dans l'image Core avec le dépôt et l'archive de référence montés en lecture seule : `python tools/profile_control.py --reference /reference`. Ajouter `--memory` pour la mesure séparée avec `tracemalloc`. Le rejeu synthétique de huit jours compare un digest par événement (puissance, méthode, échéance, états, Wh et temps couvert), puis mesure le CPU et la taille d'un checkpoint au terme du rejeu.

## Lot 06 : paquet, migration et retour à alpha.3

```bash
# WORK : dossier temporaire privé neuf hors Git
git archive v0.1.0-alpha.3 | tar -x -C "$WORK"
python3 tools/package_alpha.py --release-repository Moosketair/powerfusion --out "$WORK/candidate.zip"
PF_LAB_CHECK=check_06.py PF_LAB_PACKAGE="$WORK/candidate.zip" \
  PF_LAB_ROLLBACK="$WORK/custom_components/powerfusion" PF_CORE_IMAGE="$CORE_IMAGE_ID" bash tests/ha_lab/run.sh
```

Le scénario vérifie le ZIP par le lecteur Marketplace, un ledger et un bloc non nuls d'alpha.3, la conservation de ce bloc, des horizons, de la date de départ, des identifiants et du cumul, une fenêtre à forte charge via l'adaptateur réel, l'abstention après perte explicite, l'écriture atomique et le retour à alpha.3. Les références et les [rejeux séparés](FENETRES_06.md#reproduction) s'exécutent hors production. Le contrôle HACS local valide les métadonnées et le paquet, pas une mise à jour distante non publiée.

## Captures

Les diagnostics v3 ne contiennent plus de trace réutilisable. Pour les preuves v1/v2 historiques : `python3 tools/benchmark.py --diagnostics fichier.json`. Le rejeu v2 respecte le quantum et exige la segmentation ; les données réelles sans référence indépendante n'ont pas de MAE/P95 en W.

`tools/capture.py` reste une alternative REST passive et manuelle. Utiliser uniquement la version courante de cet outil. HTTPS est obligatoire, sauf pour une adresse de boucle locale littérale (`127.0.0.1` ou `[::1]`) ; ce contrôle précède la demande de jeton. L'outil nécessite `last_reported`, exige une connexion directe (sans proxy ambiant ni redirection), abandonne si le fichier ne peut être privé, et s'arrête sur baisse d'un index EAST nouvellement observé même sans SINSTS appariable. Il lit les états séquentiellement, peut perdre des rapports entre deux lectures et ne capture pas la provenance compteur. Sur Core 2026.12.1, le JSON REST déjà sérialisé peut conserver un `last_reported` antérieur après une écriture strictement identique, contrairement au bus : ne pas s'en servir pour mesurer la couverture des rapports ou conclure qu'une source est silencieuse. Conserver les traces hors dépôt, ou dans `powerfusion-local/` (ignoré) sur un système de fichiers privé. Ne jamais déposer de trace réelle ou de diagnostic dans Git.

## Étude hors ligne du lot 01

`tests/test_pilot.py` utilise uniquement des fixtures locales : ouverture immuable d'un instantané SQLite autonome (refus des fichiers auxiliaires WAL), liste blanche, réduction des champs et retrait de l'index de vie par époque, refus d'une date sans fuseau, détection de troncature ou capture non scellée, rejet des états restaurés, séparation des partitions et segments, maintien causal et expiration, chronométrage depuis SINSTS et résolution des sauts rapprochés. Les commandes de collecte et de lecture des traces réelles sont dans [CHARACTERIZATION_01.md](CHARACTERIZATION_01.md). Elles ne font pas partie des tests automatisés et ne doivent pas être relancées sur une production sans autorisation.

## Alpha.5 et moteurs de référence

Les outils autonomes de [l’étude G](LAB_G_07.md) restent disponibles pour comparaison.
Les deux tests sur Core sont distincts et se lancent chacun sur une configuration temporaire neuve. Pour un moteur Docker disposant des images indiquées dans le lanceur, utiliser un dossier privé temporaire neuf et une image Core locale de la version à tester.

```bash
git archive v0.1.0-alpha.4 custom_components/powerfusion | tar -xf - -C "$WORK"
python3 tools/package_alpha.py --out "$WORK/powerfusion-0.1.0-alpha.5.zip"
for scenario in check_07.py check_07_guard.py
do
  PF_CORE_IMAGE="$IMAGE" PF_LAB_CHECK="$scenario" \
    PF_LAB_PACKAGE="$WORK/powerfusion-0.1.0-alpha.5.zip" \
    PF_LAB_ROLLBACK="$WORK/custom_components/powerfusion" bash tests/ha_lab/run.sh
done
```

Le premier test reprend le scénario de migration et de retour arrière du lot 06. Le second contrôle la correction additive avec deux entrées, la fenêtre d’attente, la confirmation décalée, les pertes explicites, la minuterie réelle puis Recorder, le redémarrage et le retrait. La durée du bloc de contrôle est raccourcie à 10 s uniquement dans la fixture de migration. La fenêtre normale de 300 s reste inchangée dans le paquet. Les essais ne connectent aucun compte GitHub à Marketplace.

Le banc de qualification Python utilise des environnements indépendants avec Core 2026.12.1 et 2026.12.2, Recorder SQLite et Mosquitto 2.0.21 sur 127.0.0.1. Il remplace les chemins de montage du lanceur par leurs équivalents temporaires, limite l’inventaire réseau à la boucle locale et désactive la découverte multicast. Aucune modification du composant testé.
