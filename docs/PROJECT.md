# Projet PowerFusion

PowerFusion estime la puissance active **importée** en watts à partir d'EAST et SINSTS du même ZLinky. Une seule puissance est publique. L'énergie calculée et son contrôle sont distincts et ne remplacent ni un étalon ni EAST, seule référence pour les kWh officiels.

## Installation visée

- Home Assistant Container sur Debian, Zigbee2MQTT et ZLinky LiXee.
- `sensor.example_zlinky_east` et `sensor.example_zlinky_sinsts` ; quantum observé 1 Wh. Les cadences des écritures, des logs et des acquisitions physiques sont distinctes.
- Sources exclusives ZLinky/TIC. Aucune pince, y compris auxiliaire ou expérimentale. Aucun achat, apprentissage automatique, calibration de plusieurs jours, ni historique de facteur de puissance persistant.
- Configuration depuis l'UI. Wh/kWh/MWh et VA/kVA, registre MQTT de canaux du même LiXee ZLinky TIC. Pas de mélange soutirage, injection et net.

## Périmètre

Pas de dépendance à Eleconomy ou Node-RED, de communication réseau par l'intégration, d'écriture sur une source ni de service de commande. Les sorties sont mises à jour uniquement sur le bus HA et ne doivent pas remplacer une protection électrique. L'outil REST optionnel est indépendant et n'est jamais exécuté par l'intégration.

Le prototype et les lots locaux ne constituent pas une publication. Pour le paquet `0.1.0-alpha.2`, le minimum annoncé dans `hacs.json` et seul Core qualifié est `2026.12.1` ; le Marketplace intégré remplace HACS sur cette version. Voir [architecture](ARCHITECTURE.md), [installation](INSTALLATION.md), [méthode](SCIENTIFIC_METHOD.md) et [roadmap](ROADMAP.md).

Le [lot 01](CHARACTERIZATION_01.md) est une preuve historique ; ses anciennes pistes concernant les pinces sont caduques. Le [lot 02](QUALIFICATION_02.md) compare une acquisition asynchrone bornée aux cinq estimateurs historiques, et isole comptabilité et contrôle. Le [lot 04](QUALIFICATION_04.md) qualifie le candidat hérité du lot 03 pour une alpha expérimentale, sans choix définitif ni déploiement.

L'alpha.3 publique apporte le [contrôle énergétique longitudinal](CONTROLE_ENERGETIQUE.md). L'alpha.4 expérimentale reprend le [lot 06](FENETRES_06.md), qui traite les rejets du ratio sur des fenêtres asynchrones sans modifier le format du suivi.
