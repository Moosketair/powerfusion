# Projet PowerFusion

PowerFusion estime la puissance active **importée** en watts à partir de la variation de l'index d'énergie active et de la puissance apparente importée, pour deux sources couvrant le même périmètre électrique. Les deux estimateurs exposés ne sont ni des instruments ni des sources d'énergie pour le tableau de bord Énergie. Le compteur, en pratique EAST, reste la seule référence pour les kWh.

## Installation visée

- Home Assistant Container sur Debian, Zigbee2MQTT et ZLinky LiXee.
- `sensor.example_zlinky_east` et `sensor.example_zlinky_sinsts` ; quantum attendu 1 Wh ; remontées de l'ordre de 5 s constatées par l'utilisateur, pas vérifiées sur l'installation dans ce lot.
- PAC Samsung Inverter et charges électroniques diverses. Les Tuya PJ-1203A ne sont pas un étalon.
- Configuration depuis l'UI. Conversion Wh/kWh/MWh et VA/kVA ; index numérique `total_increasing`. L'utilisateur doit garantir la provenance, la résolution, le sens et le périmètre communs. Pas d'utilisation avec un mélange soutirage, injection et net.

## Périmètre

Pas de dépendance à Eleconomy ou Node-RED, de communication réseau par l'intégration, d'écriture sur une source ni de service de commande. Les sorties sont mises à jour uniquement sur le bus HA et ne doivent pas remplacer une protection électrique. L'outil REST optionnel est indépendant et n'est jamais exécuté par l'intégration.

Le prototype et le lot 00 ne constituent pas une publication. Le seuil `2026.11.0` dans `hacs.json` est hérité du prototype ; ne pas le lire comme une preuve de compatibilité. Voir [architecture](ARCHITECTURE.md), [méthode](SCIENTIFIC_METHOD.md) et [roadmap](ROADMAP.md).

Le [lot 01](CHARACTERIZATION_01.md) étudie les données du véritable ZLinky sans installer PowerFusion sur le serveur. Il compare un historique Recorder aux publications journalisées par Zigbee2MQTT, sans transformer ces temps en horodatages compteur ni utiliser les PJ-1203A comme référence. Le code de l'intégration et les cinq estimateurs restent ceux du lot 00.
