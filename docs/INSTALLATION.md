# Installation et retrait de PowerFusion

**Alpha expérimentale 0.1.0-alpha.3.** Attendez la [pré-release GitHub](https://github.com/Moosketair/powerfusion/releases/tag/v0.1.0-alpha.3) et le feu vert pour la mise à jour. HACS/Marketplace reste le canal exclusif du pilote ; aucune installation manuelle chez lui. La précision instantanée réelle reste non démontrée. Voir aussi les [attributs et limites du contrôle énergétique](CONTROLE_ENERGETIQUE.md), la [licence MIT](../LICENSE) et les [issues](https://github.com/Moosketair/powerfusion/issues).

## Compatibilité et prérequis

- **Core 2026.12.1** est la seule version qualifiée. `hacs.json` impose 2026.12.1 comme minimum ; aucune version ultérieure n'est qualifiée par cette seule borne. Sur ce Core, **Paramètres → Marketplace** est le successeur intégré de HACS : n'installez pas l'ancienne intégration HACS.
- Deux capteurs MQTT déjà configurés par Zigbee2MQTT : EAST (`total_increasing`, Wh/kWh/MWh) et SINSTS (VA/kVA) du **même** LiXee `ZLinky_TIC`. Paramètre de résolution par défaut : **1 Wh** ; ne le changez que si la résolution est connue.
- Aucun appareil supplémentaire, service externe, appareil de mesure auxiliaire ni dépendance à Eleconomy. La source conserve ses réglages et son rythme.

## Installation

### Mise à jour depuis alpha.2 via HACS/Marketplace

1. Faites une sauvegarde cohérente de Home Assistant, incluant la configuration, le ledger et Recorder si vous conservez son historique (y compris une base externe). Notez le cumul affiché et les quatre identifiants. Ne retirez ni l'entrée PowerFusion ni le dépôt existant.
2. Ouvrez **Paramètres → Marketplace → PowerFusion**. Si les pré-releases ne sont pas proposées, activez l'entité **Pré-release** du dépôt sous **Paramètres → Appareils et services → Marketplace**, puis activez son interrupteur. Revenez sur PowerFusion et sélectionnez explicitement **`v0.1.0-alpha.3`** dans les versions proposées. Si elle n'apparaît pas, gardez alpha.2 : n'utilisez ni `main`, ni le ZIP.
3. Lancez la mise à jour depuis le gestionnaire, puis redémarrez Core lorsqu'il le demande. Vérifiez le chargement de l'entrée existante, les mêmes quatre entités et un cumul conservé (il peut avancer si l'estimation reprend). Le suivi longitudinal commence à la migration : pas d'historique reconstruit, pas de premier bloc inventé.

### Première installation via Marketplace

1. Ouvrez **Paramètres → Marketplace → Ajouter depuis un lien**. Connectez GitHub si demandé (autorisation de lecture publique), entrez `https://github.com/Moosketair/powerfusion` et choisissez **Intégration** si demandé.
2. Activez les pré-releases comme ci-dessus. Sélectionnez et installez explicitement **`v0.1.0-alpha.3`**. Si le tag n'est pas proposé, arrêtez-vous. Marketplace installe l'archive source du tag, pas le ZIP joint.
3. Redémarrez Core si demandé. Dans **Paramètres → Appareils et services → Ajouter une intégration**, choisissez PowerFusion. Sélectionnez les deux capteurs ci-dessus quand ils affichent des valeurs numériques. Le flux refuse un couple incohérent ; il ne modifie pas les capteurs. Vérifiez que quatre entités apparaissent. Un capteur de puissance indisponible au départ n'est pas à lui seul une erreur d'installation.

### ZIP hors ligne : labo isolé uniquement

Vérifiez le SHA-256 du ZIP. Copiez seulement `custom_components/powerfusion/` depuis le dossier racine de l'archive, Core arrêté si vous remplacez des fichiers. Après redémarrage, utilisez le flux d'ajout ci-dessus sur une instance vierge. Ne mélangez pas installation manuelle et Marketplace.

## Lire les résultats

| Entité | Usage |
|---|---|
| Puissance active estimée (W) | Estimation, **pas** une mesure certifiée. `method: adaptive_ratio` ou `east_mean` ; le second est une moyenne d'EAST, pas une mesure de la dernière seconde. `sinsts_supported` signifie qu'une observation SINSTS est utilisable par le modèle, pas que la radio ou le compteur est en bonne santé. `valid_until` est une échéance projetée en UTC, pas une date Linky. |
| Énergie calculée (kWh) | Intégrale des seules périodes valides, dernier total confirmé sur disque. Un trou n'est ni intégré ni rattrapé ; l'index **EAST reste la référence** et la source à utiliser pour le suivi des kWh. |
| Écart énergétique signé (kWh) | Calculé − EAST sur le dernier bloc complet ≥300 s avec ≥10 quanta, aux mêmes bornes de réception. |
| Erreur énergétique signée (%) | 100 × écart / ΔEAST sur le même bloc. Alpha.3 conserve un bloc valable et le marque historique si obsolète. Ni elle ni l'écart ne constituent une mesure métrologique indépendante. |

Il faut au minimum 10 s et 2 quanta sur deux observations EAST admissibles pour la première estimation. Des publications identiques ou des états restaurés ne démarrent pas le calcul. Un SINSTS activé mais simplement absent à l'attachement ne bloque plus le repli ; une source désactivée dans le registre est refusée. Lors d'un démarrage natif de Core avant tout état SINSTS numérique utilisable, le premier retour de SINSTS à un état numérique non restauré n'autorise qu'une **nouvelle collecte EAST**, pas un ratio. Une suppression d'état annule cette possibilité, même pendant le démarrage. Au rechargement ordinaire ou après une coupure en session, un état `unavailable`, `unknown`, restauré ou supprimé bloque ; le retour numérique (possiblement en cache) ne suffit pas. Un rechargement dans le même Core conserve en RAM un verrou déjà posé, sans conserver d'ancienne valeur. Le zéro et les faibles charges peuvent rester indisponibles bien plus de 30 s. Ne forcez pas des écritures ou des changements d'appareils pour obtenir une valeur.

Les diagnostics HA de l'entrée distinguent abstention, échéance, interruptions et erreur disque sans exporter les index, mesures ou chronologies. En cas de liaison compteur modifiée, rétablissez la paire d'origine ou configurez une nouvelle entrée distincte ; ne réutilisez pas le ledger avec un autre compteur. En cas de ledger illisible ou d'échec de sauvegarde, ne supprimez pas le fichier pour « réparer » : sécurisez d'abord une sauvegarde cohérente Core arrêté. En cas de panne persistante, le dernier reste non durable peut être perdu, jamais reconstitué à partir d'EAST.

## Désinstallation et retour arrière

1. Avant changement, faites une sauvegarde cohérente de la configuration et de la version installée. Le ledger (`.storage/powerfusion.energy.<id de l’entrée>`) fait partie des données de cette entrée ; aucune valeur n'est exportée vers un autre service.
2. **Retour arrière Marketplace chez le pilote :** restaurez la sauvegarde cohérente d'avant la mise à jour. Le cumul revient à son point de sauvegarde : si l'historique Recorder est conservé, restaurez-le au même point. Ne restaurez pas un ancien ledger isolé avec des statistiques plus récentes ; Home Assistant pourrait interpréter le recul comme un nouveau cycle de compteur. Ne supprimez pas l'entrée. Le retour des fichiers à alpha.2, testé en labo avec le ledger alpha.3 courant, a conservé le cumul et les identifiants. Alpha.2 ignore l'extension longitudinale et peut l'effacer lorsqu'elle écrit le cumul ; un retour ultérieur à alpha.3 commence alors un nouveau suivi. Le retour arrière via le gestionnaire distant n'a pas été qualifié par ce test de labo.
3. **Retrait définitif** : retirez d'abord l'entrée PowerFusion dans Appareils et services. Cela supprime son ledger, pas les capteurs ZLinky. Désinstallez ensuite le dépôt dans Marketplace (ou retirez seulement `custom_components/powerfusion` Core arrêté si installation manuelle). Redémarrez et confirmez que les sources existent toujours. L'historique Recorder n'est pas effacé par PowerFusion. Réinstaller comme nouvelle entrée repart d'un nouveau total calculé.
