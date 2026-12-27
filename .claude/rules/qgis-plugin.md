---
paths:
  - "geoleaf_studio/**"
  - "tests_qgis/**"
  - "tools/package.py"
---

# Plugin QGIS 4 — bonnes pratiques et règles du dépôt officiel

Sources relues le 27/12/2026 : plugins.qgis.org/docs (publish, approval, security-scanning, migrate-qgis4)
et guide PyQGIS (plugins, tasks, authentication). À relire avant chaque publication.

## Qt 6 et API

- Qt s'importe par `qgis.PyQt`, jamais par `PyQt5` ni `PyQt6` **(test)** ; `QAction` vient de `QtGui`.
- Énumérations écrites en entier : `Qt.CheckState.Checked`, `Qgis.GeometryType.Point`.
- Un widget de QGIS avant un widget de Qt quand il existe (`QgsFileWidget`, `QgsMapLayerComboBox`).
- Pas de `.qrc` ni de fichier Python généré : une icône se lit par son chemin.

## Cycle de vie

- `initGui()` ajoute, `unload()` retire tout : menu, action, fenêtre, traducteur, signaux, tâche en cours,
  fichier temporaire. Un rechargement ne laisse aucun double.
- `__init__` n'ouvre rien et ne calcule rien ; la fenêtre se crée au premier appel.
- Tout signal du projet ou de l'application connecté est déconnecté.

## Tâches de fond (`QgsTask`)

- `run()` ne touche ni à `QgsProject`, ni à une couche du projet, ni à un widget : copier les données avant
  de démarrer, ouvrir ses propres couches dans la tâche.
- Une exception qui sort de `run()` fait tomber QGIS : la garder, rendre `False`, la dire dans `finished()`.
- Consulter `isCanceled()` dans les boucles ; garder une référence Python à la tâche.

## Réseau et identifiants

- Requêtes par `QgsNetworkAccessManager` (proxy et certificats de QGIS), avec un délai ; jamais `requests` ni
  `urllib` **(test)**.
- Identifiants par `QgsAuthManager` : le plugin ne garde que l'`authcfg`. Jamais dans `QgsSettings`, le
  projet, un journal ou le profil. Une source de couche peut contenir un mot de passe.

## Textes

- Textes sources en **anglais** : `tr()` dans une classe Qt, `QCoreApplication.translate` ailleurs, toujours
  avec un littéral. Le contexte est le premier argument, écrit en dur.
- Les valeurs passent par `.format(...)` **après** la traduction, jamais dans une f-string traduite.
- Après un changement : `make i18n`, puis compléter `geoleaf_studio/i18n/geoleaf_studio_fr.ts`.

## Messages

- Un résultat s'affiche dans la fenêtre ou la barre de messages de QGIS, jamais par `print` ; un détail
  technique va dans `QgsMessageLog`, sans donnée ni source de couche.

## Paquet **(`make package`)**

- 25 Mo au plus ; `LICENSE`, `metadata.txt`, `__init__.py` ; ni binaire, ni script, ni fichier caché.
- Un constat critique de Bandit, de detect-secrets ou de Flake8 (syntaxe, nom inconnu) **bloque** la version.
  Une empreinte (commit, SHA) passe pour un secret : elle ne va pas dans le paquet.
- `repository`, `tracker` et `email` remplis ; `homepage` mène au README ; description et `about` en anglais,
  sans HTML ; version jamais réutilisée ; changelog à chaque version.
- `qgisMinimumVersion=4.0` ; `supportsQt6` n'existe plus.
- Pas de dépendance Python : QGIS n'en installe pas.
