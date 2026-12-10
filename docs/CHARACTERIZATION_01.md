# Macro-lot 01 — Caractérisation réelle

**Verdict : PASS AVEC RÉSERVES.** Deux traces réelles ont été caractérisées et les cinq estimateurs inchangés comparés. La fraîcheur physique par champ, la précision instantanée réelle et la représentativité sur les faibles charges et régimes PAC ne sont pas établies. Aucun choix de modèle ni déploiement.

Base : `73c5203`, branche `main`. Aucun capteur, réglage, estimateur ni code de production modifié. Aucun déploiement, service appelé, commande électrique, achat, publication HACS ou accès à des jetons. Les opérations sur l'installation ont consisté en lectures de Recorder et de métadonnées ciblées, lecture des journaux Zigbee2MQTT et essai de connexion MQTT anonyme refusé. Pas de modification de la configuration pour obtenir davantage de données.

## Jeux réels et méthode

| Jeu | Fenêtre UTC | Contenu et confidentialité |
|---|---|---|
| Recorder HA | 6 jours ; coupure exploration/validation à mi-parcours | 215 123 lignes de sept sources sélectionnées. EAST et SINSTS, plus cinq canaux PJ pour les étiquettes indicatives. |
| Journal d'émission Zigbee2MQTT | 1 heure ; coupure à 30 minutes | 1 149 messages Linky. Comparaison avec la même heure Recorder : ce sont des observations du même système, non deux validations indépendantes. |

[Protocole fixé avant la comparaison](PROTOCOL_01.md). Aucun paramètre ajusté sur la partition d'exploration, aucun état d'estimateur transféré à la validation. Les fichiers privés sont conservés dans le dossier utilisateur local de l'étude, hors dépôt (dossier `0700`, fichiers `0600`). Temps relatifs, alias, unités normalisées et EAST remis à zéro après chaque rupture d'index ; pas d'index absolu, topic, numéro de série, site, identité MQTT ou jeton exporté. Les profils relatifs restent des données privées. Les deux exports initiaux ont terminé avec succès ; un manifeste scelle leur taille, nombre de lignes, empreinte et fenêtres. Il garantit l'intégrité de la copie, pas l'exhaustivité des observations de chaque canal.

Limite de la collecte initiale : ouverture SQL en lecture seule de Recorder actif alors qu'un WAL existait ; `mode=ro` et `query_only` ne prouvent pas l'absence d'effet auxiliaire SQLite. Aucun effet de ce type n'a été constaté, et cette procédure n'est plus prescrite. L'export initial ne conservait pas non plus le marqueur HA `restored` : impossible de le rétablir sur ces traces. Le manifeste marque cette limite. L'outil révisé ne travaille que sur une copie SQLite autonome cohérente hors production, en mode immuable, et traite un état numérique restauré comme invalide. Aucune nouvelle collecte en production n'a été faite après l'audit.

- `recorder.jsonl` : SHA-256 `19e18f14e91a060f9bc5663ec13c4c55508152bed21b41dc9efbac6976ac8886`
- `zigbee2mqtt.jsonl` : SHA-256 `f60fb6aa2ee754a8fb12b801105a306ffa2d7e1ce04ae1852ac3ab85f4d983e9`
- Manifeste du jeu : SHA-256 `dc2696ee2f4ad4867cde62353f3bc86a97f5903d873819a0e3b27fcf194eae77` ; analyse JSON : `6cbe4d19ed1a9921c417da8e0939be5cf88330235f0e64844a09faa016d0f006`.

Rejeu reproductible à partir des fichiers privés (aucun contact avec le serveur) :

```bash
umask 077
set -o noclobber
PYTHONDONTWRITEBYTECODE=1 python3 tools/pilot_analyze.py --bundle "$PF_DATA" \
    --manifest-sha256 dc2696ee2f4ad4867cde62353f3bc86a97f5903d873819a0e3b27fcf194eae77 \
    > "$PF_DATA/nouvelle-analyse.json"
```

