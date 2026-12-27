# GeoLeaf Studio pour QGIS

Un plugin QGIS qui écrit un **profil GeoLeaf-JS complet** à partir des couches et des styles d'un
projet QGIS. C'est l'équivalent, dans QGIS, du greffon studio de GeoLeaf-JS.

Cocher les couches et les styles, régler la carte, la voir dans le navigateur, puis l'écrire dans un
dossier ou un zip, ou l'envoyer sur un serveur. Ce que GeoLeaf ne sait pas dessiner est toujours dit.

**Guide : [français](docs/guide.md) · [English](docs/guide.en.md)**

## Installer

Il faut QGIS 4. Dans le gestionnaire d'extensions, **Installer depuis un ZIP**, choisir
`geoleaf_studio-<version>.zip` ; puis menu **Internet > GeoLeaf Studio**.

Depuis ce dépôt, sous WSL avec QGIS sous Windows : `make install`.

## Développer

| Commande         | Effet                                                                          |
| ---------------- | ------------------------------------------------------------------------------ |
| `make hooks`     | Une fois après le clone : installe les outils et le hook pre-commit            |
| `make check`     | Tous les contrôles du hook, sur tout le dépôt, tests sans QGIS compris         |
| `make test-qgis` | Tests dans le Python de QGIS, sans fenêtre                                     |
| `make i18n`      | Relève les textes à traduire ; échoue tant qu'il en manque                     |
| `make package`   | Construit le zip dans `dist/` et lui applique les règles du dépôt officiel     |
| `make demo`      | Construit le [projet QGIS de démonstration](demo/README.md) dans Documents     |
| `make release`   | Le même, en refusant ce qui empêche une publication                            |
| `make parity`    | Verdicts du validateur comparés à ceux d'AJV, sur des profils justes et abîmés |
| `make contract`  | Copie les schémas, le descripteur et les styles témoins de GeoLeaf-JS          |
| `make engine`    | Fige le moteur que l'aperçu télécharge                                         |

Suivre une nouvelle version de GeoLeaf-JS : [procédure](docs/reference/mise-a-jour-contrat.md).

Il faut [uv](https://docs.astral.sh/uv/). Les textes du plugin s'écrivent en anglais dans le code et se
traduisent dans `geoleaf_studio/i18n/`.

## Licence

GPL v2 ou ultérieure (`LICENSE`). Les fichiers de `geoleaf_studio/contract/` et de
`tests/fixtures/qml-oracle/` viennent de GeoLeaf-JS, sous licence MIT : leur mention est dans
`geoleaf_studio/contract/LICENSE-GEOLEAF-JS`.
