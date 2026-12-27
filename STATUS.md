---
schema: 1
name: GeoLeaf Studio pour QGIS
pitch: "Un profil GeoLeaf complet écrit depuis les couches et les styles d'un projet QGIS"
group: GeoLeaf
status: active
summary: "Couches, styles, étiquettes, seuils et icônes de QGIS sortent dans un profil GeoLeaf ; ce qui ne passe pas est listé dans la fenêtre."
next_action: "Écrire la première sortie complète : préremplissage, validation, remplacement d'un dossier, zip (sprint 4)"
waiting_on: ai
gate: "Le projet de démonstration, exporté en dossier et en zip, démarre dans GeoLeaf"
roadmap: ../geoleaf-js/_docs_projet/travail/roadmaps/roadmap_plugin-qgis.md
links:
  cdc: ../geoleaf-js/_docs_projet/vision/CDC_plugin-qgis.md
---

<!-- Fiche de suivi lue par Desk (skill statut, schéma 1). Réécrite en place, sans date à venir ni compte. -->

## Où on en est

- Sprint 0 clos : porte validée par Mattieu sur le projet de démonstration.
- Socle en place : dépôt GitHub `geoleaf/qgis` (privé), contrat GeoLeaf embarqué, validateur Python du même avis qu'AJV.
- Outillage de l'atelier : skills de session, hook pre-commit, règles de code et d'un plugin QGIS 4.
- Paquet construit par `make package`, contrôlé selon les règles du dépôt officiel QGIS.
- Version d'essai : cases à cocher et export dans un dossier, en anglais et en français.
- Projet QGIS de démonstration (`make demo`) : Guyane, fichiers, WFS, WMS, WMTS, XYZ, API. Son profil démarre dans GeoLeaf ; écarts relevés dans `demo/README.md`.
- Sprint 1 clos : brouillon à commandes annulables, validation, bundle identique à l'octet à celui du studio.
- Sprint 2 clos : fenêtre ancrable, cases par groupe, couche et style, export annulable, brouillon gardé avec le projet.
- Sprint 3 clos : classes, règles, expressions, étiquettes, seuils et icônes repris ; les pertes sont dites en clair. Quinze styles de référence, écarts nommés.

## Ensuite

1. Enchaîner les sprints 4 à 9 selon le plan approuvé, sans push ; décisions consignées au CDC.
2. Recette finale, correctifs et contre-recette, puis validation par Mattieu.
3. Avant publication : e-mail du plugin, compte OSGeo, dépôt rendu public.
