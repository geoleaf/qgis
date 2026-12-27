---
schema: 1
name: GeoLeaf Studio pour QGIS
pitch: "Un profil GeoLeaf complet écrit depuis les couches et les styles d'un projet QGIS"
group: GeoLeaf
status: active
summary: "Couches, styles et services de QGIS sortent dans un profil GeoLeaf vérifié, en dossier ou en zip, avec tous les réglages du studio."
next_action: "Ouvrir un profil existant et le mettre à jour sans rien perdre (sprint 7)"
waiting_on: ai
gate: "Aller-retour à l'octet des profils de démonstration ; archive hostile refusée ; un réglage du studio survit"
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
- Sprint 4 clos : préremplissage depuis QGIS, onglet Validation, dossier ou zip, remplacement sans perte. Relecture indépendante corrigée.
- Sprint 5 clos : tous les réglages du studio dans la fenêtre, générés depuis le descripteur, jusqu'au style de chaque classe.
- Sprint 6 clos : fonds et images servis par leur adresse, WFS et GeoJSON en ligne lus à leur service quand il l'accepte. Une adresse à clé ne sort jamais.

## Ensuite

1. Enchaîner les sprints 7 à 9 selon le plan approuvé, sans push ; décisions consignées au CDC.
2. Recette finale, correctifs et contre-recette, puis validation par Mattieu.
3. Avant publication : e-mail du plugin, compte OSGeo, dépôt rendu public.
