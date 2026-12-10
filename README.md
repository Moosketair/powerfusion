# PowerFusion

Intégration Home Assistant autonome, passive et expérimentale. Elle estime la **puissance active importée**, en watts, à partir d’EAST et SINSTS du **même ZLinky LiXee TIC**. Elle ne pilote rien, n’écrit pas sur les entités sources et ne dépend ni d’Eleconomy, ni de Node-RED, ni d’une pince. Aucun apprentissage ni calibration prolongée. **EAST reste la référence pour les kWh.**

## Utilisation dans un Core de test

PowerFusion n’est ni publié dans HACS ni autorisé au déploiement par ces travaux. Le Core de qualification est **2026.12.1**. Le [labo isolé](docs/TESTING.md) utilise sa véritable image sans configuration de production.

Le flux d’ajout HA demande EAST (`sensor.example_zlinky_east` en kWh dans une installation d’essai), SINSTS (`sensor.example_zlinky_sinsts` en VA) et le quantum (1 Wh par défaut). Le registre doit identifier les canaux MQTT `EAST` et `SINSTS` du même LiXee `ZLinky_TIC`. Les unités sont contrôlées. Ne pas mélanger soutirage, injection et net.

| Entité | Signification |
|---|---|
| **Puissance active estimée** — W | Une seule sortie provisoire. `method` distingue ratio et moyenne de repli sur EAST ; `sinsts_supported` indique si une observation SINSTS est encore utilisable. `valid_until` borne le maintien. |
| **Énergie calculée** — kWh | Intégrale des valeurs estimées pendant leurs intervalles valides, dernier total confirmé sur disque. Le compteur ne rattrape pas les interruptions. |
| **Écart énergétique** — kWh | Calculé − EAST sur le dernier bloc complet d’au moins cinq minutes, aux mêmes bornes de réception EAST. |
| **Erreur énergétique** — % | Écart signé rapporté à EAST sur ce même bloc. Indisponible si le bloc est incomplet ou la référence trop petite. |

Un timestamp de Home Assistant n’identifie pas un nouvel échantillon de chaque champ du compteur. Une égalité ne prolonge donc pas l’échéance. Le repli sur EAST améliore la couverture à VA constants, mais une moyenne peut réagir lentement aux changements de charge et le système doit encore s’abstenir à très faible charge. Les sorties ne remplacent ni un étalon, ni un dispositif de protection. Un accord avec EAST ne prouve pas une précision instantanée.

L’énergie est enregistrée localement sans historique de facteur de puissance. Un arrêt brutal peut perdre de l’énergie calculée qui n’avait pas encore été enregistrée ; aucune énergie n’est inférée pendant l’arrêt. Les diagnostics sont agrégés, sans trace de charge ni identifiant de source dans la charge utile PowerFusion.

## Preuves et historique

- [Lot 03 : disponibilité et faibles charges](docs/QUALIFICATION_03.md), [architecture](docs/ARCHITECTURE.md) et [protocole](docs/PROTOCOL_03.md).
- [Lot 02 : acquisition, énergie et évaluation comparative](docs/QUALIFICATION_02.md).
- [Lot 00 : qualification initiale](docs/QUALIFICATION_00.md), [lot 01 : caractérisation réelle](docs/CHARACTERIZATION_01.md). Les cinq estimateurs historiques, leurs CSV et leurs outils de rejeu restent disponibles pour comparaison.
- [Tests reproductibles](docs/TESTING.md), [méthode scientifique](docs/SCIENTIFIC_METHOD.md) et [décisions](docs/DECISIONS.md).