Recette **pour une autre collecte autorisée uniquement**, à partir d'un instantané SQLite autonome, cohérent, figé et déjà disponible hors production (`PF_SQLITE_SNAPSHOT`, jamais le Recorder actif), et d'un dossier privé neuf hors Git (`PF_DATA`). Le journal complet est transmis localement au filtre, seul le topic explicite est exporté ; aucun journal brut n'est archivé. Avec `pipefail`, un échec du journal ou de l'extraction interrompt la procédure avant publication du manifeste. Ne pas sceller des fichiers issus d'une commande interrompue ; l'analyse refuse toute copie non scellée ou dont le contenu ne correspond pas au manifeste. Les logs évoluent et peuvent être purgés ; seul le jeu privé conservé reproduit l'analyse initiale. Pour une nouvelle collecte, fournir les bornes epoch `PF_REC_START`, `PF_REC_END`, `PF_LOG_START`, `PF_LOG_END`, les bornes ISO UTC `PF_LOG_START_UTC`, `PF_LOG_END_UTC` et le topic `PF_ZLINKY_TOPIC`. Les noms d'entités d'exemple dans l'outil d'extraction sont fictifs. Pour une nouvelle collecte, fournir les bornes epoch `PF_REC_START`, `PF_REC_END`, `PF_LOG_START`, `PF_LOG_END`, les bornes ISO UTC `PF_LOG_START_UTC`, `PF_LOG_END_UTC` et le topic `PF_ZLINKY_TOPIC`. Les noms d'entités d'exemple dans l'outil d'extraction sont fictifs.

```bash
(
  set -euo pipefail
  set -o noclobber
  umask 077
  PF_DATA=$(mktemp -d "${TMPDIR:-/tmp}/powerfusion-study.XXXXXX")
  PYTHONDONTWRITEBYTECODE=1 python3 tools/pilot_record.py --snapshot "$PF_SQLITE_SNAPSHOT" \
    --start "$PF_REC_START" --end "$PF_REC_END" > "$PF_DATA/recorder.part"
  docker logs --timestamps --since "$PF_LOG_START_UTC" \
    --until "$PF_LOG_END_UTC" zigbee2mqtt 2>&1 |
    PYTHONDONTWRITEBYTECODE=1 python3 tools/pilot_mqtt_logs.py --topic "$PF_ZLINKY_TOPIC" \
      --origin "$PF_REC_START" --start "$PF_LOG_START" --end "$PF_LOG_END" > "$PF_DATA/zigbee2mqtt.part"
  mv -- "$PF_DATA/recorder.part" "$PF_DATA/recorder.jsonl"
  mv -- "$PF_DATA/zigbee2mqtt.part" "$PF_DATA/zigbee2mqtt.jsonl"
  PYTHONDONTWRITEBYTECODE=1 python3 tools/pilot_bundle.py --directory "$PF_DATA" \
    --origin "$PF_REC_START" --duration 518400 --log-start 514800 > "$PF_DATA/manifest.part"
  mv -- "$PF_DATA/manifest.part" "$PF_DATA/manifest.json"
  printf '%s\n' "$PF_DATA"
)
```

## Sources et fraîcheur

- **ZLinky LiXee (`ZLinky_TIC` dans le registre HA)** : `sensor.example_zlinky_east` (`kWh`, `total_increasing`), `sensor.example_zlinky_sinsts` (`VA`). Correspondances journalisées `current_summ_delivered` et `apparent_power`. Sur les deux canaux, le plus petit pas non nul observé et le PGCD des variations étaient de **1 Wh** et **1 VA**. Ce sont des résolutions observées, pas des incertitudes de mesure.
- **Tuya PJ-1203A (modèle confirmé dans le registre HA)** : canaux pertinents `sensor.example_aux_total`, `sensor.example_aux_a`, `sensor.example_aux_b`, `sensor.example_aux_water`, `sensor.example_aux_cooking`. `sensor.example_aux_total` appartient bien à une pince, **pas** au LiXee, malgré son nom. Les étiquettes sont des indices de câblage, pas une validation instrumentale.

