# Macro-lot 02 — Acquisition, estimation et contrôle

**Verdict : PASS AVEC RÉSERVES.** Les contrôles techniques du lot sont qualifiés, pas la précision active instantanée ni la couverture réelle en production. Le ratio asynchrone reste provisoire ; sa forte abstention à VA constants ou à faible charge interdit de recommander un déploiement.

## Situation de départ et périmètre

Base `d312d4e` sur `main`, arbre propre. Le lot 01 montrait 4,15 % de temps estimable sur trois jours de validation Recorder, sans référence active synchronisée. L'architecture exposait six capteurs et n'intégrait pas de compteur calculé durable. Le lot 02 conserve les preuves et les cinq références historiques (`estimator.py`, `sampling.py`, CSV, outils et rapports 00/01). Aucun signal de pince n'entre dans l'extraction TIC, les tests ou les calculs. Le fichier historique Recorder est contrôlé globalement pour son empreinte ; le rejeu ne décode que les lignes EAST/SINSTS.

## 02.A — Provenance et observation

Registre HA : `sensor.example_zlinky_east` et `sensor.example_zlinky_sinsts`, même LiXee `ZLinky_TIC`, métadonnées MQTT associées aux canaux `EAST` et `SINSTS`. Core de production constaté : **2026.12.1**, ID image `sha256:af38cf2f6674a6337d1a16fd7f8ec9f27bea24152d278c341afeed2cc40f78a9`. Aucun paramètre ni capteur modifié. La tentative de connexion locale anonyme au broker a reçu CONNACK `0x05` (non autorisé) ; aucun secret repris, aucune publication. Ni capture directe broker ni observation exhaustive du bus HA n'étaient accessibles par ce chemin. Pas de nouvelle lecture de la base Recorder active.

Sur **20 minutes de logs d'émission** : 369 messages ZLinky, aucun malformé ; cadence médiane/P95/max **2,94 / 7,04 / 13,08 s**, aucun intervalle entre messages >30 s dans ce fragment. Parmi 368 transitions, **178** EAST seul, **158** SINSTS seul, **32** sans changement, **0** les deux. Les 369 logs possèdent les deux champs : cela ne prouve pas qu'ils sont renouvelés ensemble. `last_seen` précède le log en médiane de 0,517 s (P95 0,972 s) et se répète ; ce n'est pas un timestamp par champ. `current_date` ne change que deux fois, `acquisition_interval` ne change pas. `rms_current` et `rms_voltage` changent 14 et 16 fois, `active_power` et sa variante de phase une fois chacune ; l'autre apparent de phase testé est absent. Aucun de ces champs n'autorise à remplacer SINSTS, à dater EAST, ou à fabriquer une référence indépendante. Résolutions constatées au lot 01 : 1 Wh et 1 VA.

Les écarts temporels des écritures HA sur paires acceptées au lot 01 étaient **18 ms médiane / 1,03 s P95**, sous sélection. Il s'agit de réception HA, pas de synchronicité physique. La répétition d'un champ est compatible avec du cache ou une mesure renouvelée identique ; en cas de changement, une ancienne valeur différente republiée peut encore tromper le filtre. La cadence directe au broker et la disponibilité *en production du nouveau runtime* ne sont donc pas chiffrées. Le journal d'émission n'est ni ce broker ni le rejeu Recorder.

## 02.B/C — Acquisition et candidats

L'algorithme utilise les événements de HA, sans sondage et sans snapshot restauré. Les valeurs égales ne renouvellent pas la fenêtre en l'absence de provenance. Le maintien d'une valeur utilisable ou du ratio est plafonné à 30 s. La borne apparente est intégrée causalement avant chaque arrivée d'EAST, sans rapprochement obligatoire à ±2,5 s. Valeur invalide, source inconnue, état restauré, échéance ou recul d'EAST coupe la continuité ; la sortie s'abstient si les preuves sont insuffisantes.

Hypothèses figées dans [PROTOCOL_02.md](PROTOCOL_02.md). Aucune adaptation des paramètres au jeu de validation. Sur Recorder exploration (3 j) et réglage (1 j), aucun des modèles n'a obtenu de temps estimable : aucune calibration. Ce Recorder est l'export historique du lot 01, qui ne permet pas de reconnaître les états HA restaurés ; le nouveau runtime les refuse. Le rejeu par journal provient de **l'heure historique scellée (1 149 messages)**, pas des 369 messages observés au §02.A. Ses trois partitions de 20 min recouvrent Recorder et ne sont pas indépendantes.

### Comparaison chiffrée

Écart énergétique **absolu** en %, fenêtres communes d'au moins 300 s, bornées par les mêmes écritures EAST pour tous les modèles, uniquement à couverture complète. Il ne reproduit pas l'indicateur du lot 01 basé sur d'autres bornes : `fixed` valait 1,12 % selon l'ancien calcul, contre 1,02 % sur les bornes communes ici. Validation Recorder 2 j : **34 blocs** (`7d6024b8754bf9ff4c19c0cddadcb3c47ab9e7e6e0097d9f9f41282d57039451`) ; validation sur le journal historique 20 min : **2 seulement** (`79ee98cf7be64ce2c79898ae7562a192239916a775bbeac409032b55c2a4e974`). Les empreintes identifient les intersections strictes identiques pour les neuf lignes.

