# Livraison alpha — procédure conditionnelle

Ne pas exécuter d'opération distante à partir du lot 04. L'installation distante dépend d'une autorisation distincte et d'un verdict GO.

## Décisions du pilote

- Confirmer que le code et l'icône originale peuvent être redistribués ; choisir la licence et identifier le titulaire. Aucune licence n'est présente dans l'historique inspecté. Un dépôt public ne vaut pas licence ; ne pas supposer MIT ou reprendre la licence de Home Assistant.
- Confirmer le propriétaire, le nom exact du dépôt GitHub et les mainteneurs. Remplacer les URL `powerfusion.invalid` et `codeowners: []` avant livraison. Garder `0.1.0-alpha.2` et les quatre identités. Refaire le ZIP et recalculer son SHA-256 après ces changements, puis tester ce ZIP.

## Seulement après accord

1. Vérifier l'arbre et le commit final local, les preuves, le statut de la recommandation et l'absence de fichiers privés dans les objets destinés au dépôt. Lancer `python3 tools/package_alpha.py --release-repository PROPRIETAIRE/DEPOT` et exiger le succès. Ce garde-fou structurel ne détermine pas les droits.
2. Créer le dépôt GitHub **public** confirmé, avec Issues, une description claire (estimation expérimentale active ZLinky pour Home Assistant) et les topics `home-assistant`, `hacs`, `zlinky`, `linky`, `energy`. Pousser uniquement la branche et le contenu approuvés. Vérifier le succès de la CI Python/paquet, Hassfest et HACS sur le commit distant. Aucun `ignore` HACS n'est prévu.
3. Après ces validations seulement, poser le tag `0.1.0-alpha.2` au commit validé, le pousser puis créer une **pré-release**, non marquée stable ou « latest ». Reprendre [le changelog](../CHANGELOG.md), les limitations, le minimum Core, la procédure de retour arrière et joindre le ZIP déterministe avec son SHA-256. `hacs.json` laisse Marketplace installer l'archive source GitHub ; le ZIP joint est une alternative pour le labo. Ne pas soumettre au catalogue par défaut dans cette livraison.
4. Depuis un **autre Core isolé** 2026.12.1, utiliser le dépôt personnalisé et le canal pré-release pour vérifier réellement téléchargement, installation, quatre entités et retrait. Une CI rouge, une incohérence d'empreinte ou un échec d'installation arrête la livraison ; ne pas présenter la pré-release comme qualifiée.
