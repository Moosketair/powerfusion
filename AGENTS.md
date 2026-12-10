# PowerFusion — consignes de travail

- Priorité : précision instantanée démontrée par une référence indépendante, puis cohérence énergétique, réactivité, stabilité et disponibilité évaluées séparément.
- Intégration Home Assistant autonome, locale, passive, configurable depuis l'interface. Pas d'Eleconomy, de Node-RED, d'écriture sur les sources, de commande ni de téléversement. EAST reste la référence des kWh.
- Depuis le lot 02 : ZLinky/TIC seulement, aucune pince même expérimentale, aucun apprentissage automatique ou persistant. Une seule puissance publique. Le total calculé est indépendant du contrôle EAST, sans rattrapage ni correction rétroactive.
- Séparer les algorithmes purs, l'appariement des observations et l'adaptateur HA. Ne pas traiter une arrivée HA comme un timestamp compteur ; ne jamais présenter une estimation comme une mesure physique exacte.
- Tests sur un Core isolé, jamais sur une configuration de production montée en écriture. Ne pas commiter de traces réelles, diagnostics téléchargés, jetons ou fichiers de configuration HA.
- Respecter le périmètre du macro-lot autorisé. Conserver le prototype de départ en Git ; aucun remote, push, déploiement ou publication sans autorisation explicite. Après les tests, audit indépendant selon le profil applicable et validation humaine avant le lot suivant.
- Voir [projet](docs/PROJECT.md), [plan](docs/ROADMAP.md), [tests](docs/TESTING.md) et [méthode scientifique](docs/SCIENTIFIC_METHOD.md).
