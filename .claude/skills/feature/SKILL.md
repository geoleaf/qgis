---
name: feature
description: >
  Développe une fonctionnalité en trois gates (périmètre, spécification, découpage confirmé) avant
  tout code, ou corrige un bug en mode court. Déclencheurs : « ajoute … », « implémente … »,
  « feature : … », « développe F-XX.X / SP-XX », « corrige le bug : … ».
argument-hint: "[F-XX.X | SP-XX | description | correctif : description]"
---

<!-- Générique : aucune mention propre à un projet. Source unique : ~/dev/platform/claude/skills ;
     les copies des dépôts se mettent à jour par `skills-sync`, jamais à la main (un hook
     pre-commit refuse une copie qui dérive). -->

# /feature — fonctionnalité en trois gates

**Chemins et commandes** : une valeur notée `kit.<clé>` prend son défaut, sauf si `.claude/kit.md`
du dépôt la déclare (clés et défauts : `.claude/skills/fin-session/KIT.md`). Lire `.claude/kit.md`
d'abord.

**Garde-fou de phase** : si CLAUDE.md en pose un et qu'une de ses conditions n'est pas remplie,
aucun code. Le dire, proposer la conception ou la documentation à la place, s'arrêter.

**Mode correctif** (argument `correctif : …` ou « corrige le bug : … ») : un bug dans le fil
normal, sans changement de comportement spécifié. Pas de gates : branche `fix/<nom>` ; cause racine
d'abord, prouvée (reproduction ou test qui échoue) ; corriger sans casser l'existant ; test qui
verrouille le correctif ; `kit.ci` ; `/fin-session`. Si la cause racine révèle un comportement à
spécifier ou un découpage sur plusieurs couches : le dire, et repasser par les gates ci-dessous.

## Gate 0 — périmètre

- Identifier la cible : son identifiant (F-XX.X, SP-XX…) ou, à défaut, la demande reformulée.
- Vérifier qu'elle relève du périmètre actif (CLAUDE.md, « Où on en est » de l'état courant
  `kit.etat`, portée du document dans l'index `kit.index`) et que la spécification maître ne
  l'exclut pas.
- Hors périmètre, ou contraire à un non-négociable de CLAUDE.md : **s'arrêter**, dire pourquoi,
  demander.

## Gate 1 — spécification

- **Où elle va** : si `kit.specs` impose de choisir l'emplacement (module, couche, paquet), le
  trancher ici, avec sa grille, avant d'écrire la spécification.
- **Identifiant présent** dans la spécification (`kit.specs`) : lire la section, son critère
  d'acceptation, puis les ADR liés s'il en existe (`grep -rln '<id>' <kit.decisions>`).
- **Fonctionnalité absente des specs** : proposer le texte de spécification (sur le modèle que
  désigne `kit.specs`, jamais un format inventé), le faire valider, l'intégrer par `/maj-cdc`,
  puis reprendre ici.
- **Refacto ou correctif interne** : pas de Gate 1 ; le document concerné se met à jour après coup.
- **Pré-vol** (définition : `.claude/skills/plan-sprint/SKILL.md` §3) sur l'identifiant, les
  modèles, champs, modules et termes visés : ce qui existe se réutilise ou s'étend ; ce qui est
  déjà fait se signale au lieu de se refaire.

## Gate 2 — découpage : présenter, puis ATTENDRE la confirmation

1. **Couches touchées** : celles de `kit.pile` (défaut Odoo : logique pure · modèles · sécurité ·
   vues et OWL · exports · données · i18n).
2. **Fichiers** à créer ou modifier, avec leur taille prévue ; au-delà des plafonds de
   `kit.regles`, proposer la découpe ici, pas après. Surface publique ou budget (taille, bundle)
   que fixe `kit.pile` : impact mesuré avant et après.
3. **Règles à lire par fichier** : celles de `kit.regles`, et dans `.claude/rules/` celles dont
   les `paths` le couvrent (`grep -H -A6 '^paths:' .claude/rules/*.md`, s'il en existe).
4. **Tests** : unitaires de la logique ; jeu de référence concerné, rejoué en entier si une logique
   partagée change ; tests propres à `kit.pile` (défaut Odoo : tests de droits pour tout champ,
   action ou export réservé à un groupe).
5. **Migration** : selon `kit.pile` (défaut Odoo : module installé dont le modèle de données
   change → script et version du manifeste).
6. **Ordre** : celui de `kit.pile` (défaut Odoo : contrats et logique pure + tests de référence →
   modèles, sécurité, ACL → vues et OWL → exports → i18n).
7. **Branche** `feature/<id>-<nom>` et commits prévus (règles Git de `kit.regles`).
8. **Recette** (dépôt avec une interface) : le changement touche-t-il ce que l'utilisateur voit ou
   fait ? Si oui, les cas d'utilisation touchés (`docs/recette/cas/`), à créer ou à compléter.
9. **Questions à l'éditeur**, chacune avec son explication ; décision structurante : ADR
   « proposé » (`kit.regles`).

Ne rien écrire avant une confirmation explicite du découpage.

## Réalisation (après confirmation)

- Créer la branche ; implémenter dans l'ordre confirmé, chaque fichier après lecture de sa règle.
- Découpage à revoir en cours de route (fichier, couche ou test imprévu) : s'arrêter et le
  représenter.
- Lint, puis tests de ce qui est touché (et jeux de référence si une logique partagée change),
  avec `kit.ci`. Commande absente : demander, n'en inventer aucune.
- Environnement de dev de `kit.pile` (défaut Odoo : instance de dev, `-u <module>`, redémarrage) :
  selon les interdits de CLAUDE.md ; supprimer une base ou un volume se demande toujours.
- Interface ou comportement vu par l'utilisateur modifié : `/recette fonction <nom>` (skill `recette`,
  s'il est installé sur le poste), ses correctifs compris, avant de clore. Vaut aussi pour le mode
  correctif. Rien de visible : le dire en une ligne, pas de recette.
- Clore par `/fin-session` : mises à jour documentaires, contrôles, puis commit.
