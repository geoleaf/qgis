# GeoLeaf Studio pour QGIS

Un plugin QGIS qui écrit un **profil GeoLeaf-JS complet** à partir des couches et des styles d'un
projet QGIS. C'est l'équivalent, dans QGIS, du greffon studio de GeoLeaf-JS.

**État : version d'essai.** Elle coche des couches vectorielles et écrit le profil dans un dossier.
Elle reprend les symboles uniques et catégorisés simples, les étiquettes simples et les seuils
d'échelle ; ce qu'elle ne reprend pas est listé à l'écran après l'export.

## Essayer

Il faut QGIS 4 sous Windows et ce dépôt sous WSL.

```bash
make install
```

Puis, dans QGIS, activer « GeoLeaf Studio » dans le gestionnaire d'extensions (extensions
expérimentales comprises) et l'ouvrir par le menu Internet.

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

Il faut [uv](https://docs.astral.sh/uv/). Les textes du plugin s'écrivent en anglais dans le code et se
traduisent dans `geoleaf_studio/i18n/`.

## Licence

GPL v2 ou ultérieure (`LICENSE`). Les fichiers de `geoleaf_studio/contract/` et de
`tests/fixtures/qml-oracle/` viennent de GeoLeaf-JS, sous licence MIT : leur mention est dans
`geoleaf_studio/contract/LICENSE-GEOLEAF-JS`.
