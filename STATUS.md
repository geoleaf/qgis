---
schema: 1
name: GeoLeaf Studio pour QGIS
pitch: "Un profil GeoLeaf complet écrit depuis les couches et les styles d'un projet QGIS"
group: GeoLeaf
status: active
summary: "Plugin 0.9.8 prêt, accordé à GeoLeaf 4.0.1 : un profil complet sort de QGIS. Roadmap close ; publication officielle accordée."
next_action: "Trancher ce que le plugin fait du menu et des couches datées avant la publication de la 0.9.8"
waiting_on: me
gate: "Publication : compte OSGeo et dépôt public, à réunir par Mattieu"
roadmap: null
links:
  cdc: docs/reference/fiche-plugin.md
---

<!-- Fiche de suivi lue par Desk (skill statut, schéma 1). Réécrite en place, sans date à venir ni compte. -->

## Où on en est

- Sprint 0 clos : porte validée par Mattieu sur le projet de démonstration.
- Socle en place : dépôt GitHub `geoleaf/qgis` (privé), contrat GeoLeaf embarqué, validateur Python du même avis qu'AJV.
- Outillage de l'atelier : skills de session, hook pre-commit, règles de code et d'un plugin QGIS 4.
- Paquet construit par `make package`, contrôlé selon les règles du dépôt officiel QGIS.
- Projet QGIS de démonstration (`make demo`) ; écarts relevés dans `demo/README.md`.
- Sprint 1 clos : brouillon à commandes annulables, validation, bundle identique à l'octet à celui du studio.
- Sprint 2 clos : fenêtre ancrable, cases par groupe, couche et style, export annulable, brouillon gardé avec le projet.
- Sprint 3 clos : classes, règles, expressions, étiquettes, seuils et icônes repris ; les pertes sont dites en clair. Quinze styles de référence, écarts nommés.
- Sprint 4 clos : préremplissage depuis QGIS, onglet Validation, dossier ou zip, remplacement sans perte. Relecture indépendante corrigée.
- Sprint 5 clos : tous les réglages du studio dans la fenêtre, générés depuis le descripteur, jusqu'au style de chaque classe.
- Sprint 6 clos : fonds et images servis par leur adresse, WFS et GeoJSON en ligne lus à leur service quand il l'accepte. Une adresse à clé ne sort jamais.
- Sprint 7 clos : ouverture d'un profil, mise à jour par couche, aller-retour avec le studio à trois versions. Relecture indépendante : dix-huit constats, corrigés.
- Sprint 8 clos : aperçu servi sur 127.0.0.1, mêmes octets que l'export et même carte au pixel ; il suit les réglages et rend les erreurs de la page.
- Sprint 9 clos : envoi par SFTP, données d'abord et `profile.json` en dernier. Coupé à chaque commande, il laisse une carte entière ; clé de serveur changée refusée ; essayé sur un serveur réel. Relecture indépendante : vingt-trois constats, corrigés.
- Sprint 11 commencé : guide en deux langues, version 0.9.0 installée dans un profil QGIS neuf, contrat passé à GeoLeaf-JS 3.34.0.
- Recette finale jouée : sept scénarios tenus, treize écarts relevés dont deux P1, corrigés chacun avec son test ; la contre-recette en a trouvé dix de plus, puis cinq, puis trois, tous corrigés (0.9.5).
- Remarque de Mattieu reprise (0.9.6) : le fond de carte se choisit dans le panneau de droite. Envoi rejoué sur le serveur de développement, coupure et reprise comprises.
- Recette validée par Mattieu le 27/12/2026, roadmap close, spécification écrite dans `docs/reference/fiche-plugin.md`.
- Version 0.9.7 du 29/12/2026 : e-mail du plugin et README en anglais, pour la publication officielle.
- Version 0.9.8 du 30/12/2026 : contrat GeoLeaf-JS 4.0.1, aperçu dans la nouvelle interface, frise comprise ; archive piégée refusée.
- Même version, avant tout envoi : un profil de GeoLeaf 3 ou un ancien brouillon n'est plus bloqué par les réglages que
  la 4.0 a retirés ; ils sont nommés. Branche `fix/reglages-retires-v4`, à fusionner.

## Ensuite

1. À trancher : créer un menu depuis le plugin, et traduire les couches temporelles de QGIS en couches datées
   (aujourd'hui, leur date est perdue sans message).
2. Publication au dépôt officiel de QGIS, (B-657) : version 0.9.8 prête ; restent un compte OSGeo et le dépôt public.
3. Au backlog de GeoLeaf-JS : icône des thèmes au téléphone (B-655).
