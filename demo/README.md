# Projet QGIS de démonstration

La Guyane, avec des données ouvertes et quelques couches inventées. Il sert d'appui aux essais de toute la
roadmap et, par décision de Mattieu du 27/12/2026, de projet réel pour la porte du sprint 0. Limite à garder
en tête : ses styles ont été choisis, pas rencontrés.

```bash
make demo
```

écrit `guyane.qgz` et ses données dans `Documents/GeoLeaf-demo` (Windows). Un dossier non vide est refusé :
pour repartir de zéro, le renommer ou le supprimer. Les services se lisent en ligne, il faut donc un réseau.
Le projet construit n'est pas versionné ; QGIS y inscrit le nom de session, à savoir avant de le partager.

## Couches

| Couche | Source | Projection | Styles nommés | Éprouve |
|---|---|---|---|---|
| Communes | GeoPackage, jointure | 2972 | Population, Densité, Intercommunalité, Limites, Dégradé | Gradué, expression, catégorisé, tirets, alias |
| Intercommunalités | GeoPackage, sans géométrie | — | — | Table à ne pas proposer |
| Cours d'eau | GeoJSON | 4326 | Importance, Largeur par donnée | Étiquette courbe, donnée liée |
| Routes | FlatGeobuf | 3857 | Classes, Liseré, Règles et échelles | Deux traits, règles imbriquées, seuils par règle |
| Aérodromes | GeoPackage | 2972 | Usage, Centroïdes | Hachures, trame, générateur de géométrie |
| Lieux d'intérêt | CSV filtré | 4326 | Catégories, Pictogrammes SVG, Règles, Grappes, Carte de chaleur | Formes, SVG, classe à deux valeurs, classe éteinte |
| Stations météo | GeoPackage, fictif | 4326 | Simple, Taille par donnée, Symbole double | Un champ par type, texte HTML hostile |
| Mairies | API geo.api.gouv.fr (GeoJSON) | 4326 | Simple | Donnée distante |
| Points de secours en forêt | WFS IGN | 4326 | Simple | WFS |
| Occupation du sol, Ombrage | WMS IGN | 3857 | — | Images servies |
| Plan IGN, Photos aériennes | WMTS IGN | 3857 | — | Fonds |
| OpenStreetMap | XYZ | 3857 | — | Fond |
| Fond à clé d'API | XYZ, adresse et clé inventées | 3857 | — | Adresse à refuser (tâche 6.3) |
| Relief | GeoTIFF, fictif | 4326 | — | Raster local |
| Arbres | FlatGeobuf, fictif, 120 000 points | 4326 | Points | Poids, annulation, tâche de fond |
| Couche vide, Parties multiples, second « Communes » | GeoPackage | 4326 | défaut d'essai | Cas limites |

Cinq thèmes de carte : Découverte, Transports, Nature, Administratif, Satellite. Deux changent le style d'une
couche. Des seuils portent sur des couches, des étiquettes et des règles : dans Transports, les routes ne
paraissent qu'à partir du 1:2 000 000.

## Sprints servis

- **2** : projections, groupes, filtre, couche lourde, cas limites.
- **3** : styles, étiquettes, seuils ; scénarios M-2 et M-3.
- **4** : titre, emprise, alias, thèmes, crédits.
- **6** : WMS, WMTS, XYZ, WFS, adresse à clé.
- **7 et 8** : un profil assez riche pour la mise à jour et l'aperçu.

Une adresse à mot de passe n'y figure pas : les scanners de secrets la refuseraient ici aussi. Les tests la
fabriqueront.

## Relevé du 27/12/2026, version d'essai

- Les onze couches vectorielles non vides s'exportent ensemble. La couche vide, seule, est refusée avec un message.
- Non repris et annoncé : gradué, règles, grappes, chaleur, SVG, hachures, dégradé, générateur de géométrie,
  formes autres que le cercle, second symbole, donnée liée, étiquette par expression.
- **Non repris et non annoncé** : le placement courbe des étiquettes des cours d'eau (à traiter au sprint 3).
- L'export des 120 000 arbres écrit 17 Mo et bloque QGIS quelques secondes.

### Porte du sprint 0, validée le 27/12/2026

Exporté par le plugin installé dans QGIS, sans retouche, puis ouvert dans GeoLeaf. Les quatre couches
affichées en catégories (routes, cours d'eau, lieux d'intérêt, aérodromes) y prennent les couleurs de leurs classes.
Recensement : 25 styles sur 11 couches, dont 5 sans perte annoncée (Stations Simple, Routes Classes,
Cours d'eau Importance, Communes Intercommunalité, Arbres).

### Ouvert dans GeoLeaf

Profils exportés avec et sans les arbres, chargés dans l'application servie par GeoLeaf-JS et comparés à QGIS
sur trois emprises. Les deux démarrent sans retouche et passent `validate-profiles.cjs`.

- **Fidèle** : positions, classes et couleurs des catégories, épaisseurs, texte et halo des étiquettes, seuils
  d'échelle (routes, noms des lieux, arbres), échelle affichée à 0,4 % de celle de QGIS.
- **Corrigé** : une surface au rendu non repris (ici les communes, graduées) sortait en gris opaque et cachait
  le fond de carte. Elle sort maintenant en contour, avec un fond à 10 % ; la perte reste annoncée.
- **Étiquettes, écarts non annoncés** : posées sur le point et non à côté, renvoyées à la ligne, à plat au lieu
  de suivre le cours d'eau, répétées sur chaque morceau d'une commune et sur chaque tronçon de route.
- À petite échelle, les routes en tronçons courts paraissent en pointillé dans GeoLeaf.
- Fond de carte : celui que GeoLeaf met par défaut ; ceux du projet attendent le sprint 6.

## Relevé du 27/12/2026, sprint 3

Trois profils exportés depuis QGIS ouvert, comparés à QGIS sur la même emprise à trois échelles.

- **Fidèle** : gradué, expression, règles imbriquées, catégories, contours, tirets, étiquettes par expression, icônes
  tirées des SVG, légende. Chaque entité tombe dans la classe que QGIS dessine.
- **Annoncé et approché** : hachure diagonale en petits tirets, fond sous une hachure, seuils propres à une règle,
  étiquettes répétées par morceau de surface et par tronçon de ligne, police.
- **Annoncé et non repris** : dégradé, générateur de géométrie, grappes, chaleur, valeur définie par les données.
- **Démo corrigée** : les numéros de route demandaient une place « autour du point », que QGIS ne pose jamais sur une
  ligne. Ils suivent maintenant la ligne. Le projet déjà construit garde l'ancien réglage.

## Données et licences

`sources/` est un extrait figé et simplifié, refait par `make demo-data`.

- IGN, BD TOPO (routes, cours d'eau, aérodromes, lieux) : Licence Ouverte 2.0.
- Etalab, geo.api.gouv.fr (communes) : Licence Ouverte 2.0.
- Fonds OpenStreetMap : © contributeurs, ODbL. Fonds et services IGN : Géoplateforme.
- Couches marquées « fictif » : inventées par le script, sans lien avec la réalité.