| Méthode | Couverture Recorder 2 j | Écart Recorder | Couverture journal | Écart journal |
|---|---:|---:|---:|---:|
| `derivative` historique | 6,23 % | 1,28 % | 98,59 % | 5,90 % |
| `fixed` historique | 6,23 % | 1,02 % | 98,59 % | 6,23 % |
| `multiscale` historique | 6,23 % | 1,04 % | 98,59 % | 9,07 % |
| `adaptive` historique | 6,23 % | 4,26 % | 98,59 % | 16,55 % |
| `regime` historique | 6,23 % | 4,11 % | 98,59 % | 15,56 % |
| Dérivation asynchrone bornée | 6,27 % | 1,25 % | 97,50 % | 1,26 % |
| PF constant 0,8 sans calibration | 6,27 % | 10,95 % | 97,50 % | 16,04 % |
| **Ratio glissant 60 s asynchrone** | **6,27 %** | **0,98 %** | **97,50 %** | **2,26 %** |
| Ratio, égalités autorisées (ablation, non embarqué) | 6,27 % | 0,98 % | 97,50 % | 6,45 % |

- À fenêtre Recorder **identique** au lot 01 (3 j), 4,15 % de temps estimable pour les historiques contre **4,18 %** pour les nouveaux. Ce n'est pas un gain de disponibilité significatif. Sur les partitions d'émission d'exploration/réglage, l'ablation remonte 97,76/96,77 % à 98,85/98,72 % mais passe de 1,47/1,63 % à 6,45/4,85 % sur deux blocs chacun.
- **Réactivité par rapport à SINSTS observé** : Recorder, le ratio répond aux 400/400 sauts avec base disponible dans la même arrivée (0 s sur l'axe du rejeu), `old_fixed` 399/400 (P95 0,040 s parmi les réponses), dérivée asynchrone 334/400 (P95 13,13 s). Ce critère interrompt l'attribution au saut suivant ou à un trou, et ne date pas la vraie transition de P ni le traitement réel en production.
- **Stabilité et pertes assumées** : synthétique à VA constants modérés, couverture 99,81 % pour `old_fixed` contre 0,36 % pour le ratio strict ; avec une oscillation de 1 VA à puissance active modérée stable, 99,81 % → 99,53 % et écart-type des sorties échantillonnées 19,34 → 2,30 W. À 75 W quantifiés, 99,81 % → **0 %**, donc aucune MAE/stabilité exploitable pour le modèle strict. L'absence de mesure ne vaut pas une erreur nulle. Aucune MAE instantanée réelle mesurable.
- **CPU/mémoire du noyau**, mêmes 1 440 événements synthétiques, Python hôte 3.13 : médiane en µs CPU/événement **10,23 / 1,28 / 1,36** ; pics `tracemalloc` **153 672 / 7 072 / 7 048 octets**, pour ancien chemin `Sampler` à deux modèles avec historique, ratio seul et dérivée seule. Ne mesure ni le processus HA, ni l'I/O de persistance. Le runtime borne sa fenêtre de travail à 256 points ; calcul et comptabilité n'ont pas besoin de conserver une trace.

**Candidat recommandé pour des essais, pas pour un déploiement :** ratio glissant asynchrone. Il transmet les variations de SINSTS sans attendre la dérivation d'EAST, bat le PF nominal sur les deux fenêtres contrôlées et présente des résidus proches du meilleur. La dérivée est meilleure sur les deux blocs du journal de validation et plus stable dans un cas synthétique : garder les deux en référence. Le profil de couverture à VA constants et faible charge exclut toute validation générale du candidat.

## 02.D/E — Énergie et entités

Intégrale causale par maintien borné de P ; pas de correction, compensation rétroactive, import d'index ni intégration pendant les trous. Deux bornes de **réception EAST identiques** pour ΔEAST et l'intégrale sur le bloc. Contrôle signé publié uniquement si couverture 100 %, horizon ≥300 s et ΔEAST ≥10 quanta. `ratio` : biais énergétique signé **+0,21 %** sur les 34 blocs Recorder communs, **+1,74 %** sur les deux blocs du journal. Contrôle utilisant EAST également en entrée de l'estimation : aucune preuve métrologique indépendante.

Sur des blocs communs Recorder, le ratio passe de **3,75 %** à 60 s (165 blocs) à **0,98 %** à 300 s (34) et **0,31 %** à 900 s (10). Le journal passe de **6,09 %** (17 blocs) à **2,26 %** (2), puis aucun bloc à 900 s. Les fenêtres changent avec l'horizon : l'écart plus faible n'établit pas une précision supérieure. 300 s est un compromis d'observabilité et de quantification sans multiplier les capteurs. Voir [architecture](ARCHITECTURE.md).

Exemple vérifié en test Python sur une fenêtre de **300 s** : EAST **0,270000 kWh**, intégrale non corrigée **0,269570 kWh**, différence **−0,000430 kWh**, taux **−0,1594 %**, couverture **100 %**. Un trou ou un ΔEAST insuffisant retire le résultat plutôt que d'afficher 0 %.

Quatre entités : **W estimés**, **kWh calculés**, **écart signé kWh**, **erreur signée %**. Seuls W (`measurement`) et kWh calculés (`total_increasing`) alimentent des statistiques. Recorder ne doit pas être supposé interpréter `valid_until` : sa moyenne native n'est pas cette intégrale. Le total public ne progresse qu'après écriture atomique privée. L'arrêt propre tente de confirmer le reste ; un disque toujours indisponible ne bloque pas l'arrêt de Core. À la reprise, seul le total écrit est utilisé. Un intervalle non écrit peut être perdu, jamais reconstitué à partir d'EAST. Le `SIGKILL` qualifie un checkpoint bloqué dans l'exécuteur **avant** l'appel atomique, pas une coupure pendant le remplacement du fichier.

Migration v1→v2 : maintien de l'ID de l'ancienne puissance `fixed`, cinq sorties obsolètes retirées après chargement réussi, aucune autre puissance publique. Refus non destructif d'une paire v1 incompatible ; le cumul ne suit pas les anciens noms d'entités vers un autre compteur. Dépendances d'interface des cinq anciennes entités à revoir avant toute installation.

## Qualification, audit et anomalies résiduelles

- **47/47** tests sur l'archive de référence, **61/61** dans le lot qualifié ; cinq estimateurs et deux CSV synthétiques du lot 00 inchangés. Rejeu du lot 02 à l'octet près ; vérifications de syntaxe et `git diff --check` réussies.
- **Vrai Core isolé 2026.12.1**, code de sortie 0 : config et provenance MQTT, deux entrées, migration et refus non destructif, quatre sorties, statistiques Recorder effectivement interrogées, borne de validité sur égalité, arrêt brutal avec checkpoint bloqué, reprise sans double comptage, remplacement de compteur refusé, rechargement et démontage. Le labo utilise des ZLinky simulés ; aucun des tests n'est un déploiement. La concurrence arrêt/retrait et le refus de décharger sur échec disque ont aussi été testés sur fixture contrôlée.
- **Audit indépendant quality-high initial : FAIL**, 5 P1 et 2 P2 ; corrections sur fermeture et disque, identité de source et migration, échéance publiée et comparaison des fenêtres, quanta en kWh et documentation des jeux. **Contre-audit ciblé cycle 1 : PASS AVEC RÉSERVES**, les sept constats initiaux levés. Aucun deuxième cycle nécessaire.

| Priorité | Résiduel |
|---|---|
| P0 / P1 | Aucun défaut bloquant démontré au contre-audit. |
| P2 | `valid_until` est une projection UTC de la borne monotone : un saut de l'horloge murale peut faire diverger l'attribut déjà publié. Le cumul interne reste monotone dans son horloge et ne prolonge pas l'estimation. Les statistiques natives Recorder ne sont pas un contrôle intégrant cette borne. |
| P2 | Le reste non écrit n'est pas garanti sur panne disque persistante ou arrêt brutal ; aucune réintégration à la reprise. Pas de test de coupure *pendant* le remplacement du fichier. |
| P2 | Fraîcheur physique par champ, disponibilité directe du candidat et précision instantanée non démontrées ; abstention importante à VA constants/faible charge et peu de blocs indépendants. |
| P3 | Autres Core et prérequis HACS non qualifiés ; aucun lancement de livraison. |

## Preuves reproductibles et limites résiduelles

L'emplacement privé du jeu scellé n'est pas publié ; utiliser `$PF_BUNDLE_01` pour le définir. Aucun journal brut ni donnée privée dans Git. Les agrégats de ce lot sont hors Git dans `$PF_PRIVATE_EVIDENCE/`.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
bash tests/ha_lab/run.sh
PYTHONDONTWRITEBYTECODE=1 python3 tools/replay_02.py --bundle "$PF_BUNDLE_01"
PYTHONDONTWRITEBYTECODE=1 python3 tools/replay_02.py --profile
```

Rejeu SHA-256 `493b28da928719265e90fc57b5b95349b8eba0b51f37afeabd532cce37ca4ad0`. Fragment d'émission agrégé SHA-256 `0b038f2e76d7e6084b1db55ef557583adf96e6c88806c204efa1fd69d31fbdb0` (`docker logs --timestamps --since "$PF_OBS_START_UTC" --until "$PF_OBS_END_UTC" zigbee2mqtt`, filtré uniquement par `tools/tic_observe.py` sur le topic ZLinky exact ; disponibilité selon rétention, pas d'archive brute).

Pour le prochain lot, prioriser une preuve d'actualisation par champ via un accès autorisé déjà existant, surtout pour les égalités, avant de chercher 99 % de couverture. Puis confronter les deux candidats simples à plusieurs charges et à une référence indépendante uniquement si elle est déjà accessible ; ne pas imposer achat, pince ou apprentissage. Aucune publication, release ou opération du lot suivant autorisée ici.
