---
name: plan-sprint
description: >
  Prépare le plan d'un sprint de la roadmap active, en mode plan : aucune écriture avant
  approbation. Déclencheurs : « prépare le sprint N », « plan sprint N », « planifie le sprint ».
argument-hint: "[N° de sprint] [contexte de la roadmap]"
---

<!-- Générique : aucune mention propre à un projet. Source unique : ~/dev/platform/claude/skills ;
     les copies des dépôts se mettent à jour par `skills-sync`, jamais à la main (un hook
     pre-commit refuse une copie qui dérive). -->

# /plan-sprint — plan de sprint, aucun code

**Chemins et commandes** : une valeur notée `kit.<clé>` prend son défaut, sauf si `.claude/kit.md`
du dépôt la déclare (clés et défauts : `.claude/skills/fin-session/KIT.md`). Lire `.claude/kit.md`
d'abord.

**Mode plan strict** : aucun fichier écrit ni modifié, aucune commande qui change un état (git,
instance, base). Recommander d'emblée de basculer l'outil en mode plan (Maj+Tab par défaut) :
seul le harness garantit l'absence d'écriture, pas cette consigne.

## 1. Cibler

- Roadmaps : `ls <kit.roadmaps>/*.md` (défaut `docs/livrables/dev/roadmaps/`). Aucune : le dire,
  renvoyer à la première action de l'état courant (et à `/roadmap`), s'arrêter. Plusieurs sans
  précision : demander laquelle.
- Sprint cible : celui demandé, sinon le premier non terminé (`status:` autre que `done` dans le
  bloc `roadmap-v`).
- Lire le sprint en entier : objectif, prérequis, étapes, tâches, critères.

## 2. Vérifier les prérequis

- Sprints précédents terminés ; ADR dont le sprint dépend acceptés, s'il en existe
  (`grep -Hi -m1 'statut' <kit.decisions>/*.md`) ; garde-fou de phase de CLAUDE.md levé
  si le sprint contient du code ; bloquants et questions de l'état courant (`kit.etat`).
- Prérequis manquant : signaler le blocage et ce qui le lève ; ne jamais le contourner.

## 3. Pré-vol de chaque tâche — définition de référence

Avant tout verdict sur une tâche, la revérifier : une case cochée, un renvoi ou une annonce ne
prouvent rien.
- Code : `grep -rn '<id | modèle | fichier>'` — déjà faite, en partie faite, fichier réécrit ou
  supprimé ?
- Historique : `git log --oneline -20` et `grep -n '<id>' <kit.journal>` — faite
  entre-temps ?
- Motif : la contrainte qui la justifiait (spec, ADR) tient-elle encore ?

Une tâche infirmée se **requalifie dans le plan** (constat + commande qui le prouve) ; elle ne
s'exécute pas telle quelle et ne se supprime pas en silence.

## 4. Lire les entrées de chaque tâche

- Section de la spécification (`kit.specs` : CDC maître, spécification client ou fiche), son
  critère d'acceptation, les ADR liés.
- Tâche client absente des specs : Gate 1 de `/feature` à anticiper (texte à proposer, `/maj-cdc`).
- Règles qui couvrent les fichiers prévus : `kit.regles`, et
  `grep -H -A6 '^paths:' .claude/rules/*.md` s'il en existe.
- Fichier prévu au-delà des plafonds de `kit.regles` : découpe inscrite au plan.

## 5. Rendre le plan

```
Sprint N — {thématique} · roadmap {fichier} · objectif : {repris tel quel}
Prérequis : {vérifiés | bloquant : … — levé par …}
Pré-vol : {tâche requalifiée : constat — commande}

Étape N.M — {titre} ({F-XX.X | SP-XX | interne})
  Fichiers : {créer | modifier} {chemin} (~{lignes})
  Gates : {Gate 1 : section à lire | spec à écrire} · {Gate 2 : points à confirmer}
  Règles à lire : {kit.regles · .claude/rules/…}
  Tests : {unitaires · jeu de référence · tests propres à la pile · migration}
  Risques : {…}

Recette : {cas d'utilisation touchés (docs/recette/cas/), existants ou à créer | aucun effet visible}
Points d'attention : {dépendances, risques transverses}
Questions à l'éditeur : {question — contexte, options, recommandation}
```

Chaque question porte sa propre explication : l'éditeur doit pouvoir trancher sans relire le plan.
Aucune estimation de durée ni date de calendrier, sauf règle contraire du CLAUDE.md du projet.

## 6. Après approbation explicite seulement

- Aucun code avant un « oui » explicite sur le plan ; un plan amendé se resoumet.
- Réaliser étape par étape selon `/feature` : sa Gate 2 reprend le découpage approuvé et ne se
  redemande que s'il change.
- Statuts de la roadmap : règle de `/fin-session` §1 ; fin de session significative :
  `/fin-session`.
