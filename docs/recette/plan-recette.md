# Plan de recette — GeoLeaf Studio pour QGIS

Les scripts cités sont partis avec la recette validée : `git show 291888e:docs/recette/finale/scripts/<nom>` les rend.
Les références QG et M sont dans [`fiche-plugin.md`](../reference/fiche-plugin.md).

## Environnement
| | |
|---|---|
| Pile | QGIS 4 sous Windows, dépôt sous WSL, GeoLeaf-JS voisin (`../geoleaf-js`) |
| Paquet | `make package`, puis le contenu du **zip** dans le dossier du plugin ; rechargement par le MCP QGIS |
| Projet | `bash tools/qgis.sh demo/build.py --folder <dossier neuf>` ; jamais celui de l'utilisateur |
| Carte | `finale/scripts/geoleaf.mjs` : profil servi par interception de route sur `demo.geoleaf.local.test` |
| Studio | Studio de GeoLeaf-JS servi de la même façon (M-6) |
| Serveur | Conteneur Alpine avec OpenSSH et une clé jetable, sur `127.0.0.1:52222` |
| Langue et thème | Second QGIS sur un profil temporaire : `userLocale` **et** `overrideFlag`, thème par `styleHints().setColorScheme` |
| Interdits | Projet ouvert et réglages de l'utilisateur, `QgsAuthManager`, serveurs réels sans accord |

## Profils
| Id | Nom | Rôle | Format |
|---|---|---|---|
| qgis | Cartographe | Tient la fenêtre du plugin | 430 × 900 |
| geoleaf | Visiteur | Regarde la carte publiée | bureau 1280 × 860, téléphone 412 × 839 |

## Parcours
| N° | Parcours | Réf. CDC | Script |
|---|---|---|---|
| 01 à 03 | M-1 projet neuf, M-2 deux styles sur cinq, M-3 non repris | QG-03 à QG-11, QG-15 | `m1_m3.py` |
| 04 et 05 | M-4 réglages, annulation, réouverture ; M-5 couche lourde, FlatGeobuf | QG-02, QG-06, QG-12 à QG-14, QG-23 | `m4_m5.py`, `flatgeobuf.py` |
| 06 | M-6 profil modifié dans le studio | QG-19 | `m6.py` |
| 07 | M-7 envoi, coupure en plein fichier, clé changée | QG-21 | `m7.py`, `guet.sh` |
| 08 et 09 | Démonstration entière, dossier et zip, aperçu | QG-16 à QG-18, QG-20, QG-22 | `demo.py` |
| 10 et 11 | Refus, clavier, anglais, thèmes | QG-16, QG-24 | `clavier_refus.py`, `anglais_clair.py` |

Tous commencent par `commun.py`, exécuté dans la même portée. Les preuves chiffrées vont dans `preuves.json`.

## Pièges connus
- Les services de l'IGN répondent parfois en plus de six secondes : attendre 25 s avant une capture.
- Cocher une couche marque le projet « modifié » : c'est voulu. QG-22 se mesure juste avant et après l'export.
- Une couche éteinte dans QGIS sort éteinte : l'allumer pour la voir.
- En local, 18 Mo partent en moins d'une seconde : la coupure se déclenche depuis le conteneur.
- Fermer un QGIS d'essai par `actionExit`, après avoir vidé le projet : `exit()` le fait planter, avec ou sans le plugin.
