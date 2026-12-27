# Analyse des diagrammes — GeoLeaf Studio pour QGIS, 27/12/2026

## Conforme
- 01 Cas d'utilisation : conforme à QG-01 à QG-21.
- 02 Export : une erreur bloque, un remplacement se confirme, une annulation n'écrit rien (QG-17, QG-18, QG-23).
- 03 Envoi : `profile.json` part en dernier, c'est lui qui met la carte en service (QG-21).
- 04 Lien d'une couche : rien ne vient de QGIS tant que l'utilisateur ne le prend pas (QG-19).

## Incohérences
| N° | Gravité | Diagramme | Le code fait | Le CDC dit | Question |
|---|---|---|---|---|---|
| D1 | mineure | 02 et 03 | Le nom du profil commande son identifiant, donc son dossier, même après un premier export | Rien | Garder l'identifiant une fois le profil écrit ou ouvert (écart A2) |

## Non couvert par le CDC
Rien d'autre que ce que montrent les diagrammes.

## Suite
Enchaînement automatique : l'accord de Mattieu du 27/12/2026 vaut pour les choix sans perte de donnée.
