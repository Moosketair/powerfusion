# Livraison L01 — procédure conditionnelle

Autorisation L01 pour `Moosketair/powerfusion` public, `main`, pré-release `v0.1.0-alpha.2`. L'autorisation de publier est conditionnelle ; elle n'autorise ni le déploiement pilote ni l'envoi d'un historique contenant des données privées.

## Licence et prérequis

- Licence MIT pour le projet, titulaire déclaré et mainteneur : Moosketair. Le ZIP n'embarque ni Home Assistant (Apache-2.0) ni `voluptuous` (BSD-3-Clause) ; il utilise les bibliothèques de l'environnement hôte et de la bibliothèque standard. L'icône est générée localement par le projet. Ne pas étendre la licence du projet aux composants non distribués.
- Les fichiers et objets atteignables par la branche à publier sont revus avant toute création ou envoi. Un contrôle de secrets ne suffit pas à vérifier l'absence de noms d'entités du pilote, de chemins privés ou d'autres informations identifiantes. Préserver la base qualifiée et les preuves locales ; ne pas pousser d'historique non validé.

## Enchaînement conditionnel

1. Vérifier l'arbre et le commit final local, les preuves et l'absence de fichiers privés dans les objets destinés au dépôt. Lancer `python3 tools/package_alpha.py --release-repository Moosketair/powerfusion` et exiger le succès. Refaire deux fois le ZIP, comparer les octets et la nouvelle empreinte.
2. Créer le dépôt GitHub **public** confirmé, avec Issues, une description claire (estimation expérimentale active ZLinky pour Home Assistant) et les topics `home-assistant`, `hacs`, `zlinky`, `linky`, `energy`. Pousser uniquement la branche et le contenu approuvés. Vérifier le succès de la CI Python/paquet, Hassfest et HACS sur le commit distant. Aucun `ignore` HACS n'est prévu.
3. Après ces validations seulement, poser le tag `v0.1.0-alpha.2` au commit validé, le pousser puis créer une **pré-release**, non marquée stable ou « latest ». Reprendre [le changelog](../CHANGELOG.md), les limitations, le minimum Core, la procédure de retour arrière et joindre le ZIP déterministe avec son SHA-256. `hacs.json` laisse Marketplace installer l'archive source GitHub ; le ZIP joint est une alternative pour le labo. Ne pas soumettre au catalogue par défaut dans cette livraison.
4. Depuis un **autre Core isolé** 2026.12.1, utiliser le dépôt personnalisé et le canal pré-release pour vérifier réellement téléchargement, installation, quatre entités et retrait. Une CI rouge, une incohérence d'empreinte ou un échec d'installation arrête la livraison ; ne pas présenter la pré-release comme qualifiée.
