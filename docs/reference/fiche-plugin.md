# Fiche de référence du plugin

Ce que fait GeoLeaf Studio pour QGIS, comment il est bâti et pourquoi. Écrite à la clôture de la première
réalisation (0.9.8) ; elle change **en même temps que le code qu'elle décrit**. L'usage est dans le
[guide](../guide.md), le suivi du contrat dans [mise-a-jour-contrat.md](mise-a-jour-contrat.md).

## En bref

L'équivalent du greffon studio de GeoLeaf-JS, dans QGIS. On coche les couches et les styles du projet, on règle
GeoLeaf dans des onglets, on valide, puis le profil complet s'écrit dans un dossier ou un zip, ou part sur un
serveur. Il démarre dans GeoLeaf-JS sans retouche.

Trois choix portent l'ensemble :

- **Python seul**, sans dépendance : QGIS n'offre pas de moteur JavaScript à ses plugins et n'installe pas de paquets.
- **Formulaires et contrôles tirés du contrat** de GeoLeaf-JS, copié et daté, jamais recopié à la main.
- **QGIS évalue lui-même** ce qu'il sait mieux faire : reprojection, filtres, expressions, règles de style.

## Architecture

| Paquet | Rôle | Importe `qgis` |
|---|---|---|
| `profile/` | Brouillon, commandes annulables, validation, fusion, compilation du bundle | Jamais |
| `contract/` | Copie datée du descripteur, des schémas et de la page de GeoLeaf-JS | Sans code |
| `reader/` | Couches, styles, étiquettes, services, données ; export en tâche de fond | Oui |
| `output/` | Écriture par bascule, zip, ouverture d'un profil, aperçu local, SFTP | Jamais |
| `ui/` | Fenêtre, onglets, formulaires, phrases montrées | Oui |
| `plugin.py` | Cycle de vie dans QGIS | Oui |

`tests/test_architecture.py` tient ces frontières.

**Trajet d'un export.** `reader/` lit chaque style sur une couche vide de remplacement (`stand_in`), jamais sur celle
du projet, et rend des descriptions ; des commandes les
posent dans le brouillon (`profile/commands.py`, `build.py`) ; `compile.py` écrit les documents, `validate.py` les
juge, `bundle.py` les réunit ; `reader/task.py` écrit les données ; `output/` met le tout en place d'un seul geste.

**Brouillon.** Chaque fichier a une base (ce que donne QGIS, ou le profil ouvert) et les réglages de l'utilisateur
par-dessus. QGIS ne remplace que la base ; dans un profil ouvert, il ne remplace que ce qui lui est demandé.

**Dates.** `reader/dates.py` traduit les réglages temporels d'une couche en bloc `time`. Les attributs qu'il nomme sortent
toujours (`profile/needs.py`), comme ceux des styles. Dans un profil ouvert, il vient avec les réglages de la couche.

**Attribut calculé.** Une classe ou une étiquette que GeoLeaf ne sait pas exprimer est calculée par QGIS à l'export,
entité par entité. Elle est **figée** : elle ne suit pas une donnée modifiée ensuite.

**Réglage retiré.** Une clé que GeoLeaf 4 a supprimée peut rester dans un profil ouvert ou un brouillon gardé. Celles
que le schéma refuse ne sortent pas, sinon rien ne sortirait ; celles des modules, ignorées par la carte, restent.
Les deux sont nommées (`profile/retired.py`).

**Perte.** Tout ce que GeoLeaf ne reçoit pas devient une `Loss`, dite à l'utilisateur par `ui/losses.py`.

## Exigences

