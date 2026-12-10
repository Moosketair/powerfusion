# Installer et retirer PowerFusion 0.1.0-alpha.2

**Alpha expérimentale.** Ce dépôt local et son ZIP ne sont pas publiés. Les liens de documentation/support du manifeste utilisent volontairement le domaine réservé `powerfusion.invalid` tant que le dépôt GitHub et ses mainteneurs ne sont pas confirmés. Ne pas redistribuer sans décision de licence.

## Compatibilité et prérequis

- **Core 2026.12.1** est la seule version qualifiée. `hacs.json` impose 2026.12.1 comme minimum ; aucune version ultérieure n'est qualifiée par cette seule borne. Sur ce Core, **Paramètres → Marketplace** est le successeur intégré de HACS : n'installez pas l'ancienne intégration HACS.
- Deux capteurs MQTT déjà configurés par Zigbee2MQTT : EAST (`total_increasing`, Wh/kWh/MWh) et SINSTS (VA/kVA) du **même** LiXee `ZLinky_TIC`. Paramètre de résolution par défaut : **1 Wh** ; ne le changez que si la résolution est connue.
- Aucun appareil supplémentaire, service externe, appareil de mesure auxiliaire ni dépendance à Eleconomy. La source conserve ses réglages et son rythme.

## Installation

1. Après **livraison autorisée** et publication : ajoutez le dépôt GitHub confirmé dans **Paramètres → Marketplace → Dépôts personnalisés** (type intégration, connexion GitHub selon l'interface). Activez les pré-versions pour ce dépôt et choisissez explicitement `0.1.0-alpha.2`. Le Marketplace installe les fichiers de la version Git, pas un ZIP transmis par l'utilisateur.
2. **Labo hors ligne** : vérifiez le SHA-256 du ZIP. Il a la forme d'une archive source GitHub, avec un dossier racine `powerfusion-0.1.0-alpha.2/`. Copiez **seulement** son dossier `custom_components/powerfusion/` dans `<config>/custom_components/`, Core arrêté si vous remplacez des fichiers. Ne copiez ni le dossier racine de l'archive, ni un `custom_components` imbriqué. Ne mélangez pas installation manuelle et Marketplace sur la même installation.
3. Redémarrez Core si demandé/requis. Dans **Paramètres → Appareils et services → Ajouter une intégration**, choisissez PowerFusion. Sélectionnez les deux capteurs ci-dessus quand ils affichent des valeurs numériques. Le flux refuse un couple incohérent ; il ne modifie pas les capteurs. Vérifiez que quatre entités apparaissent. Un capteur de puissance indisponible au départ n'est pas à lui seul une erreur d'installation.

## Lire les résultats

| Entité | Usage |
|---|---|
| Puissance active estimée (W) | Estimation, **pas** une mesure certifiée. `method: adaptive_ratio` ou `east_mean` ; le second est une moyenne d'EAST, pas une mesure de la dernière seconde. `sinsts_supported` signifie qu'une observation SINSTS est utilisable par le modèle, pas que la radio ou le compteur est en bonne santé. `valid_until` est une échéance projetée en UTC, pas une date Linky. |
| Énergie calculée (kWh) | Intégrale des seules périodes valides, dernier total confirmé sur disque. Un trou n'est ni intégré ni rattrapé ; l'index **EAST reste la référence** et la source à utiliser pour le suivi des kWh. |
| Écart énergétique signé (kWh) | Calculé − EAST sur le dernier bloc complet ≥300 s avec ≥10 quanta, aux mêmes bornes de réception. |
| Erreur énergétique signée (%) | 100 × écart / ΔEAST sur le même bloc ; indisponible si le bloc ou la référence manque. Ni elle ni l'écart ne constituent une mesure métrologique indépendante. |

Il faut au minimum 10 s et 2 quanta sur deux observations EAST admissibles pour la première estimation. Des publications identiques ou des états restaurés ne démarrent pas le calcul. Un SINSTS activé mais simplement absent à l'attachement ne bloque plus le repli ; une source désactivée dans le registre est refusée. Lors d'un démarrage natif de Core avant tout état SINSTS numérique utilisable, le premier retour de SINSTS à un état numérique non restauré n'autorise qu'une **nouvelle collecte EAST**, pas un ratio. Une suppression d'état annule cette possibilité, même pendant le démarrage. Au rechargement ordinaire ou après une coupure en session, un état `unavailable`, `unknown`, restauré ou supprimé bloque ; le retour numérique (possiblement en cache) ne suffit pas. Un rechargement dans le même Core conserve en RAM un verrou déjà posé, sans conserver d'ancienne valeur. Le zéro et les faibles charges peuvent rester indisponibles bien plus de 30 s. Ne forcez pas des écritures ou des changements d'appareils pour obtenir une valeur.

Les diagnostics HA de l'entrée distinguent abstention, échéance, interruptions et erreur disque sans exporter les index, mesures ou chronologies. En cas de liaison compteur modifiée, rétablissez la paire d'origine ou configurez une nouvelle entrée distincte ; ne réutilisez pas le ledger avec un autre compteur. En cas de ledger illisible ou d'échec de sauvegarde, ne supprimez pas le fichier pour « réparer » : sécurisez d'abord une sauvegarde cohérente Core arrêté. En cas de panne persistante, le dernier reste non durable peut être perdu, jamais reconstitué à partir d'EAST.

## Désinstallation et retour arrière

1. Avant changement, faites une sauvegarde cohérente de la configuration et de la version installée. Le ledger (`.storage/powerfusion.energy.<id de l’entrée>`) fait partie des données de cette entrée ; aucune valeur n'est exportée vers un autre service.
2. **Retour version précédente v2 déjà connue** : gardez l'entrée, arrêtez Core pour l'installation manuelle puis remplacez le dossier complet par la version v2 précédente ; en Marketplace, choisissez la version précédente si elle existe. Redémarrez et vérifiez les quatre identités et le dernier cumul. Le lot 03 et l'alpha.2 ont le même format de ledger. Ne restaurez pas un ancien ledger isolé : le total apparent reculerait par rapport à Recorder. Pour revenir au prototype v1, restaurez une sauvegarde cohérente d'avant migration, jamais seulement ses fichiers Python.
3. **Retrait définitif** : retirez d'abord l'entrée PowerFusion dans Appareils et services. Cela supprime son ledger, pas les capteurs ZLinky. Désinstallez ensuite le dépôt dans Marketplace (ou retirez seulement `custom_components/powerfusion` Core arrêté si installation manuelle). Redémarrez et confirmez que les sources existent toujours. L'historique Recorder n'est pas effacé par PowerFusion. Réinstaller comme nouvelle entrée repart d'un nouveau total calculé.
