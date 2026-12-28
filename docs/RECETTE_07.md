# Recette R04 — G optimisée

PowerFusion 0.1.0-alpha.5 conserve quatre entités et une seule puissance estimée.
Le calcul est local. Il utilise exclusivement EAST et SINSTS du même compteur. Le suivi existant continue à la mise à jour. Relever séparément l’heure de changement de version pour distinguer les essais.

## Ce qui change

- Une fenêtre validée permet de soustraire une estimation des pertes entre VA et W. Le moteur privilégie une fenêtre courte après un changement marqué si les VA se stabilisent. À faible sortie relative, il pondère progressivement la correction par le ratio validé.
- Si les publications semblent décalées, le moteur peut attendre jusqu’à 2 s depuis la réception HA validée d’EAST avec la dernière estimation admissible et utiliser temporairement le dernier coefficient fiable. Une fenêtre rejetée ne peut jamais renouveler ce coefficient. Une indication transitoire peut rester erronée.
- À expiration des VA, une moyenne EAST récente et compatible peut assurer la transition uniquement à compter du rappel. La limite de 30 s s’applique à chaque preuve. Si un message identique arrive après échéance avant la minuterie, il peut réveiller ce même repli sans renouveler aucune preuve. Une perte explicite coupe la sortie. Aucun trou n’est comblé a posteriori.
- La méthode de calcul est exposée par l’attribut `method`. Les valeurs possibles sont `adaptive_ratio`, `additive`, `awaiting_pair`, `phase_guard`, `east_mean` et, si un zéro est prouvé, `zero_apparent`. Le diagnostic indique `guarded_additive`. Un ancien tableau de bord qui interprète seulement deux méthodes peut mal les nommer.

## Avant et après mise à jour

Suivre le [guide](INSTALLATION.md) pour la sauvegarde, la mise à jour et le retour arrière.
Vérifier que l’entrée, les quatre identifiants, le cumul confirmé, le dernier bloc et la date de début des horizons sont conservés. Une indisponibilité initiale est normale pendant la collecte de nouvelles preuves. Une contradiction peut interrompre le contrôle court même si la puissance reste disponible pendant le déphasage. Un bloc historique seul ne démontre donc pas une coupure. Une valeur historique est datée et le cumul peut avancer dès la reprise.

Relever le temps sans estimation, le nombre et la durée des interruptions, le temps par méthode et les erreurs de stockage. Comparer aux mêmes bornes EAST le cumul global et les seuls intervalles entièrement couverts. Distinguer une source invalide d’un silence, d’une contradiction et d’un retard d’affichage de la carte. Ne pas piloter de charge à partir du candidat.

## Limites

L’estimation reste expérimentale. Le profil synthétique à facteur de puissance constant de 0,82 a donné un biais de +2,03 %. Les arrivées groupées, les très faibles charges et les transitions rapides restent sensibles. Un bon accord avec EAST ne prouve ni l’exactitude des watts instantanés ni la latence physique. EAST reste la référence pour les kWh.

Les essais et les règles de calcul sont décrits dans [le laboratoire G](LAB_G_07.md). Les diagnostics ne contiennent aucune courbe brute.