| Canal | Observations | Cadence médiane / P95 | Silence maximal observé |
|---|---:|---:|---:|
| Logs d'émission Linky, 1 h | 1 149 publications | 2,00 s / 6,09 s | 13,06 s |
| EAST persisté, 6 j | 3 191 lignes, 21 invalides | 7,09 s / 594,32 s | 45,91 min |
| SINSTS persisté, 6 j | 9 314 lignes, 21 invalides | 60,33 s / 67,43 s | 45,91 min |

Les médianes globales Recorder masquent un changement marqué : premières cinq journées, médiane EAST **206–500 s**, SINSTS **environ 60,34 s** ; dernier jour **6,07 s / 7,07 s**. La cause n'a pas été établie. Recorder enregistre des écritures sélectionnées ; ce n'est pas le bus complet et ses trous ne prouvent pas un silence radio.

Sur l'heure commune, les deux champs figurent dans **1 149/1 149** payloads. Parmi **1 148 transitions adjacentes**, **542** changent EAST seul, **490** SINSTS seul, **116** ne changent aucun des deux, **0** changent les deux. C'est compatible avec des mises à jour séparées et la répétition de champs en cache ; l'âge de chaque champ n'est pas observable. Le champ `active_power` ne change que **4 fois** sur ces 1 148 transitions. Sa provenance et sa fraîcheur ne sont pas établies, et il n'est pas utilisé comme référence.

`last_seen` du payload précède le timestamp du log de **0,515 s médiane, 0,945 s P95** ; `current_date` n'a fourni aucun timestamp compteur exploitable avec fuseau dans ce jeu. Le log date l'émission côté Zigbee2MQTT, pas la réception broker. Le rapprochement exploratoire par même variation d'EAST ou même valeur VA dans ±5 s retrouve **542/542** et **490/490** écritures Recorder de l'heure respectivement, à environ **+2,8 ms** de décalage médian HA–log. Des décalages négatifs existent pour VA ; ce rapprochement n'est ni une mesure de latence réseau, ni un horodatage physique de la paire. Sur les paires Recorder *acceptées* en validation trois jours, le décalage d'écriture est de **18 ms médiane / 1,03 s P95** : cette sélection ne décrit pas les rapports non appariés.

### Situations couvertes et manquantes

Indices naturels, sans sollicitation d'appareil : 2 037 minutes au-dessus du seuil du canal PAC (canal A), 443 pour le chauffe-eau et 68 pour la cuisson ; 54 minutes avec plusieurs indices dans la même minute, pas nécessairement simultanéité certifiée. Les franchissements de seuil PAC (canal A) (190 hausses, 191 baisses avec deux états espacés de ≤30 s) et cuisson (13/12) sont des **candidats** de démarrage/arrêt, pas un journal des appareils. Le chauffe-eau apporte des candidats de charge résistive, sans isolement ou mesure indépendante de cette charge. Pas de palier confirmant le régime d'une PAC ou une charge purement résistive. Aucune minute faiblement chargée selon le critère préétabli `<300 VA` (minimum observé : 616 VA sur Recorder), et seulement six minutes qualifiées de stables sur les points SINSTS conservés. Pas de conclusion sur la veille, le bas régime PAC, ni les usages d'une autre saison.

## Comparaison des cinq estimateurs

