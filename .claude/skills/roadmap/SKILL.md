---
name: roadmap
description: >
  Génère ou régénère une roadmap de code (sprints) ou une roadmap client/projet par le skill
  mpi-documents. Déclencheurs : « génère la roadmap [contexte] », « roadmap de code »,
  « roadmap client », « audit + roadmap ».
argument-hint: "[contexte, défaut v1] [code | client]"
---

<!-- Générique : aucune mention propre à un projet. Source unique : ~/dev/platform/claude/skills ;
     les copies des dépôts se mettent à jour par `skills-sync`, jamais à la main (un hook
     pre-commit refuse une copie qui dérive). -->

# /roadmap — planifier depuis ce qui fait foi

**Chemins et commandes** : une valeur notée `kit.<clé>` prend son défaut, sauf si `.claude/kit.md`
du dépôt la déclare (clés et défauts : `.claude/skills/fin-session/KIT.md`). Lire `.claude/kit.md`
d'abord.

Demande : `$ARGUMENTS` (contexte par défaut : `v1`).

## 1. Générer ou reprendre ?

- `ls <kit.roadmaps>` (défaut `docs/livrables/dev/roadmaps/` ; absent : aucune roadmap) : contexte
  obligatoire si une autre roadmap existe déjà.
- Une roadmap du même contexte existe : ne la **régénérer** qu'après un nouvel audit, ou quand plus
  de 50 % de ses tâches sont faites **et** que le contexte a changé. Sinon, s'arrêter et reprendre
  la roadmap existante.
- Nature : de code (sprints, tâches) par défaut ; client ou projet (phases, jalons) si la demande le
  dit. Doute : demander.
- « Audit + roadmap » : produire d'abord l'audit (skill `mpi-documents`), puis la roadmap.

## 2. Lire les entrées (les fichiers, jamais la mémoire)

- **État courant** (`kit.etat`) : étape, prochaine action, bloquants, **décisions à prendre**.
- **Spécification maître** (`kit.specs`, défaut le CDC maître) : liste des versions (périmètre et
  exclusions de la version visée), livrables et critères d'acceptation, identifiants et priorités.
- **Spécification client**, s'il en existe une : les SP qu'elle déclare pour la version visée.
- **Dernier audit**, s'il existe (`ls -t <kit.audits>`) : P1 en sprints, reste au backlog.
- **ADR**, s'il en existe (`kit.decisions`), et état réel du code (`git log --oneline`,
  grep) : ce qui est fait ou tranché ne se replanifie pas.
- Rien hors de la version visée : la portée de chaque document est dans l'index `kit.index`.

## 3. Produire par le skill `mpi-documents`

| Nature | Gabarit | Fichier |
|---|---|---|
| Code : sprints, tâches IA / manuel / test | `GABARIT_ROADMAP_CODE` | `<kit.roadmaps>/roadmap_code-<contexte>.md` |
| Client ou projet : phases, jalons | `GABARIT_ROADMAP` | `<kit.roadmaps>/roadmap_<contexte>.md` |

- Suivre le skill en entier (gabarit, `redaction.md`, index du catalogue, versioning) ; nom du
  fichier : celui du tableau, version dans le frontmatter seulement (`kit.regles_docs`).

## 4. Contenu imposé d'une roadmap de code

- **Chaque tâche cite son identifiant** (F-XX.X, SP-XX, ADR-NNNN ou constat d'audit) **et son
  critère d'acceptation** (renvoi à la section du document, sans recopie). Une tâche sans
  identifiant se justifie (socle, outillage) ou sort.
- **Première roadmap de code du projet : sprint 0 = socle** — un ADR par décision en attente dans
  l'état courant ; dépôt et outillage (git, lint, pre-commit, CI) ; environnement de dev et spike
  contre la référence technique de `kit.pile` (défaut Odoo : instance de dev, sources Odoo de
  référence dont le chemin est dans CLAUDE.md) pour lever les inconnues techniques avant le premier
  module.
- Ordre : ce qui bloque d'abord (ce que bloquent les décisions à prendre de l'état courant), puis
  les P1 ; dernier sprint = revue finale du gabarit.
- Couverture : chaque livrable et critère d'acceptation de la version visée est porté par au moins
  une tâche, ou figure au backlog avec sa raison.
- Types de tâches et blocs visuels : ceux du gabarit. Aucune estimation de durée ni date de
  calendrier : l'ordre des sprints et leurs portes de validation en tiennent lieu, sauf règle
  contraire du CLAUDE.md du projet. Le statut des sprints ne s'écrit que dans le bloc `roadmap-v`.

## 5. Finir

- Ajouter la ligne de la roadmap dans l'index `kit.index`, même commit (et retirer
  `roadmaps/` de la mention des absents s'il y figure).
- Présenter à l'éditeur : sprints, nombre de tâches, questions ouvertes (chacune avec son
  explication).
  Elle ne devient active qu'approuvée ; `status` ne change que sur son instruction.
- `/fin-session` : l'état courant cite la roadmap dans « Où on en est » ; sa première action =
  `/plan-sprint` du premier sprint non terminé.