| ID | Exigence | Critère d'acceptation |
|---|---|---|
| QG-01 | Une fenêtre QGIS ancrable, aux onglets du studio : Projet, Couches, configuration du cœur, un onglet par module, Validation, Export | Les onglets du plugin et ceux du studio portent les mêmes fichiers pour un même profil |
| QG-02 | Un brouillon à commandes annulables, conservé avec le projet QGIS | Annuler et rétablir rendent l'état exact ; fermer et rouvrir le projet rend le brouillon |
| QG-03 | Une liste des couches du projet, dans l'ordre et les groupes de QGIS, avec une case par couche | Une couche décochée ne laisse ni fichier ni référence dans le profil |
| QG-04 | Sous chaque couche, une case par style nommé de QGIS, et le choix du style par défaut | Une couche à trois styles dont deux cochés sort avec ces deux styles, sélectionnables sur la carte |
| QG-05 | Les données sortent en GeoJSON, WGS 84, filtre QGIS appliqué ; choix des attributs et de la précision | Une couche en Lambert 93 filtrée sort avec le bon compte d'entités, à la bonne place |
| QG-06 | FlatGeobuf proposé pour une couche lourde, avec le greffon requis signalé | Le poids estimé est montré avant l'export ; la couche `.fgb` s'affiche |
| QG-07 | Styles : symbole unique, catégorisé, gradué ; remplissage, trait, tirets, trame, liseré, marqueur | Les couples de référence du studio donnent le même résultat, ou un écart nommé |
| QG-08 | Règles QGIS et classements par expression, évalués par QGIS à l'export | Chaque entité porte le symbole que QGIS lui donne ; une donnée liée est refusée avec le motif |
| QG-09 | Étiquettes : champ, taille, couleur, halo, seuils ; une expression sort en attribut calculé | Le texte affiché est celui de QGIS |
| QG-10 | Seuils de zoom de couche, d'étiquette et de règle, convertis en échelles GeoLeaf | La couche apparaît et disparaît aux mêmes échelles que dans QGIS |
| QG-11 | Légende reprise des libellés de QGIS ; **chaque élément non repris est listé**, par couche et par style | Aucune perte silencieuse : un style volontairement trop riche rend sa liste complète |
| QG-12 | Tous les réglages que le studio expose, par des formulaires générés depuis le descripteur de profil | Une clé ajoutée au descripteur paraît dans le plugin sans code écrit à la main |
| QG-13 | Onglets du cœur : identité et vue, interface, fonds de carte, thèmes, ordre des couches, correspondances | Chaque fichier de `config/core/` s'édite et se relit |
| QG-14 | Un onglet par module, et le greffon à installer quand il en faut un | Le README exporté nomme chaque greffon requis |
| QG-15 | Réglages préremplis depuis QGIS : titre, emprise, nom, alias et groupes ; thèmes de carte proposés comme thèmes | Un projet simple donne un profil valide sans remplir un seul champ facultatif |
| QG-16 | Couches servies : WFS, WMS, WMTS et XYZ déclarées par leur adresse quand GeoLeaf sait les lire | Une couche XYZ devient un fond ou une couche image ; une adresse avec identifiants est refusée |
| QG-17 | Validation avant sortie : schémas, références, attributs, adresses, crédits | Un profil refusé par la validation du dépôt l'est aussi par le plugin |
| QG-18 | Sortie dans un dossier ou un zip, bundle compilé et README compris | Le dossier déposé sous `profiles/` démarre sans retouche et passe la validation du dépôt |
| QG-19 | Ouvrir un profil existant et le mettre à jour sans perdre ce que le plugin ne gère pas | Ouvrir puis réécrire sans geste rend les mêmes fichiers ; un profil du studio s'ouvre, et l'inverse |
| QG-20 | Aperçu du profil dans le navigateur, par le vrai moteur GeoLeaf | Un clic montre la carte telle qu'elle sera publiée |
| QG-21 | Envoi vers un serveur par SFTP, à travers un tunnel SSH ou un VPN si besoin | Une coupure à n'importe quel fichier laisse l'ancienne carte en service |
| QG-22 | Le projet QGIS n'est jamais modifié par un export | Styles courants, filtres, sélection et état « modifié » identiques avant et après |
| QG-23 | QGIS reste utilisable pendant un export, qui s'annule | Annuler ne laisse aucun fichier partiel à l'emplacement désigné |
| QG-24 | Français et anglais ; clavier ; recette menée dans un vrai QGIS | Les scénarios de §Tests passent par le MCP QGIS |

## Sécurité