Les pourcentages sont des **écarts absolus d'énergie** divisés par les Wh EAST des seuls blocs complets ; la puissance est maintenue à partir de la réception des deux rapports sur l'axe du rejeu. À chaque bord, EAST peut avoir été reçu avant la paire (par exemple, de 5 à 70 s pour les deux EAST et de 7 à 70 s pour l'intégrale des sorties). C'est donc un résidu entre observations appariées, **pas un bilan sur des bornes temporelles identiques**. La date de publication du résultat en production n'a pas été mesurée. La sélection des blocs favorise les fenêtres disposant de rapports rapprochés.

| Estimateur | Recorder validation 3 j, écart % à 60 / 300 / 900 s | Log Z2M validation 30 min, écart % à 60 / 300 / 900 s | Recorder 300 s : biais % ; P95 / max Wh |
|---|---:|---:|---:|
| `derivative` | 4,55 / 1,38 / 0,30 | 9,18 / 5,55 / 6,40 | −0,31 ; 1,26 / 9,61 |
| `fixed` | 4,01 / 1,12 / 0,32 | 9,20 / 5,82 / 6,61 | −0,26 ; 1,68 / 3,83 |
| `multiscale` | 4,01 / 1,22 / 0,34 | 9,37 / 8,20 / 8,73 | −0,28 ; 1,65 / 3,84 |
| `adaptive` | 6,49 / 4,15 / 3,89 | 15,46 / 14,74 / 14,77 | −3,99 ; 5,71 / 6,74 |
| `regime` | 6,37 / 4,01 / 3,74 | 15,00 / 14,07 / 14,29 | −3,84 ; 5,67 / 6,74 |

- **Disponibilité.** Recorder exploration : 73 paires mais aucune sortie maintenue calculable ; validation : 1 677 paires, **4,15 % de temps disponible**, et seulement **3,99 %** de la durée dans 34 blocs complets de 300 s. Les 164/34/11 blocs à 60/300/900 s ne sont donc pas représentatifs des trois jours. Dans la demi-heure commune de validation, **98,73 %** sur Recorder (235 paires) contre **99,69 %** sur le log (563 paires) : le replay journalisé considère chaque payload comme deux nouvelles écritures observées, et non deux nouvelles acquisitions physiques. Comparer les sources sur la même demi-heure évite d'attribuer l'écart de trois jours/une heure au seul canal d'acquisition.
- **Échelles.** Recorder validation, 20 blocs à 300–999 VA et 14 à ≥1 000 VA (moyenne des VA reçus par bloc). Erreurs à 300 s par bande : `derivative` 0,92 / 1,98 %, `fixed` 0,93 / 1,37 %, `multiscale` 1,09 / 1,38 %, `adaptive` 4,37 / 3,86 %, `regime` 4,26 / 3,69 %. Aucun bloc à <300 VA. Ce sont des échelles **apparentes**, pas des plages d'erreur instantanée active.
- **Réactivité.** Le délai part de la réception du SINSTS de la paire, même quand EAST arrive plus tard. Un nouveau saut remplace le candidat précédent non satisfait ; un saut sans estimation antérieure à sa réception n'entre pas dans le dénominateur. Sur 397 sauts appariés avec estimation exploitable (Recorder validation), les hybrides réagissent d'au moins 10 W sur **397/397**, P95 **0,035 s**. `derivative` répond dans les 30 s sur **354/397**, P95 **13,07 s** parmi ses réponses, avec 34 sauts remplacés par un saut plus récent avant réponse. Il s'agit d'une réaction au VA observé dans le rejeu, pas de la latence de HA ou d'une vraie transition active.
- **Stabilité.** Sur seulement trois blocs Recorder de 60 s classés stables en VA, médiane des écarts-types de P estimé : respectivement **28,8 / 37,2 / 49,1 / 36,0 / 37,6 W** dans l'ordre des cinq modes. Ni les VA stables ni un faible écart-type ne prouvent une charge active constante.
- **Précision instantanée.** MAE, P95 et erreur maximale de **puissance réelle** non mesurés. Les P95/max du tableau portent sur le résidu de **blocs en Wh**. Aucun étalon indépendant n'était disponible ; ni PJ-1203A, ni EAST, ni `active_power` ne le remplacent.

`fixed` et `derivative` restent des comparateurs utiles et simples. Le premier est meilleur à 300 s sur les blocs Recorder retenus, le second sur la demi-heure du log ; la hiérarchie dépend du canal et de l'horizon. La différence ne justifie aucun choix définitif.

Sur **la même demi-heure** que le log de validation, les cinq écarts Recorder à 300 s sont **3,89 / 2,16 / 2,02 / 5,04 / 4,85 %** dans l'ordre du tableau, sur seulement cinq blocs. L'écart entre les deux rejeux ne mesure pas un gain de précision : les points, débuts et fins des blocs changent avec le canal.

## Améliorations à étudier, pas à déployer

| Piste | Hypothèse testable et garde-fou |
|---|---|
| Apprentissage progressif du PF | Mettre à jour un PF estimé seulement sur des intervalles assez informatifs et de provenance connue ; oublier rapidement après une rupture, comparer à `fixed`. Ne pas apprendre la persistance d'une valeur en cache. |
| Cohérence multihorizon | Isoler une correction éventuelle d'énergie à 60/300/900 s de l'estimation instantanée. Les scores changent déjà avec l'horizon ; ne pas corriger les transitoires passés rétrospectivement ni remplacer EAST. |
| Détection de régime | Utiliser un saut de SINSTS comme déclencheur d'examen et non preuve de changement de PF ; tester les transitions invisibles à VA constantes. |
| Pondération dynamique et confiance | Séparer âge des écrits HA, provenance disponible, largeur d'intervalle de PF et dispersion. Préférer des états « preuves faibles / abstention » à une confiance numérique non calibrée. Ne jamais présenter le dernier payload comme une mesure fraîche de chaque champ. |
| Pince facultative | Évaluer comme indicateur de changement ou étiquette de circuit si synchronisation et sens connus. Pas d'étalon, pas de dépendance pour démarrer ou fonctionner. |
| Quantification et compromis | Sous un quantum de 1 Wh sans trou ni désalignement, l'incertitude d'écart d'index est inférieure à 1 Wh : environ 720 W à 5 s, 60 W à 60 s et 12 W à 300 s sur une moyenne. Si l'intégrale apparente `ΔA` est connue, la demi-largeur due au seul quantum est `1 Wh / ΔA` sur le rapport d'énergies, avant bornage. Elle vaut 0,1 après 60 s à 600 VA. Allonger la fenêtre réduit ce terme mais augmente le retard et peut mélanger les régimes ; quantifier le terme temporel séparément. |

**Recommandation lot 02 :** privilégier la collecte ciblée des écritures du bus et des publications broker en lecture seule, si autorisée sans nouveau réglage, et rechercher une provenance par champ. Préenregistrer la couverture requise par régime et tester hors production maintien borné et abstention contre les baselines. Ne régler ni choisir un modèle à partir des seules fenêtres présentes. Si une référence active indépendante existante est accessible, qualifier sa précision et son alignement avant la comparaison instantanée ; ne pas imposer un achat.

## Qualification et audit

- **47/47 tests Python** (33 hérités, 14 nouveaux), deux CSV synthétiques du lot 00 reproduits à l'octet près ; analyse de référence scellée elle aussi reproduite à l'octet près. Scénario de non-régression sur **Core 2026.12.1** isolé : succès. Aucun fichier de l'intégration, des estimateurs, du banc HA ou des simulations du lot 00 n'a été changé.
- **Quality-high initial : FAIL** (ouverture de la base active, intégrité des exports, origine des délais, états restaurés et limites des bornes d'énergie). **Cycle 1 : PASS AVEC RÉSERVES** après remédiation. **Cycle 2 : PASS** sur les trois points résiduels (état restauré simultané, empreinte du manifeste de référence et amendement daté). Les limites de la collecte initiale et de la métrologie ne sont pas effacées par ces corrections.
- Ajouts : `tools/pilot_*.py`, `tests/test_pilot.py`, protocole et rapport, mises à jour des documents projet. Aucune trace privée dans Git. Aucun lancement du macro-lot 02.
