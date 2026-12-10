# Macro-lot 03 — Disponibilité et faibles charges

**Verdict : PASS AVEC RÉSERVES.** Validation technique locale et gain de couverture démontré en synthèse et en rejeu, pas de qualification instantanée ni de disponibilité réelle. Audit indépendant `quality-high` initial **FAIL** (deux P1 et un P2), contre-audit ciblé cycle 1 **PASS AVEC RÉSERVES** : les trois constats sont levés, aucun blocage démontré. Les corrections empêchent la première égalité HA d'amorcer une preuve, conservent les pertes explicites au chargement/pendant un gel et ajoutent la comparaison à temps identiques avec/sans provenance. Aucun cycle 2.

Base `adbe41d` sur `main`, arbre propre, aucun remote. ZLinky/TIC seulement, aucun étalonnage ni choix définitif. Le candidat expérimental conserve les quatre entités et le ledger du lot 02. Cette qualification n'autorise aucun déploiement.

## Provenance réellement disponible

Versions confirmées dans les conteneurs en service : **Zigbee2MQTT 2.14.4**, **zigbee-herdsman 11.3.0**, **zigbee-herdsman-converters 26.139.0** (convertisseur LiXee `ZLinky_TIC` intégré, aucune extension de conversion trouvée dans le dossier dédié) et **Core 2026.12.1** (`af38cf2f…`, paho MQTT 2.1.0).

| Étage | Ce qui est établi / ce qui ne l'est pas |
|---|---|
| TIC → ZLinky | Pas de date, de compteur de séquence ni d'âge par champ TIC attesté sur ce chemin. Le firmware et l'instant de mise à jour des données TIC n'ont pas été qualifiés. |
| Réception Zigbee → conversion | `lixee.js` traite les `attributeReport` et `readResponse` correspondant aux clusters. EAST : `seMetering` 0x0702, attribut `currentSummDelivered` 0x0000, Wh convertis en kWh, précision configurée à 3 décimales. SINSTS : `haElectricalMeasurement` 0x0B04, `apparentPower` 0x050F. Une trame avec l'attribut prouverait sa réception Zigbee, pas nécessairement un nouveau prélèvement TIC. Le journal de réception est en debug, non disponible dans l'échantillon info. |
| Reporting et polling | Paramètre de polling 600 s pour les attributs sans reporting dans le convertisseur. Le registre local comporte **deux** entrées pour chacun des deux champs : min/max 60/900 s (variation EAST 100, SINSTS 1, code fabricant `null`) et 1/20 s (variation 1 pour chaque champ, code absent). Un cache de configuration avec doublons n'établit ni quelle configuration est en vigueur dans le ZLinky ni le taux de nouvelles mesures. Aucun ordre Zigbee de lecture, de configuration ni de diagnostic n'a été émis. |
| Cache → MQTT | Format JSON, cache d'état, cache persistant et renvoi au démarrage activés par défaut sans surcharge relevée ; pas d'exclusion des deux champs. `State.set` fusionne le delta avec l'état antérieur, `publishEntityState` peut donc renvoyer les deux champs sans les avoir reçus tous les deux. `last_seen` activé en `ISO_8601_local` est celui de l'appareil côté herdsman (`Date.now()`), non celui d'un attribut. `retain` MQTT non activé explicitement pour le ZLinky ; ce mécanisme est distinct du renvoi du cache au démarrage. Disponibilité côté appareil, pas par champ. Le log info atteste une émission annoncée, pas la réception broker/HA. |
| MQTT → écriture HA → Recorder | Dans le Core installé, le capteur MQTT traite le template puis n'écrit que sur modification des attributs suivis ou `force_update`. Deux écritures HA égales peuvent produire `state_reported` ; une absence d'écriture n'est ni preuve d'absence MQTT ni preuve de panne TIC. Le labo a reproduit la suppression et les écritures forcées à partir du même JSON. Recorder n'échantillonne pas exhaustivement le bus et l'export 01 ne restitue pas `restored`. |

Lecture seule des versions, de portions du code installé et de champs de configuration/registre autorisés, sans exporter les fichiers. Le broker n'a pas été contourné après le refus anonyme déjà documenté. Aucun identifiant matériel, jeton, configuration ni diagnostic réel n'est versé dans Git. La nouvelle logique de provenance par champ n'est alimentée que dans les tests/rejeux synthétiques.

## Résultats

