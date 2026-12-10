# PowerFusion — 0.1.0-alpha.1

**Prototype local, passif et expérimental.** Projet autonome, sans dépendance à Eleconomy, Node-RED ou aux pinces Tuya. Aucun appel de service, aucun pilotage et aucun changement des capteurs sources. Installation HACS/Marketplace non publiée : cette archive est un candidat d'évaluation, pas une release qualifiée.

## Objectif

Estimer la puissance active importée (W) à partir de la variation de l'index actif importé (Wh/kWh) et de la puissance apparente importée (VA/kVA) du même compteur. Pour le ZLinky en TIC standard : EAST + SINSTS, résolution 1 Wh. L'index EAST demeure l'unique référence pour les kWh et la facturation. Hypothèse de départ : installation sans injection significative et deux sources représentant le même périmètre. Ne pas utiliser avec des sources nettes/soutirage/injection mélangées.

## Installation locale (après sauvegarde)

La qualification initiale utilise Home Assistant Core 2026.12.1 en labo isolé. Elle ne constitue ni une validation sur l'installation réelle ni une autorisation de déploiement. Voir le [rapport du lot 00](docs/QUALIFICATION_00.md), le [protocole de test](docs/TESTING.md) et les [limites scientifiques](docs/SCIENTIFIC_METHOD.md).

1. Décompresser l'archive. Copier **uniquement** `custom_components/powerfusion` dans le dossier `custom_components` de la configuration Home Assistant. Pour l'installation Container connue, le chemin prévu est `/opt/homeassistant/ha-config/custom_components/powerfusion`. Vérifier le montage réel avant de copier. Ne pas écraser un dossier existant du même nom.
2. Redémarrer Home Assistant. Consulter les journaux si l'intégration n'apparaît pas.
3. Paramètres → Appareils et services → Ajouter une intégration → PowerFusion.
4. Index énergétique : `sensor.example_zlinky_east` ; puissance apparente : `sensor.example_zlinky_sinsts` ; résolution : `1` Wh. Les unités sont contrôlées et converties automatiquement. Les deux entités doivent appartenir au même compteur et être disponibles.
5. Conserver les capteurs existants. Ne pas remplacer les sources du dashboard Énergie, les automatisations ou les protections électriques.

Entités créées (identifiants effectifs générés par HA) : puissance estimée 60 s ; puissance estimée adaptative ; puissance moyenne EAST 60 s ; facteur de puissance adaptatif ; fenêtre adaptative ; état de l'estimation. Les puissances sont en W ; le facteur est en %. Les diagnostics distinguent attente, preuves limitées, disponible, données périmées, incohérence d'horodatage et sources invalides. « available » ne signifie pas une précision garantie. Aucune valeur VA n'est créée comme capteur de sortie.

Pour désinstaller : supprimer l'entrée PowerFusion dans Appareils et services, puis retirer le dossier `custom_components/powerfusion` et redémarrer. Les sources ne sont jamais modifiées.

## Collecter les données réelles (sans jeton)

L'intégration conserve en RAM jusqu'à 20 000 paires valides, soit environ 28 h à 5 s/pair. Les données disparaissent au rechargement/redémarrage. Elles ne sont ni transmises ni enregistrées hors de Home Assistant automatiquement.