| Menace | Traitement |
|---|---|
| Mot de passe ou clé d'API dans la source d'une couche QGIS | Seules les adresses publiques sortent ; une chaîne de connexion n'est jamais écrite, ni journalisée |
| Chemin du poste dans le profil exporté | Contrôle de chaque fichier avant la sortie |
| Écrasement d'un dossier existant | Écriture à côté puis bascule ; remplacer un profil demande confirmation ; rien d'étranger n'est supprimé |
| Faux serveur SFTP | Empreinte vérifiée ; un changement d'empreinte bloque l'envoi |
| Identifiants SFTP | Agent SSH ou gestionnaire d'authentification de QGIS ; jamais dans le projet, le profil ou un journal |
| Archive de profil hostile | Plafonds, chemins vérifiés et liste blanche, comme le studio |
| Texte d'une donnée affiché dans l'interface | Texte brut, jamais interprété |
| Aperçu accessible depuis le réseau | Serveur limité à `127.0.0.1`, port éphémère, fichiers du seul profil |

## Tests

Trois niveaux :

1. **Sans QGIS** : modèle, écriture, validation. Les mêmes profils passent dans le plugin et dans la
   validation de GeoLeaf-JS ; un verdict différent est un échec.
2. **QGIS sans fenêtre** : lecture des styles, comparée aux couples de référence ; données, reprojection.
3. **QGIS ouvert, par son serveur MCP** : le vrai parcours.

| Scénario MCP | Déroulé |
|---|---|
| M-1 | Projet neuf, trois couches (points, lignes, surfaces) en projections différentes ; cocher, exporter, ouvrir |
| M-2 | Une couche à trois styles, deux cochés ; seuils, étiquettes, légende comparés entre QGIS et GeoLeaf |
| M-3 | Règles, expression, symbole SVG, dégradé : la liste des éléments non repris est exacte |
| M-4 | Réglages dans chaque onglet, sauvegarde, réouverture, annulation |
| M-5 | Couche lourde : poids annoncé, annulation, aucun fichier partiel |
| M-6 | Mise à jour d'un profil modifié entre-temps dans le studio |
| M-7 | Envoi vers un serveur SFTP jetable, coupure, empreinte changée |

Les captures comparent la carte QGIS et la carte GeoLeaf à la même emprise. Les tests travaillent
sur un projet créé pour eux, **jamais sur le projet ouvert de l'utilisateur**. Le MCP demande que QGIS
soit ouvert et son plugin de connexion démarré.

Commandes : `make check`, `make test-qgis`, `make parity` (voir le [README](../../README.md)).

## Contraintes du dépôt officiel QGIS

Relues à la source le 27/12/2026 (`plugins.qgis.org/docs`, guide PyQGIS).

- Paquet de **25 Mo au plus**, sans binaire ni fichier généré. L'application déployée de GeoLeaf-JS
  dépasse ce poids : l'aperçu (QG-20) ne peut pas l'embarquer telle quelle.
- `LICENSE` et `metadata.txt` obligatoires, dépôt source public au moment de publier.
- Bandit et detect-secrets bloquent l'envoi : ni `exec` ni `eval` dans le plugin.
- QGIS 4 se déclare par `qgisMinimumVersion=4.0` ; `supportsQt6` n'existe plus.

## Ce que GeoLeaf-JS ne permet pas encore

Relevé en réalisant le plugin, qui contourne ou annonce. Les renvois `B-nnn` visent le backlog de GeoLeaf-JS.

