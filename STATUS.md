---
schema: 1
name: GeoLeaf Studio pour QGIS
pitch: "Un profil GeoLeaf complet écrit depuis les couches et les styles d'un projet QGIS"
group: GeoLeaf
status: active
summary: "Le projet de démonstration, retenu comme projet réel, s'exporte de QGIS et démarre dans GeoLeaf sans retouche."
next_action: "Regarder les captures QGIS et GeoLeaf de la démo et valider la porte du sprint 0"
waiting_on: me
gate: "Une couche catégorisée du projet de démonstration démarre dans GeoLeaf sans retouche, vue par Mattieu"
roadmap: ../geoleaf-js/_docs_projet/travail/roadmaps/roadmap_plugin-qgis.md
links:
  cdc: ../geoleaf-js/_docs_projet/vision/CDC_plugin-qgis.md
---

<!-- Fiche de suivi lue par Desk (skill statut, schéma 1). Réécrite en place, sans date à venir ni compte. -->

## Où on en est

- Socle en place : dépôt GitHub `geoleaf/qgis` (privé), contrat GeoLeaf embarqué, validateur Python du même avis qu'AJV.
- Outillage de l'atelier : skills de session, hook pre-commit, règles de code et d'un plugin QGIS 4.
- Paquet construit par `make package`, contrôlé selon les règles du dépôt officiel QGIS.
- Version d'essai : cases à cocher et export dans un dossier, en anglais et en français.
- Projet QGIS de démonstration (`make demo`) : Guyane, fichiers, WFS, WMS, WMTS, XYZ, API. Son profil démarre dans GeoLeaf ; écarts relevés dans `demo/README.md`.
- Styles repris : symbole unique et catégorisé simples. Le reste est listé comme non repris.

## Ensuite

1. Valider la porte du sprint 0 sur les captures de la démo, puis clore le sprint.
2. Ouvrir le modèle de profil (brouillon, écriture minimale, validation complète).
3. Avant publication : e-mail du plugin, compte OSGeo, dépôt rendu public.
