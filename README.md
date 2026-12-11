# PowerFusion

Intégration Home Assistant autonome, passive et expérimentale. Elle estime la **puissance active importée**, en watts, à partir d’EAST et SINSTS du **même ZLinky LiXee TIC**. Elle ne pilote rien, n’écrit pas sur les entités sources et ne dépend ni d’Eleconomy, ni de Node-RED, ni d’une pince. Aucun apprentissage ni calibration prolongée. **EAST reste la référence pour les kWh.**

## Utilisation dans un Core de test

**0.1.0-alpha.3 — candidat local, non livré.** Le Core de qualification est **2026.12.1**. Le canal du pilote reste exclusivement HACS ; pas de mise à jour manuelle du pilote. Voir [installation et retour arrière](docs/INSTALLATION.md) et [labo isolé](docs/TESTING.md). La recette alpha.2 se poursuit ; la précision instantanée réelle reste non démontrée.

Le flux d’ajout HA demande les entités EAST (index en Wh, kWh ou MWh) et SINSTS (VA ou kVA) ainsi que le quantum (1 Wh par défaut). Le registre doit identifier les canaux MQTT `EAST` et `SINSTS` du même LiXee `ZLinky_TIC`. Ne pas mélanger soutirage, injection et net.

| Entité | Signification |
|---|---|
| **Puissance active estimée** — W | Une seule sortie provisoire. `method` distingue ratio et moyenne de repli sur EAST ; `sinsts_supported` indique si une observation SINSTS est encore utilisable. `valid_until` borne le maintien. |
| **Énergie calculée** — kWh | Indicateur de cohérence : intégrale des valeurs estimées pendant leurs intervalles valides, dernier total confirmé sur disque. Le compteur ne rattrape pas les interruptions et ne remplace pas EAST. |
| **Écart énergétique signé** — kWh | Calculé − EAST sur le dernier bloc complet d’au moins cinq minutes, aux mêmes bornes de réception EAST. |
| **Erreur énergétique signée** — % | Écart signé rapporté à EAST sur ce même bloc. Sans bloc valide, aucune valeur. Un ancien bloc reste affiché mais marqué historique. |

Les [attributs du contrôle énergétique](docs/CONTROLE_ENERGETIQUE.md) donnent les bornes, la couverture et quatre horizons, ainsi qu’un exemple de carte Lovelace.

Un timestamp de Home Assistant n’identifie pas un nouvel échantillon de chaque champ du compteur. Une égalité ne prolonge donc pas l’échéance. Le repli sur EAST améliore la couverture à VA constants, mais une moyenne peut réagir lentement aux changements de charge et le système doit encore s’abstenir à très faible charge. Les sorties ne remplacent ni un étalon, ni un dispositif de protection. Un accord avec EAST ne prouve pas une précision instantanée.

L’énergie est enregistrée localement sans historique de facteur de puissance. Un arrêt brutal peut perdre de l’énergie calculée qui n’avait pas encore été enregistrée ; aucune énergie n’est inférée pendant l’arrêt. Les diagnostics sont agrégés, sans trace de charge ni identifiant de source dans la charge utile PowerFusion.

## Preuves et historique

- [Lot 03 : disponibilité et faibles charges](docs/QUALIFICATION_03.md), [architecture](docs/ARCHITECTURE.md) et [protocole](docs/PROTOCOL_03.md).
- [Lot 04 : qualification de l’alpha](docs/QUALIFICATION_04.md) et [changelog](CHANGELOG.md).
- [Lot 02 : acquisition, énergie et évaluation comparative](docs/QUALIFICATION_02.md).
- [Lot 00 : qualification initiale](docs/QUALIFICATION_00.md), [lot 01 : caractérisation réelle](docs/CHARACTERIZATION_01.md). Les cinq estimateurs historiques, leurs CSV et leurs outils de rejeu restent disponibles pour comparaison.
- [Tests reproductibles](docs/TESTING.md), [méthode scientifique](docs/SCIENTIFIC_METHOD.md) et [décisions](docs/DECISIONS.md).

Licence [MIT](LICENSE), titulaire déclaré et mainteneur : [Moosketair](https://github.com/Moosketair).
