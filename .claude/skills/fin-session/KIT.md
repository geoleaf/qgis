# Fiche du dépôt pour le kit — `.claude/kit.md`

<!-- Générique. Source unique : ~/dev/platform/claude/skills ; copié par `skills-sync`. -->

Les skills du kit (feature, fin-session, maj-cdc, plan-sprint, roadmap) servent tous les dépôts
de l'atelier. Leurs chemins et commandes ont une **valeur par défaut**, celle des dépôts Odoo
(colonne de droite). Un dépôt qui range autrement déclare ses écarts dans `.claude/kit.md`, à
raison d'une section `## <clé>` par écart, en texte libre ; la section **remplace** la valeur par
défaut, et une clé absente garde son défaut. Le fichier ne recopie jamais un défaut.

Dans les skills, une valeur se note `kit.<clé>`, souvent suivie de son défaut, par exemple « le
journal (`kit.journal`, défaut `docs/livrables/dev/JOURNAL.md`) ». Lire `.claude/kit.md` une fois,
au début du skill ; sans ce fichier, tous les défauts s'appliquent.

| Clé | Ce qu'elle désigne | Défaut |
|---|---|---|
| `index` | index des documents, portée de chacun | `docs/README.md` |
| `reference` | documents qui font foi (CDC, specs, architecture, métier) | `docs/reference/` |
| `sources` | documents à ne jamais modifier | `docs/reference/sources/` |
| `decisions` | ADR | `docs/reference/decisions/` |
| `specs` | où vit la spécification d'une fonctionnalité, choix de son emplacement, modèle d'une fiche, gardes à lancer après modification | CDC maître et spécification client, d'après l'index |
| `etat` | état courant | corps de `STATUS.md`, ou `docs/livrables/dev/ETAT.md` tant qu'il existe |
| `journal` | journal de session : fichier, en-tête d'entrée, plafond, rotation, garde | `docs/livrables/dev/JOURNAL.md`, entrées non numérotées, plafond 15, rotation dans `docs/livrables/dev/journal/JOURNAL-AAAA-MM.md` (versionné, ligne d'index), aucune garde |
| `changelog_public` | journal public des changements visibles par les utilisateurs, et sa publication | aucun |
| `historique_livre` | historique du comportement livré, par unité livrable | `<module>/readme/HISTORY.md` (format : `kit.regles_docs`) |
| `roadmaps` | dossier des roadmaps | `docs/livrables/dev/roadmaps/` |
| `audits` | dossier des audits | `docs/livrables/dev/audits/` |
| `regles` | enchaînement des commandes, session significative, décision structurante, plafonds de taille, règles Git | `.claude/rules/workflow.md` |
| `regles_docs` | format des documents internes, ADR, versions, diagrammes | `.claude/rules/docs.md` |
| `ci` | lint, tests, CI locale | les commandes de CLAUDE.md |
| `pile` | technologie : couches, ordre d'implémentation, tests propres, migration, référence technique, environnement de dev | Odoo (ci-dessous) |
| `controles_pile` | contrôles de pile du mode `sprint` de fin-session (§5) | Odoo (ci-dessous) |

## Défaut de `pile` — Odoo

- **Couches** : logique pure (moteur, s'il existe) · modèles · sécurité · vues et OWL · exports ·
  données · i18n.
- **Ordre** : contrats et logique pure + tests de référence → modèles, sécurité, ACL
  (`ir.model.access.csv`) → vues et OWL → exports → i18n.
- **Tests propres** : tests de droits (`.claude/rules/odoo-tests.md`) pour tout champ, action ou
  export réservé à un groupe.
- **Migration** : module déjà installé dont le modèle de données change → script et version du
  manifeste selon `.claude/rules/odoo-xml.md`.
- **Référence technique** : sources Odoo de référence (chemin dans CLAUDE.md).
- **Environnement de dev** : instance de dev (`-u <module>`, redémarrage).

## Défaut de `controles_pile` — Odoo

- **Code** : manifestes conformes à `.claude/rules/odoo-xml.md`, chaque dépendance utilisée.
- **Tests** : chaque saut motivé selon `.claude/rules/odoo-tests.md` ; chaque `tests/test_*.py`
  importé dans `tests/__init__.py`.
- **Sécurité** : SQL brut et `sudo()` conformes à `.claude/rules/odoo-python.md` ; ACL de chaque
  modèle concret et `groups=` des champs sensibles conformes à `.claude/rules/odoo-xml.md`.
