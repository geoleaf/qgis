# Kit de session — écarts de GeoLeaf Studio pour QGIS

<!-- Lu par les skills du kit (feature, fin-session, maj-cdc, plan-sprint, roadmap), copiés depuis
     ~/dev/platform/claude/skills par `skills-sync`. Une section par clé qui s'écarte du défaut
     (clés et défauts : .claude/skills/fin-session/KIT.md) ; une clé absente garde son défaut.
     Ce fichier est propre au dépôt : il se modifie ici, pas dans la source du kit. -->

Les chemins qui commencent par `../geoleaf-js/` désignent le dépôt voisin GeoLeaf-JS. Une
modification là-bas se committe là-bas, avec ses propres contrôles.

## reference

`docs/reference/` : `fiche-plugin.md` (la spécification), `mise-a-jour-contrat.md`, `menage-disque.md`.

## sources

`geoleaf_studio/contract/` et `tests/fixtures/qml-oracle/` : copies refaites par `make contract`,
jamais modifiées à la main.

## decisions

Pas d'ADR : §« Décisions » de `docs/reference/fiche-plugin.md` (D1, D2…). Une décision s'y ajoute après l'accord de
l'éditeur. Une règle durable du code va dans `.claude/rules/`.

## specs

`docs/reference/fiche-plugin.md` : exigences QG-NN, scénarios M-N, décisions. Elle change en même temps
que le code qu'elle décrit.

## journal

Pas de journal de session : l'état vit dans le corps de `STATUS.md`, l'historique dans `git log`, et ce
qu'un sprint apprend dans la fiche du plugin.

## changelog_public

`CHANGELOG.md`, format Keep a Changelog, **en anglais** : `make package` copie l'entrée de la version
dans `metadata.txt`, où le gestionnaire d'extensions de QGIS la montre. Toute modification visible de
l'utilisateur s'inscrit sous `## [Unreleased]`.

## historique_livre

`CHANGELOG.md`, le même fichier.

## roadmaps

Aucune en cours : celle de la réalisation est close (27/12/2026) et sortie de GeoLeaf-JS. Une nouvelle va dans
`../geoleaf-js/_docs_projet/travail/roadmaps/`. Le backlog du plugin : `../geoleaf-js/_docs_projet/registres/backlog_technique.md`,
B-655 à B-657.

## audits

`docs/livrables/audits/`, créé au premier audit.

## regles_docs

Livrables au format du skill `mpi-documents` ; documents du dépôt voisin selon ses règles.

## ci

- À chaque commit : le hook pre-commit, qui lance aussi les tests sans QGIS.
- `make check` : les mêmes contrôles sur tout le dépôt.
- `make test-qgis` si `reader/`, `output/`, `i18n/` ou la fenêtre change (QGIS de Windows, sans écran).
- `make parity` si `profile/` ou le contrat change : schémas, puis profils entiers (documents, bundle, constats).
- `make package` si le contenu du paquet ou `metadata.txt` change.
- Aucun workflow GitHub.

## pile

Plugin QGIS 4 : PyQGIS, Qt 6 par `qgis.PyQt`, Python 3.12, sans dépendance installée.

- **Couches** : `profile/` (Python pur : modèle, schémas) · `output/` (Python pur : écriture) ·
  `reader/` (lecture par l'API de QGIS) · `plugin.py` (fenêtre, cycle de vie) · `i18n/`.
- **Frontières** (vérifiées par `tests/test_architecture.py`) : `profile/` et `output/` n'importent
  jamais `qgis` ; ils lèvent des exceptions typées, que la fenêtre met en mots.
- **Ordre** : modèle et ses tests → lecture et ses tests sous QGIS → fenêtre → traduction française.
- **Tests propres** : pytest dans `tests/`, sans QGIS ; `tests_qgis/` dans le Python de QGIS ;
  scénarios M-1 à M-7 par le serveur MCP de QGIS, sur un `QgsProject()` à part.
- **Migration** : contrat GeoLeaf plus récent → `make contract`, puis `make parity`.
- **Référence technique** : guide PyQGIS (docs.qgis.org), règles de plugins.qgis.org/docs résumées
  dans `.claude/rules/qgis-plugin.md`.
- **Environnement de dev** : QGIS 4 sous Windows ; `make install`, puis rechargement du plugin.

## controles_pile

- **Code** : `make check` vert ; règles de `.claude/rules/qgis-plugin.md` relues sur le diff.
- **Pertes** : tout ce que le sprint ne reprend pas du style QGIS produit une `Loss`.
- **Projet intact** : un test prouve que l'export ne modifie pas le projet ouvert.
- **Traduction** : `make i18n` ne laisse aucun texte non traduit.
- **Paquet** : `make package` vert.
