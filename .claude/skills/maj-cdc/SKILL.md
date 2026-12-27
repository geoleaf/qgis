---
name: maj-cdc
description: >
  Met à jour un document qui fait foi (CDC, fiche de spécification, architecture, métier) après un
  changement, une décision ou un CDC reçu de Claude.ai. Déclencheurs : « mets à jour le CDC »,
  « mets à jour la spec », « voici la nouvelle version du CDC ».
argument-hint: "[document ou identifiant] [changement]"
---

<!-- Générique : aucune mention propre à un projet. Source unique : ~/dev/platform/claude/skills ;
     les copies des dépôts se mettent à jour par `skills-sync`, jamais à la main (un hook
     pre-commit refuse une copie qui dérive). -->

# /maj-cdc — modifier ce qui fait foi

**Chemins et commandes** : une valeur notée `kit.<clé>` prend son défaut, sauf si `.claude/kit.md`
du dépôt la déclare (clés et défauts : `.claude/skills/fin-session/KIT.md`). Lire `.claude/kit.md`
d'abord.

Demande : `$ARGUMENTS`.

## 1. Identifier le document

- Par son rôle dans l'index `kit.index` (CDC maître, spécification client, CDC technique,
  architecture, métier, fiche) et selon la hiérarchie des sources de CLAUDE.md ; pour une fiche,
  par la règle d'emplacement de `kit.specs`.
- Fiche absente : l'écrire sur le modèle que désigne `kit.specs`, jamais un format inventé.
- `grep -rn '<identifiant>' <kit.reference>` : sa section et **tous** les documents qui le citent.
- **Ne jamais modifier** — le dire à l'éditeur, citer l'écart, s'arrêter :
  - `kit.sources` ;
  - un fichier ou une section marqués dans leur en-tête « extrait normatif », « copié tel quel »
    ou « ne pas modifier » ;
  - une décision acceptée de `kit.decisions` (une nouvelle décision la remplace).

## 2. Relire contre le code

- Relire la section **et** le code concerné (grep, `git log -- <chemins>`), jamais de mémoire.
- Écart entre code et document : dire lequel a tort. Si c'est le code qui s'écarte d'un
  comportement spécifié, proposer de corriger le code plutôt que le document, et demander.
- Changement MINOR ou MAJOR (§4) : présenter le plan (sections touchées, avant / après) avant
  d'écrire.

## 3. Modifier

- Aucun ajout hors de la demande ; aucun contenu recopié d'un autre document (y renvoyer).
- Diagramme Mermaid modifié : régénérer son SVG dans le même commit (`kit.regles_docs`).
- Si `kit.specs` nomme une garde pour la section modifiée, la lancer.

## 4. Versionner

- Seuls les documents à frontmatter Desk (`version:`) se versionnent ; un document interne n'a
  pas de version (`kit.regles_docs`).
- Montée PATCH, MINOR ou MAJOR, `date:` et bloc `revisions` : régime A du skill `mpi-documents`
  (section « Versioning documentaire »), relu avant de choisir. Nouvelle ligne en fin du bloc
  `revisions`, même auteur que les précédentes ; `status:` inchangé sauf instruction de l'éditeur.
- MINOR ou MAJOR : renvois selon `kit.regles_docs`, en cherchant l'**ancienne** version majeure.mineure
  (`grep -rn 'vX\.Y' <kit.reference> <kit.index>`).

## 5. CDC reçu de Claude.ai

- Il remplace le fichier existant (règle de l'index `kit.index`) ; jamais un second fichier
  à côté.
- Avant d'écraser : `diff` de l'ancien et du nouveau, présenté à l'éditeur ; vérifier que la
  `version:` reçue est supérieure et que le bloc `revisions` la porte. Ne pas ré-incrémenter.
- Puis les renvois de §4 si la version majeure.mineure a changé.

## 6. Finir

- Le changement traduit une décision structurante (`kit.regles`) ou un arbitrage entre sources :
  ADR « proposé » dans `kit.decisions` (format : `kit.regles_docs`), ou le proposer à l'éditeur.
- `/fin-session` : entrée de JOURNAL (document, ancienne → nouvelle version, sections touchées).