| Constat dans GeoLeaf-JS | Ce que fait le plugin en attendant |
|---|---|
| Une hachure `diagonal` se dessine en tirets : la tuile n'a pas la période des lignes inclinées | Annoncé (`hatch-diagonal`) |
| Une classe hachurée fait disparaître le remplissage simple des autres classes de la couche | Le fond simple sort en hachure sans jour |
| Le mode `overlay` perd le fond sous la hachure | Annoncé (`hatch-background`) |
| La légende ignore les hachures `horizontal` et `vertical`, et l'angle des diagonales | Annoncé (`hatch-legend`) |
| Une règle de style n'a pas de seuils d'échelle propres | L'enveloppe va à la couche, chaque règle différente est annoncée |
| Liseré, extrémités et jonctions de trait ne se lisent que dans le style par défaut | Repris s'ils sont communs à toutes les classes, sinon annoncés |
| Les icônes sont liées à la couche, pas au style | Icônes si un seul style sort, sinon annoncé |
| Une comparaison avec `null` peint l'entité dans la couleur par défaut | Une règle de garde cache ces entités |
| Le studio lit `f_diagonal` de Qt dans l'autre sens | Le plugin suit QGIS ; écart nommé dans les couples de référence |
| Les aides du descripteur n'existent qu'en français | Montrées telles quelles, aussi dans la fenêtre en anglais |
| Le descripteur donne `layers[]` du module route sans le déclarer comme collection | Reconnu d'après les clés décrites dessous |
| Le bouton du fond actif est illisible en thème sombre (texte clair sur fond clair) | Boutons éteints par défaut (D57) |
| Un thème de carte ne choisit pas son fond | Annoncé (`theme-basemap`) |
| Un WMTS prend toujours le premier style du service | Annoncé (`service-style`) |
| Au-delà de `maxZoom`, une couche image disparaît au lieu d'agrandir sa dernière tuile | Annoncé (`image-last-zoom`) |
| Une icône demande un attribut dans les données : une couche lue à son service n'en a pas | Annoncé (`icons-served`), copie proposée |
| Au téléphone, la barre des thèmes ne montre que l'icône du thème | Le plugin n'écrit pas encore `icon` : la pastille est vide. À remplir à la main dans l'onglet Carte ; au backlog (B-655) |
| `profile-kit` ne reconnaît ni `pass`, ni `pw`, ni `mdp`, ni `cle` comme noms de secret dans une adresse | Refusé par le plugin seul (D53) |
| Une archive faite pour nuire occupe encore environ 1 Go de mémoire | Coût de lecture compté avant elle, avec les mêmes limites que le studio de GeoLeaf-JS |

## Limites connues

- Non essayé : lecteur d'écran réel, QGIS sous Linux ou macOS, serveur derrière un vrai VPN.
- Un profil ouvert garde ses réglages, y compris les boutons de fond posés sur la carte s'il les montre.
- Après « Enregistrer sous », un profil jamais nommé suit le nouveau nom du projet.
- Publication au dépôt officiel différée (B-657) : il faut un compte OSGeo et un dépôt public. L'e-mail du plugin
  est `contact@mp-i.pro`, choisi par Mattieu le 29/12/2026.

## Hors périmètre

Édition des données ou des styles QGIS depuis le plugin. Rasters locaux à découper en tuiles. Mise en page
d'impression. Installation de GeoLeaf-JS sur le serveur. Configuration du VPN ou du serveur SSH.
Écriture dans une base de données. Reconstruction d'un projet QGIS depuis un profil.

## Décisions

D1 à D5 validées avant la réalisation. D58 et D59 décidées par Mattieu le 30/12/2026. D6 à D57 prises en cours de route, puis relues avec la recette finale,
validée le 27/12/2026. Une décision nouvelle s'ajoute à la suite, après l'accord de l'éditeur.