Avec un quantum de 1 Wh, une progression arrive en moyenne toutes les `3600/P` secondes à charge constante. Sous **120 W** idéaux, un maintien de 30 s après chaque progression ne peut pas couvrir toute la durée sans autre preuve ; les rapports et leur latence rendent cette limite moins nette. Ce calcul ne confirme pas le minimum de 150 W estimé chez le pilote.

### Régime établi, validation synthétique

Couverture sur les dix dernières minutes à VA fixes ; colonnes ratio 02, ratio adaptatif 03, repli 03 et repli avec provenance par champ synthétique. Le rejeu complet inclut aussi la dérivée 02, les VA faiblement variables, les résultats avec amorçage et les erreurs sur fenêtres communes.

| W | Ratio 02 | Ratio 03 | Repli 03 | Repli + preuve | MAE repli, si couvert |
|---:|---:|---:|---:|---:|---:|
| 0 | 0 % | 0 % | 0 % | 100 % | — |
| 25 | 0 % | 0 % | 20,0 % | 19,7 % | 0,19 W |
| 50 | 0 % | 0 % | 41,4 % | 40,8 % | 0,40 W |
| 75 | 0 % | 0 % | 63,1 % | 62,2 % | 0,65 W |
| 100 | 0 % | 0 % | 84,2 % | 82,8 % | 0,87 W |
| 150 | 0 % | 0 % | 100 % | 100 % | 7,54 W |
| 200 | 0 % | 0 % | 100 % | 100 % | 6,31 W |
| 300 | 0 % | 0 % | 100 % | 100 % | 9,69 W |
| 500 | 0 % | 0 % | 100 % | 100 % | 21,34 W |
| 1 000 | 0 % | 0 % | 100 % | 100 % | 28,06 W |
| 2 000 | 0 % | 0 % | 100 % | 100 % | 26,25 W |
| 5 000 | 0 % | 0 % | 100 % | 100 % | 31,07 W |
| 10 000 | 0 % | 0 % | 100 % | 100 % | 55,21 W |
| 12 000 | 0 % | 0 % | 100 % | 100 % | 63,19 W |

Fenêtres communes 02/repli vides à VA fixes en régime établi : le gain de couverture ne démontre aucun gain de précision. Avec un dither de 1 VA, le ratio adaptatif atteint la couverture du repli (contre zéro pour le ratio 02 à 25–100 W). Le zéro stable n'est estimable que dans la fixture où chaque zéro SINSTS est prouvé. À 150 W, le repli couvre **96,55 %** sur les 20 minutes incluant l'amorçage ; sur la période établie, écart type **7,82 W**, biais énergétique **+0,11 Wh**, cadence médiane/P95 **24,98/25,36 s**. À 1 000 W à VA fixes : **5,01/5,55 s** ; 49,6 % des intervalles continus entre 1 et 5 s. La faible cadence n'est pas artificiellement compensée.

### Transitoires, retards et interruptions

| Scénario de validation | Couverture ratio 02 → repli | MAE sur couverture propre 02 → repli | Couverture commune ; MAE 02 / repli | Réponses du repli <10 s |
|---|---:|---:|---:|---:|
| Résistif | 2,24 → 70,27 % | 3,79 → 148,01 W | 2,24 % ; 3,79 / 3,79 W | 2/4 (les deux autres : 16,77/21,50 s) |
| PF variable, 500 VA constants | 0 → 79,80 % | — → 76,23 W | 0 % ; — | 0/4 (une à 16,77 s, trois sans réponse en 30 s) |
| Inverter idéalisé | 83,23 → 93,23 % | 32,11 → 31,95 W | 83,23 % ; 32,11 / 32,11 W | 4/4 (1,44–2,69 s) |
| Cache, retards et pertes | 0,73 → 61,81 % | 59,87 → 87,07 W | 0,73 % ; 59,87 / 59,87 W | 1/4 (une à 26,16 s, deux sans réponse en 30 s) |

Écarts énergétiques signés sur les couvertures propres du repli : +1,98 Wh / +10,22 Wh / +0,75 Wh / +10,88 Wh dans l'ordre du tableau. Avec preuve instrumentée, la MAE sur couverture propre vaut 18,07 W en résistif (4/4 réponses <10 s) et 75,83 W à VA fixes. Sur l'intersection stricte des deux replis, **sans → avec preuve**, la MAE passe de **147,55 à 18,48 W** en résistif (70,11 % communs) ; elle reste **75,83 W** à VA fixes (79,35 %) et **31,98 W** en Inverter (93,08 %). Sous défauts, elle passe de **86,33 à 35,54 W** (61,17 %). La provenance seule ne renseigne pas le PF instantané.

