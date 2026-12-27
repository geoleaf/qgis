# GeoLeaf Studio pour QGIS

Plugin QGIS (PyQGIS, QGIS 4, Python 3.12) qui écrit un profil GeoLeaf-JS depuis un projet QGIS.
Spécification et roadmap : dans le dépôt voisin `geoleaf-js`, `_docs_projet/vision/CDC_plugin-qgis.md`
et `_docs_projet/travail/roadmaps/roadmap_plugin-qgis.md`. Aucun statut de sprint ici.

## Règles

- `geoleaf_studio/profile/` n'importe jamais `qgis` : cette partie se teste seule. `reader/` et
  `plugin.py` portent tout ce qui dépend de QGIS.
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

`make check` à chaque commit ; `make test-qgis` si `reader/`, `output/` ou `plugin.py` change ;
`make parity` si `schema.py` ou le contrat change. Pas de CI distante.

`tools/install.sh` copie le plugin dans le profil QGIS de Windows ; QGIS le relit après rechargement.
Un essai dans QGIS ouvert (serveur MCP) crée son propre `QgsProject()` et ne touche pas à celui de Mattieu.
Pour voir la carte, le profil se sert par interception de route sur un vhost de GeoLeaf-JS : aucun serveur à lancer.

Commits : `type(portée): sujet` en français, au présent.
