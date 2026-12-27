<!-- Reprise de projects/oce/.claude/rules/workflow.md, adaptée à un plugin QGIS.
     Sans `paths` : chargé à chaque session, comme CLAUDE.md. -->

# Workflow de travail

## Enchaînement

- Préparer un sprint → `/plan-sprint` (aucune écriture avant approbation).
- Nouvelle fonctionnalité ou correctif → `/feature`.
- Modifier la fiche du plugin (`docs/reference/fiche-plugin.md`) → `/maj-cdc` ; refaire la roadmap → `/roadmap`.
- Fin de session significative (un commit qui change le comportement observable, la structure, les
  dépendances ou le contrat) → `/fin-session` ; fin de sprint → `/fin-session sprint`.
- Fusionner et pousser → `/livrer-branche`.
- Vérifier avant d'affirmer : une case de roadmap ou un comportement de QGIS se re-vérifie dans le code,
  par un test ou dans QGIS.
- Décision structurante (dépendance, format, frontière entre couches, licence) : proposée à l'éditeur,
  puis écrite dans les décisions de la fiche.

## Taille et forme du code

- Fichier source : 700 lignes au plus, découpe envisagée dès 500 ; fonction : 50 lignes au plus.
- Dépassement prévu : proposer la découpe **avant** d'écrire.
- Une responsabilité par fonction ; pas de code mort, pas de `TODO` sans explication.
- Un script ponctuel ne va jamais dans le dépôt.

## Git

- Commit : `type(portée): sujet`, en français, au présent ; un sujet par commit. Types : `feat`, `fix`,
  `refactor`, `test`, `docs`, `chore`, `perf`, `i18n`. Portées : `profil`, `lecture`, `sortie`, `fenetre`,
  `contrat`, `paquet`, `outils`, `docs`, `claude`.
- Branches `feature/`, `fix/`, `refacto/`, `chore/`. Jamais de push ni de fusion sans demande.
- **L'historique deviendra public** : ni nom de client, ni chemin de projet réel, ni donnée réelle, dans un
  fichier comme dans un message de commit.