Le scénario de défauts conserve 0 % de sortie après échéance pendant la coupure complète ou EAST seul et après la perte explicite/restauration. Pendant une perte silencieuse de SINSTS seul, EAST continue d'avancer : le repli est visible comme `east_mean`, sans preuve SINSTS, pas comme un ratio valide. Une valeur changée mais retardée/issue d'un cache sans marqueur reste impossible à identifier dans l'adaptateur réel.

### Rejeux réels, sans référence active indépendante

| Jeu / partition | Durée | Couverture 02 → repli |
|---|---:|---:|
| Recorder exploration / réglage / validation | 3 j / 1 j / 2 j | 0 → 3,28 % / 0 → 7,87 % / 6,27 → 8,95 % |
| Journal d'émission exploration / réglage / validation | 20 min chacun | 97,76 → 98,85 % / 96,77 → 98,46 % / 97,50 → 98,09 % |

Lot 03 : validation Recorder **2 j**, donc pas directement le chiffre historique des **3 j** agrégés du lot 02. Un rejeu complémentaire sur ces mêmes 3 j passe de **4,18 à 8,60 %** (sans ajustement). Blocs EAST ≥300 s, ≥10 quanta et 100 % couverts : mêmes 34 blocs propres et communs sur Recorder validation (sur 316 éligibles), écart absolu pondéré **0,98 %** et signé **+0,21 %** pour les deux. Idem sur l'émission : 2 blocs propres et communs sur 3, **2,26 %** absolu, **+1,74 %** signé. Cadence médiane/P95 du repli continu dans la validation : **5,99/7,04 s** Recorder et **5,98/6,10 s** émission ; respect 1–5 s pour environ 13 % des intervalles. Ce ne sont ni des résultats instantanés en W ni une mesure de disponibilité de la production.

## Preuves techniques et limites

- 77 tests Python ; deux CSV historiques bit à bit ; rejeu 02 inchangé (`493b28da…`). Rejeux 03 reproduits bit à bit pour les trois partitions (validation `ad096f4a…`) ; manifeste vérifié, seuls EAST et SINSTS décodés. Les scénarios `check_02.py` et `check_03.py` sont exécutés sur le vrai Core 2026.12.1 isolé.
- Noyau seul par observation sur le même flux synthétique : ratio 02 **0,90 µs / 6,5 ko**, ratio 03 et repli **≈2,8 µs / 18,3 ko** (CPU médian, pic tracé Python, pas une mesure de charge de tout Core). Sous stress (une paire tous les 0,5 s pendant une heure, +1 Wh et alternance 8 500/8 501 VA), le tampon plafonne à 256 points : environ **20 µs / 66 ko** pour le repli contre **1,2 µs / 29 ko** pour 02.
- `valid_until` n'agit ni sur le timer monotone ni sur Recorder. La projection UTC est recalculée en cas de saut détecté. L'expiration logique et le cumul restent bornés, sans intégration rétrospective, même si le Core publie `unavailable` plus tard.
- Le ledger écrit et réessaie un **total absolu**. Arrêt brutal avant le renommage : dernier fichier ; après renommage, avant sync du répertoire lors du test : nouveau fichier lisible, sans double comptage. Un échec de sync garde le public sur la dernière confirmation et peut être réessayé sans ajouter une seconde fois le reste. Une panne persistante suivie d'un arrêt peut perdre la partie non durable. Ces essais ne garantissent pas la durabilité après coupure de courant ou défaillance matérielle.
- Réserve du contre-audit, exercée au labo sans changement du runtime : **absence d'état SINSTS au démarrage** (pas un état explicitement perdu) et état explicitement négatif suivent aujourd'hui la même règle conservatrice. Le premier nombre et ses répétitions ne lèvent pas le verrou ; même si EAST progresse, le repli peut rester indisponible jusqu'à une variation numérique de SINSTS. Les couvertures synthétiques en régime établi ne garantissent donc pas la disponibilité dès un démarrage à froid.
- Conclusion scientifique : progrès de couverture à VA constants et à faible charge, mais objectif de 99 % non établi sous 150 W dans la synthèse, ni sur l'installation à quelque puissance que ce soit. La cadence et la réponse <10 s ne sont pas démontrées en général. Pas d'usage en protection, ni de remplacement d'EAST, ni de recommandation de déployer en l'absence de référence instantanée.
