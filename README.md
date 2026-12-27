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

| Commande         | Effet                                                                      |
| ---------------- | -------------------------------------------------------------------------- |
| `make check`     | Lint, format, typage, sécurité et tests sans QGIS                          |
| `make test-qgis` | Tests dans le Python de QGIS, sans fenêtre                                 |
| `make parity`    | Verdicts du validateur comparés à ceux d'AJV, sur des profils justes et abîmés |
| `make contract`  | Copie les schémas, le descripteur et les styles témoins de GeoLeaf-JS      |

## Licence

GPL v2 ou ultérieure (`LICENSE`). Les fichiers de `geoleaf_studio/contract/` et de
`tests/fixtures/qml-oracle/` viennent de GeoLeaf-JS, sous licence MIT : leur mention est dans
`geoleaf_studio/contract/LICENSE-GEOLEAF-JS`.
