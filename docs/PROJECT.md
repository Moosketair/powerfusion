# Projet PowerFusion

PowerFusion estime la puissance active **importée** en watts à partir d'EAST et SINSTS du même ZLinky. Une seule puissance est publique. L'énergie calculée et son contrôle sont distincts et ne remplacent ni un étalon ni EAST, seule référence pour les kWh officiels.

## Installation visée

- Home Assistant Container sur Debian, Zigbee2MQTT et ZLinky LiXee.
- `sensor.example_zlinky_east` et `sensor.example_zlinky_sinsts` ; quantum observé 1 Wh. Les cadences des écritures, des logs et des acquisitions physiques sont distinctes.
- Sources exclusives ZLinky/TIC. Aucune pince, y compris auxiliaire ou expérimentale. Aucun achat, apprentissage automatique, calibration de plusieurs jours, ni historique de facteur de puissance persistant.
- Configuration depuis l'UI. Wh/kWh/MWh et VA/kVA, registre MQTT de canaux du même LiXee ZLinky TIC. Pas de mélange soutirage, injection et net.

## Périmètre

Pas de dépendance à Eleconomy ou Node-RED, de communication réseau par l'intégration, d'écriture sur une source ni de service de commande. Les sorties sont mises à jour uniquement sur le bus HA et ne doivent pas remplacer une protection électrique. L'outil REST optionnel est indépendant et n'est jamais exécuté par l'intégration.

Le prototype et le lot 00 ne constituent pas une publication. Le seuil `2026.11.0` dans `hacs.json` est hérité du prototype ; ne pas le lire comme une preuve de compatibilité. Voir [architecture](ARCHITECTURE.md), [méthode](SCIENTIFIC_METHOD.md) et [roadmap](ROADMAP.md).

Le [lot 01](CHARACTERIZATION_01.md) est une preuve historique ; ses anciennes pistes concernant les pinces sont caduques. Le [lot 02](QUALIFICATION_02.md) compare une acquisition asynchrone bornée aux cinq estimateurs historiques, et isole comptabilité et contrôle. Le candidat embarqué reste provisoire ; rien n'a été déployé.