Après plusieurs heures de fonctionnement varié, idéalement une journée : Paramètres → Appareils et services → PowerFusion → menu ⋮ → Télécharger les diagnostics (selon la présentation de l'interface). Le JSON contient les temps relatifs, la variation d'index (Wh) remise à zéro par segment et la puissance apparente (VA), sans identifiants d'entité ni jeton ajouté par l'intégration. L'enveloppe de diagnostics générée par HA peut inclure des métadonnées système : vérifier le fichier avant de le partager. La trace de consommation peut révéler des habitudes ; ne la partager qu'en connaissance de cause.

Rejeu hors ligne (Python 3.10+ standard, aucun paquet externe) :

```bash
python tools/benchmark.py --diagnostics mon-diagnostic.json
```

Alternative sans installer l'intégration : le script `tools/capture.py` interroge deux états HA par API REST locale, en lecture seule. Créer un jeton dédié, ne jamais le transmettre à ChatGPT ; il est saisi sans affichage et n'est pas stocké. HTTPS obligatoire, sauf pour une adresse de boucle locale littérale (`127.0.0.1` ou `[::1]`) ; révoquer le jeton après le test. Le script refuse les redirections et n'utilise pas les proxies de l'environnement. Il produit un CSV privé sans index absolu ni dates réelles ; choisir un emplacement capable de garantir des droits privés. Exemple (remplacer l'adresse) :

```bash
python tools/capture.py --url https://ADRESSE-HA --minutes 120 --output capture.csv
python tools/benchmark.py --csv capture.csv
```

Le REST peut masquer des écritures identiques, même lorsque le bus HA les rapporte. Ne pas utiliser cette alternative pour vérifier la couverture des rapports.

Les API de statistiques MCP ont renvoyé une erreur de validation ; aucune trace réelle suffisamment détaillée n'a pu être obtenue au moment de la création de cette archive. Les résultats fournis sont uniquement synthétiques.

## Méthodes comparées

- `derivative` : puissance moyenne 60 s, bornée par les VA instantanés ; comparateur simple.
- `fixed` : estimation par rapport entre la variation EAST et l'intégrale des VA sur les mêmes observations (fenêtre 60 s effective), puis multiplication par les VA courants.
- `multiscale` : mélange des estimations 15, 60 et 180 s pondéré par l'information énergétique.
- `adaptive` : segmentation après un saut important des VA, estimation sur la nouvelle période avec régularisation par le facteur précédent.
- `regime` : variante segmentée qui revient au modèle 60 s lors de fluctuations prolongées ; estimation plus longue en régime stable.

On intègre les VA par trapèzes entre relevés. PowerFusion écoute les changements et écritures identiques dans HA, sans interroger le réseau. Une paire utilise une nouvelle observation HA de chaque source et un écart d'au plus 2,5 s. Le résultat expire environ 30 s après le plus ancien des deux rapports de la dernière paire ; les ruptures font repartir l'apprentissage. Les timestamps HA ne prouvent ni le temps d'acquisition par le compteur ni l'absence de cache MQTT. Pour les détails : [architecture](docs/ARCHITECTURE.md).

**Limite mathématique :** EAST est quantifié à 1 Wh. À 5 s, le pas de différence d'index correspond à 720 W. Une variation du facteur de puissance sans variation des VA ne peut pas être détectée immédiatement. Un estimateur ne peut pas reconstituer la puissance active instantanée exacte à partir de ces seules données. Les appareils non linéaires et les décalages de transmission constituent des difficultés supplémentaires.

## Résultats de l'étude initiale

8 scénarios synthétiques, chacun ~1 heure, pas proche de 5 s, index quantifié à 1 Wh, temps de transition aléatoire entre deux relevés. Scénarios : basse charge stable, démarrage résistif, modulation, changement de facteur à VA constant, charges mixtes, pertes, pics courts, charge réactive. Deux graines déterministes : 701 (développement) et 12345 (second essai). Les résultats de chaque scénario sont dans les deux CSV. Les performances sont des moyennes non pondérées entre scénarios, pas des mesures de l'installation réelle. Le jeu 2 réutilise les familles de scénarios : ce n'est pas une validation externe indépendante.

| Méthode | MAE instantanée (W), jeu 2 | Erreur absolue d'énergie par blocs de ~5 min (%), jeu 2 |
|---|---:|---:|
| Dérivée bornée | 109,4 | 9,99 |
| Hybride synchronisé 60 s | 44,2 | 3,27 |
| Multifenêtre | 48,1 | 3,27 |
| Adaptatif simple | 49,2 | 5,31 |
| Adaptatif par régime | 41,7 | 3,81 |

Le modèle par régime réduit légèrement la MAE, mais est moins bon sur l'énergie et lors de changements invisibles du facteur de puissance. Aucun vainqueur universel. Le prototype expose donc `fixed` et `regime` côte à côte, ainsi que la moyenne EAST. La baseline synchronisée n'est pas une reproduction exacte des deux helpers HA actuels. L'erreur de bloc est la somme des écarts absolus entre énergie réelle et intégrale causale (maintien de la dernière estimation) divisée par l'énergie EAST sur les blocs complets ; les trous sont exclus. L'évaluation réelle permet de vérifier la cohérence de l'énergie uniquement. Pour mesurer la MAE instantanée réelle, il faut une référence indépendante de puissance active suffisamment précise et synchronisée.

Reproduire :

```bash
python -m unittest discover -s tests -v
python tools/benchmark.py --seed 701
python tools/benchmark.py --seed 12345
```

## Avant toute publication HACS/Marketplace

1. Valider l'installation, la configuration, les entités, l'arrêt et le rechargement sur un vrai Core cible (tests de plateforme HA et essais de bout en bout).
2. Rejouer les données réelles ; évaluer la couverture, les décalages, les erreurs par blocs et les régimes. Comparer aussi la V1 réellement installée. Les modèles peuvent être revus ; aucun choix définitif aujourd'hui.
3. Si une référence instantanée indépendante est disponible, mesurer MAE, P95 et temps de réaction. Ne pas prendre les pinces PJ-1203A pour référence absolue.
4. Qualifier une stratégie éventuelle de persistance avec garde-fous contre les données anciennes ; ajouter options, diagnostics et traductions finales ; confirmer le nom et le domaine.
5. Après accord, créer le dépôt et définir la licence, les propriétaires, les URL de documentation et d'issues dans le manifeste, exécuter CI/HACS et publier une pré-release. Aucun dépôt distant, release ou installation réelle n'a été créé par cette livraison locale.

Références : [Home Assistant config entries](https://contributors.home-assistant.io/core/integrations/config-entries/), [événements et rapports d'état](https://www.home-assistant.io/docs/configuration/events/), [publication HACS](https://hacs.dev/docs/publish/integration/).
