# Roadmap

## 00 — Inventaire, audit et qualification initiale

Figer le prototype dans le Git local, reproduire ses preuves, qualifier la plateforme avec le Core exact, corriger les défauts de qualification et documenter les limites. Aucun nouvel estimateur, choix définitif, installation de production, dépôt distant ou publication.

## 01 — Acquisition passive et comparaison sur l'installation

Autorisé après validation du lot 00. Voir le [protocole](PROTOCOL_01.md) et le [rapport chiffré](CHARACTERIZATION_01.md). Les logs réels révèlent des champs EAST et VA changeant séparément malgré leur présence dans chaque payload. Cinq estimateurs comparés sans nouveau réglage ; aucune vérité instantanée indépendante disponible.

## 02 — Acquisition robuste, estimation déterministe et contrôle

Autorisé après validation du lot 01. ZLinky/TIC seul, maintien borné et abstention ; une seule puissance estimée et contrôle énergétique découplé. Le [protocole](PROTOCOL_02.md) et le [rapport](QUALIFICATION_02.md) documentent la comparaison, les limites et le candidat provisoire. Ne pas sélectionner un modèle définitivement à partir de ce lot.

## 03 — Disponibilité et faibles charges

Autorisé après validation du lot 02 avec réserves. [Protocole](PROTOCOL_03.md) et [rapport](QUALIFICATION_03.md) : étude de provenance, échéances indépendantes, maintien borné et repli explicite sur une moyenne EAST. Aucun déploiement ni lot suivant sans validation du pilote.

## 04 — Première alpha utilisable

Après validation du lot 03 : [qualification](QUALIFICATION_04.md) de l'amorçage, observation passive et paquet local `0.1.0-alpha.2`. Toute [livraison](LIVRAISON_ALPHA.md) relève d'une autorisation distincte, pas d'un autre macro-lot de développement.

## 05 — Contrôle longitudinal et diagnostics

[Contrôle énergétique](CONTROLE_ENERGETIQUE.md) sur la base de l'alpha.2 publique. Énergie et puissance estimée inchangées ; aucun déploiement, tag ou publication dans ce lot.

## 06 — Fenêtres asynchrones à forte charge

[Enquête, correction et reproduction](FENETRES_06.md) sur alpha.3 publique. Candidat alpha.4 local ; aucune livraison ni modification de production.

## Plus tard, après validation

Rechercher une preuve par champ, puis étudier une politique d'égalité mieux informée sans supposer la fraîcheur. Si une référence indépendante existe déjà, qualifier sa réponse et sa synchronisation avant de comparer l'instantané. Ni achats, ni pinces, ni apprentissage. Qualifier ensuite les versions cibles et les prérequis HACS, seulement après autorisation.
