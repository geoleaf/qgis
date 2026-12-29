---
name: fin-session
description: >
  Clôt une session significative : documents touchés, état courant (fiche STATUS.md, ou ETAT
  tant qu'il existe), JOURNAL et changelog public, contrôles, commit proposé ; seul propriétaire
  des formats d'ETAT et de JOURNAL. Déclencheurs : « fin de session », « on clôture »,
  « mets à jour le journal / l'ETAT / le changelog », « fin de sprint » (argument `sprint`).
argument-hint: "[sprint]"
---

<!-- Générique : aucune mention propre à un projet. Source unique : ~/dev/platform/claude/skills ;
     les copies des dépôts se mettent à jour par `skills-sync`, jamais à la main (un hook
     pre-commit refuse une copie qui dérive). -->

# /fin-session — clore sans rien perdre

Mode : `$ARGUMENTS` (vide = fin de session ; `sprint` = fin de session, puis §5).
**Chemins et commandes** : une valeur notée `kit.<clé>` prend son défaut, sauf si `.claude/kit.md` du
dépôt la déclare (clés et défauts : `KIT.md` de ce skill). Lire `.claude/kit.md` d'abord.
Session significative : au sens de `kit.regles` (« Enchaînement ») ; sinon, le dire et s'arrêter là,
sauf demande expresse de l'éditeur.

## 1. Mettre à jour ce qui a changé (avant le commit)
| Ce qui a changé | Mise à jour |
|---|---|
| Comportement d'un F-XX.X, d'un SP-XX ou d'une fiche de `kit.specs` | `/maj-cdc` |
| Décision structurante (`kit.regles`) | ADR « proposé » dans `kit.decisions`, au format de `kit.regles_docs` ; sa ligne sort de l'état courant une fois acceptée |
| Document ajouté, renommé ou retiré | ligne de l'index `kit.index`, même commit |
| Comportement livré | `kit.historique_livre` |
| Changement visible des utilisateurs, si le dépôt a un `kit.changelog_public` | entrée au format qu'il déclare, puis sa publication s'il en nomme une |
| Travail fait depuis une roadmap | `status:` du sprint et cases des tâches dans le bloc `roadmap-v`, seul à faire foi ; une ligne « Statut » de section ou une colonne Statut qui existe encore est mise d'accord ; version : régime A du skill `mpi-documents`, sauf règle propre au gabarit |
| État courant (étape, sprint, prochaine action, bloquant, décision) | réécrit (§2) |
| Fiche de suivi `STATUS.md` (à la racine, quand elle existe) | réécrite par le skill `statut` (§2), dans le commit de la session ; rien ne change pour le suivi : commit vide `[statut vu]` (skill `statut`) |
| Toute session significative | entrée de JOURNAL (§3) |

## 2. État courant — `kit.etat`
**Fiche `STATUS.md` sans ETAT** (dépôt migré) : l'état courant est le corps de la fiche, réécrit
en place par le skill `statut`, seul propriétaire de ses sections et plafonds (`FORMAT.md`,
« Corps ») ; `next_action` = premier geste de l'action 1 de « Ensuite ». Ce qui ne change pas
d'une session à l'autre (interdits, commandes, points d'attention) va dans CLAUDE.md ou les
règles (`kit.regles`), jamais dans la fiche.

**ETAT** (défaut `docs/livrables/dev/ETAT.md`), tant que le dépôt en a un : corps de la fiche vide,
fiche dans le même commit que l'ETAT, `next_action` = premier geste de son action 1. Réécrit en
place, jamais allongé par le bas, 60 lignes au plus (`wc -l`), sans frontmatter, version
ni historique ; aucun chiffre recopié (compte, version, statut) : citer la commande qui le donne.
En-tête `# ETAT — {Projet}` + commentaire HTML qui rappelle ces règles. Sections :
1. **Où on en est** — étape ou version, sprint, roadmap active (chemin).
2. **Prochaine action** — liste numérotée ; la première s'exécute telle quelle à la reprise.
3. **Bloquants et questions à l'éditeur** — chaque question porte son explication.
4. **Décisions à prendre (deviendront des ADR)** — tableau `Sujet | Bloque` ; ni échéance
   ni estimation de durée.
5. **Points d'attention** — risques et interdits durables.

## 3. JOURNAL — `kit.journal`
Défaut : `docs/livrables/dev/JOURNAL.md`. Non chargé au démarrage ; en-tête
`# JOURNAL — {Projet}` + commentaire HTML (plafond, rotation). Nouvelle entrée **en tête** ;
relire le sommet **au moment d'écrire** (une session concurrente peut avoir écrit entre-temps).
Entrées non numérotées, sauf si `kit.journal` déclare une numérotation : alors `## AAAA-MM-JJ (N) — …`,
N = le plus grand numéro du sommet + 1, jamais réutilisé.

```markdown
## AAAA-MM-JJ — {le fait, pas le thème}

**Demande** : {ce qui a été demandé}
**Livré** : {ce qui a changé : fichiers, commits}
**Constats** : {ce qu'on a appris et qui survit à la session}
**Vérifié par** : {commandes réellement lancées, gates}
**Reste** : {ce qui n'est pas fait, ou « rien »}
```

Le journal porte le récit de ce qu'on a appris (un pré-vol qui requalifie, une garde prouvée, un
instrument qui a menti) : une entrée a la longueur de ses constats. Ni état courant (§2), ni
chiffre qu'une commande réimprime (un chiffre qui nomme un constat daté reste).
Plafond (`kit.journal`, défaut 15) : `grep -cE '^## [0-9]{4}-[0-9]{2}-[0-9]{2}' <journal>`.
Au-delà, dans cet ordre : 1. **verser** les plus anciennes dans la cible de rotation de `kit.journal`
(défaut `docs/livrables/dev/journal/JOURNAL-AAAA-MM.md`, mois de l'entrée, plus récentes en tête ;
fichier versionné, avec sa ligne dans l'index `kit.index`), et les y relire entières ; 2. **retirer**
ces entrées du JOURNAL ; 3. **relire la jonction** (fin du JOURNAL, tête de l'archive) : aucune
entrée perdue ni coupée. Une rotation se verse, elle ne se supprime jamais : un compte revenu au
plafond ne prouve pas que l'entrée existe ailleurs. Si `kit.journal` nomme une garde, la lancer.

## 4. Contrôles avant de rendre la main
- Lint et tests de ce qui a été touché : `kit.ci` dès qu'elles existent ; sinon le dire dans
  **Vérifié par**, sans en inventer. Tout échec se signale avant de clore.
- Fichier au-delà des plafonds de taille de `kit.regles` : signaler.
- Jetables créées pendant la session (bases, bancs, copies, sauvegardes « avant opération ») :
  inscrites (skill `jetables`, s'il est installé sur le poste) ; celles dont la tâche est finie se
  suppriment maintenant, par cette session qui les a créées ; les autres restent `en cours`, avec
  leur suite dans la note.
- Ménage du dépôt : `/menage --releve` (skill `menage`, s'il est installé sur le poste), lecture
  seule. Ce qu'il trouve à supprimer (recettes validées, sorties, worktrees fusionnés, jetables
  anciennes…) se signale en une ligne avec la taille totale, et se propose sans rien supprimer
  d'office : `/menage` le fera sur accord.
- `git status --short` propre : committer sans demander, sur la branche de travail, une fois les
  contrôles verts (règles Git de `kit.regles`), puis annoncer les commits. Jamais de push ni de
  merge sans demande explicite.

## 5. Mode `sprint` — hygiène et optimisation
Après §1 à §4. Chaque point : ✅ ou ❌ avec la sortie ; synthèse dans **Constats**. Les contrôles
de pile (`kit.controles_pile`) s'ajoutent à leur axe.
- **Dépôt** — `git ls-files | grep -iE '\.env$|\.key$|\.pem$|secret'` vide ;
  `git ls-files | grep -E '(^|/)(tmp_|scratch_)|__pycache__|\.pyc$'` vide, aucun script ponctuel
  dans les sources ; `git ls-files | grep -Ei '\.(pdf|xlsx)$'` vide, sauf exception déclarée par
  CLAUDE.md.
- **Code** — `git grep -nE '^\s*print\(|console\.(log|debug)'` vide hors exceptions déclarées par
  CLAUDE.md ; plafonds de `kit.regles` (tri : `git ls-files | xargs wc -l | sort -rn | head`, sur les
  extensions de code du dépôt) ; `git grep -nE 'TODO|FIXME|XXX'` : chacun expliqué, de moins d'un
  sprint (`git blame -L`).
- **Tests** — lint et tests verts (`kit.ci`) ; couverture ≥ cible de CLAUDE.md (sans cible : le
  signaler) ; `git grep -nE 'skipTest|unittest\.skip|(it|test|describe)\.(skip|only)\('` : aucun
  `.only(`, chaque saut motivé.
- **Sécurité** — diff du sprint relu pour `api[_-]?key|password|token|secret`.
- **Docs** — index `kit.index` = disque (`git ls-files` du dossier documentaire) ; identifiants livrés
  conformes à leur spécification (sinon `/maj-cdc`).
- **Recette** — le sprint change ce que l'utilisateur voit ou fait : recette du sprint jouée (ligne dans
  `docs/recette/README.md`) ; sinon ❌, et proposer `/recette sprint <N>` (skill `recette`, s'il est
  installé sur le poste) avant de clore le sprint. Rien de visible : le dire.
- **Suivi** — fiche `STATUS.md` présente : `statusmd check` vert (zéro erreur) ; alertes de
  `statusmd show .` (roadmap, fraîcheur) mises d'accord ou signalées.

**Escalade** — ❌ corrigeable : corriger. Isolé et non corrigeable : tâche au backlog de la
roadmap active. Plus de 3 ❌ sur un axe : audit ciblé via le skill `mpi-documents` (dépôt ou code →
`audit-code`, tests → `audit-tests`, sécurité → `audit-securite`) dans `kit.audits`.