| N° | Sujet | Retenu | Pourquoi, et ce qui est écarté |
|---|---|---|---|
| D1 | Emplacement du code | Un dépôt séparé, `geoleaf-qgis` | Autre langage, autre cycle, autre licence. Dans GeoLeaf-JS, il heurterait la règle MIT et des gates pensées pour npm |
| D2 | Licence | GPL v2 ou ultérieure, pour le seul plugin | Il s'appuie sur PyQGIS et vise le dépôt officiel . Les fichiers MIT repris gardent leur mention |
| D3 | Diffusion | Zip privé jusqu'à la recette, puis dépôt officiel QGIS sur accord de l'éditeur | Une publication ouvre un support public ; elle ne se décide pas avant d'avoir vu le résultat |
| D4 | Versions de QGIS | QGIS 4 d'abord  | Le poste a QGIS 4.2.1. Soutenir Qt 5 et Qt 6 double les essais |
| D5 | Positionnement | Un exportateur QGIS entre dans le périmètre de GeoLeaf | Le cadre écarte de « viser le desktop ». Le plugin alimente le modèle de profils, il ne fait pas de GeoLeaf une station SIG |
| D6 | Couche reprise d'un profil | QGIS ne remplace que les clés qu'il fournit ; toute autre clé du profil ouvert est gardée | Tout remplacer effaçait sans le dire les attributs et commentaires d'un profil existant |
| D7 | Validation plus stricte | Le plugin refuse une adresse à identifiants et un nom réservé de JavaScript, que le studio accepte | Le studio publierait le mot de passe, et la couche manquerait au bundle. S'en tenir au studio aurait gardé ces deux défauts |
| D8 | Brouillon dans le projet QGIS | Écrit dans le fichier du projet à chaque geste fait dans la fenêtre, jamais à l'ouverture ni à l'export | Un fichier à part se perdrait en déplaçant le projet. Le projet est alors marqué modifié, comme après tout réglage |
| D9 | FlatGeobuf | Fichier lu en entier, avec le nombre réel d'entités inscrit au profil ; plus de 50 Mo est signalé | La recharge selon la vue sortirait la couche de la légende et de la table ; sans nombre inscrit, GeoLeaf s'arrête à 100 000 |
| D10 | Seuils d'échelle des règles | L'enveloppe va à la couche ; chaque règle dont les seuils diffèrent est annoncée | GeoLeaf n'a pas de seuil par règle ; un rendu par expression de zoom serait fragile |
| D11 | Icônes | Reprises quand un seul style de la couche sort et que le profil n'a pas sa propre taxonomie ; sinon annoncé | GeoLeaf lie les icônes à la couche, pas au style |
| D12 | Motifs serrés (`dense1` à `dense7`) | Fond uni de même encre que le motif de Qt | Le motif de points de GeoLeaf couvre 2 % de la surface, contre 6 à 94 % dans QGIS ; écart nommé avec la référence |
| D13 | Couche à règles | Style de base caché, « autres valeurs » écrites en règle explicite | Une entité qu'aucune classe ne dessine dans QGIS ne doit pas prendre le style par défaut |
| D14 | Fond uni à côté d'une classe hachurée | Hachure sans jour | GeoLeaf cesse de dessiner les fonds simples dès qu'une classe est hachurée |
| D15 | Texte des étiquettes calculées | Espaces insécables, lignes coupées comme dans QGIS | GeoLeaf recouperait les lignes ailleurs |
| D16 | Étiquettes que QGIS ne pose jamais sur une ligne | Laissées de côté | Un style peut les demander sans que QGIS les montre |
| D17 | Valeurs reprises de QGIS | Base du brouillon : elles suivent QGIS tant que l'utilisateur n'y touche pas ; une liste modifiée devient la sienne | Une relecture ne doit pas effacer un choix, ni figer un titre |
| D18 | Groupes de QGIS | Un seul niveau de sections, nommées « Parent / Enfant » | GeoLeaf n'a qu'un niveau |
| D19 | Thèmes de carte | Thèmes principaux ; module `theme-selector` activé dès qu'il y en a plus d'un ; couches ou styles non repris annoncés | Sans ce module, GeoLeaf ne montre pas les thèmes |
| D20 | Attributs affichés | Six au plus dans la bulle, tous dans le panneau | Une bulle de trente lignes ne se lit pas |
| D21 | Remplacer un dossier | Seulement un profil, avec accord ; tout fichier qu'aucun document ne cite est gardé ; jamais un dossier que le projet lit | Aucune perte de fichier de l'utilisateur |
| D22 | Chemins et mots de passe | Erreur dans un document, avertissement dans les données ; chemin seulement probable (`/data/…`) : avertissement | Les données appartiennent à l'utilisateur, et `/data/…` peut être une adresse du site |
| D23 | Écriture des données | Dans un dossier temporaire du poste, puis copie | Un partage réseau demandait des minutes, 12 s désormais |
| D24 | Onglets | Projet, Couches, Carte (fichiers du cœur), Modules, Validation, Export | Six onglets tiennent dans une fenêtre ancrée ; un onglet par fichier non |
| D25 | Réglages sans champ | Source de la couche (QGIS la donne), listes de fichiers et identifiants (le plugin les écrit) | Un réglage que l'export réécrit tromperait |
| D26 | Valeur d'une autre nature que son champ | Montrée et modifiée en JSON | Rien n'est perdu ni converti en silence |
| D27 | Style d'une règle | Mêmes champs que le style de la couche, au lieu du JSON du descripteur | Le schéma donne la même définition aux deux, et c'est la retouche la plus courante |
| D28 | `mapping.json` | Montré seulement s'il est dans le profil ouvert | Il ne sert qu'à des JSON tiers, que le plugin n'écrit pas |
| D29 | Rôle d'une image servie | XYZ et WMTS opaques en fond, le reste en couche image ; au choix de l'utilisateur | Des tuiles opaques cachent tout ce qui est dessous : c'est un fond. Tout en couche image laissait la carte sans fond à choisir |
| D30 | Fonds du profil | Ceux du projet remplacent les fonds d'attente, le premier visible par défaut ; une liste modifiée par l'utilisateur reste la sienne | Même règle que pour les thèmes et les groupes |
| D31 | Lien ou copie d'une couche distante | Lien seulement si le service, interrogé comme un navigateur, donne un GeoJSON entier, en degrés, avec les attributs et ouvert aux autres sites ; sinon copie, raison dite | Les capacités annoncées par un service ne disent ni l'ordre des axes ni le CORS |
| D32 | Icônes d'une couche lue à son service | Marqueur en disque, perte annoncée ; la copie garde l'icône | GeoLeaf pose une icône d'après un attribut, que le service n'a pas. Copier d'office perdait le suivi du service |
| D33 | Adresse à identifiant ou à clé | Image refusée, entités copiées ; seule la raison s'affiche, jamais l'adresse | Une adresse publiée est lue par tout visiteur |
| D34 | Profil venu d'ailleurs | Ouvert sans rien changer ; chaque couche prend de QGIS, sur demande, ses données, ses styles ou ses réglages | Tout reprendre d'office effacerait le travail fait dans le studio |
| D35 | Profil écrit d'ici puis retouché | Fusion à trois versions : dernière version vue, version retouchée, brouillon ; en conflit, le réglage local reste et c'est dit | À deux versions, on ne sait pas quel côté a bougé |
| D36 | Mémoire de la dernière version vue | Un fichier par profil dans le dossier de réglages de QGIS, vingt au plus ; rien dans le projet | Un export ne doit pas modifier le projet QGIS |
| D37 | Archives acceptées | Compression deflate ou aucune, sans zip64, noms distincts à la casse près | bzip2 et LZMA se décompressent sans limite dans le Python de QGIS |
| D38 | Export sur le profil ouvert | L'historique d'annulation s'arrête là quand les données sont remplacées, et la question le dit | Les données d'avant n'existent plus : ces états ne pourraient plus sortir |
| D39 | Page de l'aperçu | `index.html`, `init.js` et `boot-guard.js` copiés par le contrat, sans le studio, la PWA ni l'amorçage de poste | Aucun paquet npm ne les porte ; une page à nous montrerait une autre carte |
| D40 | Moteur de l'aperçu | Vingt paquets npm (12 Mo) figés par `make engine`, SHA-512 vérifié avant ouverture ; une version pas encore publiée laisse la place à la précédente | Embarqué, il doublerait le travail de mise à jour ; non figé, il pourrait changer sans nous |
| D41 | Accès à l'aperçu | 127.0.0.1, port éphémère, clé dans l'adresse, hôte vérifié ; un rapport d'erreur n'est reçu que de la page elle-même | Un site ouvert dans le même navigateur ne doit ni lire ni écrire |
| D42 | Suivi des réglages | Réécriture 0,7 s après le dernier geste ; données gardées si rien ne les touche. Une donnée modifiée dans QGIS demande un clic sur Aperçu | Réécrire 120 000 entités à chaque case cochée serait inutilisable |
| D43 | Client d'envoi | L'OpenSSH du système, avec les réglages, les clés et l'agent de l'utilisateur ; pas de mot de passe. Écarté : une bibliothèque Python embarquée | Aucune dépendance permise ; un mot de passe demanderait à être gardé |
| D44 | Clé du serveur | Toujours vérifiée, rebond compris. Inconnue : montrée puis acceptée par l'utilisateur, notée dans un fichier du plugin. Changée ou révoquée : refus sans contournement | Un « continuer quand même » serait cliqué le jour de l'attaque |
| D45 | Ordre d'un envoi | Données au nom tiré de leur contenu, documents, paquet, puis `profile.json` ; chaque fichier écrit à côté puis basculé. Une donnée que rien ne nomme attend la bascule | Une coupure à n'importe quelle commande laisse une carte entière |
| D46 | Fichiers que la carte ne lit plus | Laissés sur le serveur et nommés dans le compte rendu ; jamais supprimés | Un visiteur peut encore les lire, et rien ne prouve qu'ils sont à nous |
| D47 | Serveurs enregistrés | Sur le poste, dans le profil QGIS ; jamais dans le projet | Un projet se partage |
| D48 | Lenteur des lignes lointaines | Quatre connexions au plus pour ce qui n'a pas d'ordre ; un document inchangé depuis le dernier envoi n'est pas renvoyé | Sur une ligne lointaine, un renvoi à l'identique prenait plus de 75 s, il en prend 50, export compris |
| D49 | Guide de l'utilisateur | En français et en anglais, dans `docs/` du dépôt du plugin | La fenêtre existe dans ces deux langues |
| D50 | Numéro de version | 0.9.0, marquée expérimentale, jusqu'à l'accord de publication ; 1.0.0 ensuite | Le dépôt officiel et l'utilisateur lisent ce numéro comme une promesse |
| D51 | Contrat suivi | GeoLeaf-JS 4.0.1 depuis la 0.9.8 (nouvelle interface, menu) ; l'aperçu le dit | Le plugin et le studio doivent donner le même avis sur un même profil |
| D52 | Identifiant du profil | Suit le nom jusqu'à la première sortie du profil, puis ne change que par son propre champ. Écarté : le recalculer à chaque renommage, ou le figer dès la première coche | Un nouveau nom créait une seconde carte sans le dire ; figé trop tôt, deux projets visaient le même dossier |
| D53 | Secrets dans une adresse | Le plugin est plus strict que `profile-kit` : `pass`, `mdp`, `api-cle`… refusés, où que soit l'adresse dans un texte ; nom de compte, clé d'accès ou longue suite hexadécimale signalés sans bloquer. Écarté : attendre la même règle dans GeoLeaf-JS | Une adresse publiée est lue par tous ; le verdict commun aux deux outils reste inchangé |
| D54 | Clé d'un autre type sur un serveur connu | Laissée à OpenSSH, qui la refuse déjà. Écarté : un contrôle en plus dans le plugin, retiré après essai | Il n'apportait rien et refusait à tort des serveurs neufs |
| D55 | Correctifs de la recette | Versions 0.9.1 à 0.9.4, une par tour ; chaque écart a son test | La contre-recette juge un paquet nommé, distinct du précédent |
| D56 | README d'un profil | Dérivé, donc réécrit par un export qui change le profil ; ce qui y a été ajouté est annoncé avant, à l'ouverture et à l'export. Écarté : fusionner les ajouts | Rien n'est perdu sans que l'utilisateur l'ait accepté |
| D57 | Choix du fond de carte | Dans la liste des couches, à droite. Le profil éteint `ui.showBaseLayerControls` et déclare la section `basemap`, comme les profils de GeoLeaf. Un profil ouvert garde ses réglages | GeoLeaf n'ajoute pas ce choix à une liste de sections qui ne le nomme pas |
| D58 | Menu de la carte | Le plugin crée le menu que GeoLeaf compose seul, puis les formulaires le modifient, les fonctions choisies par leur nom ; un bouton le retire. Écarté : un éditeur par glisser-déposer comme dans le studio, à voir plus tard | Sans fichier, GeoLeaf compose déjà un menu juste : seul l'utilisateur qui le veut en crée un |
| D59 | Couches temporelles | Champ de date, début et fin, période fixe ; le reste est une perte annoncée. Seuls les champs de type date sont repris. Écarté : calculer les durées et les expressions à l'export | Ces trois formes ont leur équivalent exact dans GeoLeaf ; une date écrite en texte se lit autrement dans QGIS et dans la frise |
