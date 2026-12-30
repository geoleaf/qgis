# GeoLeaf Studio pour QGIS

Plugin QGIS (PyQGIS, QGIS 4, Python 3.12) qui écrit un profil GeoLeaf-JS depuis un projet QGIS.
Spécification et décisions : `docs/reference/fiche-plugin.md`. Roadmap de réalisation close ; le backlog est dans le
dépôt voisin `geoleaf-js`, `_docs_projet/registres/backlog_technique.md`. Aucun statut de sprint ici.

Dépôt GitHub : `geoleaf/qgis`, public depuis le 30/12/2026. Les commits sont signés `contact@mp-i.pro`, jamais d'une adresse personnelle.

## Où lire

- `.claude/rules/workflow.md` (enchaînement des skills, tailles, Git), `code-python.md` (propreté, sécurité),
  `qgis-plugin.md` (QGIS 4 et dépôt officiel). Lire celle qui convient **avant** de créer un fichier.
- `.claude/kit.md` : chemins et commandes des skills de session (`/plan-sprint`, `/feature`, `/maj-cdc`,
  `/roadmap`, `/fin-session`). Ces skills sont des copies de `~/dev/platform/claude/skills` : jamais modifiés ici.
- `docs/README.md` : index des documents.

## Règles

- `geoleaf_studio/profile/` et `output/` n'importent jamais `qgis` : cette partie se teste seule. `reader/`
  et `plugin.py` portent tout ce qui dépend de QGIS.
- `geoleaf_studio/contract/` et `tests/fixtures/qml-oracle/` sont des **copies** : `make contract`
  les refait depuis un commit de GeoLeaf-JS, on ne les modifie jamais à la main.
- Ce que le style QGIS a et que GeoLeaf ne reçoit pas devient une `Loss`, montrée à l'utilisateur.
  Jamais de perte passée sous silence.
- Le projet QGIS ouvert n'est jamais modifié : un style se lit sur un clone de la couche.
- Le nom du style par défaut est traduit par QGIS (« défaut », « default ») : le lire, jamais l'écrire.
- Aucune dépendance Python : QGIS n'en installe pas. Ni `eval` ni `exec`, ni binaire : le dépôt
  officiel les refuse. Paquet de 25 Mo au plus.
- Une source de couche peut contenir un mot de passe : elle n'est ni écrite, ni affichée, ni journalisée.
- Ni envoi sur un serveur, ni publication, ni push sans accord explicite de Mattieu.

## Contrôles

`make hooks` une fois après le clone. `make check` à chaque commit (ce que lance le hook pre-commit) ;
`make test-qgis` si `reader/`, `output/`, `i18n/` ou `plugin.py` change ; `make parity` si `profile/` ou le
contrat change ; `make package` si le paquet ou `metadata.txt` change. Pas de CI distante ni de workflow GitHub.

`tools/install.sh` copie le plugin dans le profil QGIS de Windows ; QGIS le relit après rechargement.
`make demo` construit le projet QGIS de démonstration, support des essais de toute la roadmap (`demo/README.md`).
Un essai dans QGIS ouvert (serveur MCP) crée son propre `QgsProject()` et ne touche pas à celui de Mattieu.
Pour voir la carte, le profil se sert par interception de route sur un vhost de GeoLeaf-JS : aucun serveur à lancer.

Commits : `type(portée): sujet` en français, au présent.
