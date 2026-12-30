# Guide de GeoLeaf Studio pour QGIS

[English version](guide.en.md)

GeoLeaf Studio transforme un projet QGIS en **profil GeoLeaf** : un dossier de fichiers qu'une page GeoLeaf-JS
lit pour afficher la carte. Rien n'est à programmer, et votre projet QGIS n'est jamais modifié.

- [Installer](#installer)
- [Votre premier profil](#votre-premier-profil)
- [Choisir ce qui sort d'une couche](#choisir-ce-qui-sort-dune-couche)
- [Régler la carte](#régler-la-carte)
- [Voir avant d'exporter](#voir-avant-dexporter)
- [Mettre un profil à jour](#mettre-un-profil-à-jour)
- [Envoyer sur un serveur](#envoyer-sur-un-serveur)
- [Limites](#limites)
- [En cas de souci](#en-cas-de-souci)

## Installer

Il faut QGIS 4.

1. Menu **Extensions > Installer/Gérer les extensions**, onglet **Installer depuis un ZIP**.
2. Choisir `geoleaf_studio-<version>.zip`, puis **Installer le plugin**.
3. Ouvrir la fenêtre par le menu **Internet > GeoLeaf Studio**. Elle s'ancre où vous voulez.

## Votre premier profil

1. Ouvrir votre projet QGIS. Le nom, la langue, l'emprise de départ, les groupes, les thèmes de carte et les
   crédits en sont tirés ; ils suivent le projet tant que vous ne les changez pas.
2. Onglet **Couches** : cocher les couches à publier, une par une ou par groupe.
3. Onglet **Export** : choisir un dossier, puis **Exporter le profil**.

Le profil est un sous-dossier au nom de l'identifiant du profil. Déposez-le dans le dossier `profiles/` de votre
site GeoLeaf ; le `README.md` qu'il contient dit comment le déclarer et quels greffons installer.

L'identifiant suit le nom tant que le profil n'est pas sorti. Après un export, il ne change plus que par son propre
champ, dans l'onglet **Projet** : un autre identifiant crée une nouvelle carte à côté de l'ancienne.

Le compte rendu liste ce qui n'a pas pu être repris, couche par couche et style par style.

## Choisir ce qui sort d'une couche

![L'onglet Couches, avec une couche sélectionnée](images/couches.png)

- **Styles.** Déplier une couche montre ses styles nommés. Chaque style coché devient un choix du visiteur ;
  **Choisir comme style par défaut** désigne celui du départ.
- **Attributs.** Seuls les attributs cochés sortent. Un attribut décoché n'est écrit nulle part. Celui dont un
  style ou les dates ont besoin reste coché.
- **Décimales des coordonnées.** Cinq décimales donnent environ un mètre. Moins de décimales allègent le fichier.
- **Sort en.** GeoJSON se lit partout. FlatGeobuf est plus léger ; le site doit alors avoir le greffon
  `flatgeobuf`.
- **Données en ligne.** Une couche XYZ, WMS ou WMTS sort par son adresse. Une couche WFS, OGC API ou GeoJSON en
  ligne est lue à son service si celui-ci l'accepte, copiée sinon ; la raison est affichée.
- **Dates.** Une couche dont l'onglet **Temporel** de QGIS est actif joue sur la frise de la carte, avec le greffon
  `timeline` : un champ de date, un début et une fin, ou une période fixe. Le champ doit être de type date. Les
  autres modes (durée, expression) sont annoncés comme non repris, et la couche se voit à toutes les dates.
- **Non repris.** Ce que GeoLeaf ne sait pas dessiner est écrit ici **avant** l'export.

Un marqueur qui n'est pas un disque sort en icône si un seul style de la couche est coché.

## Régler la carte

Les onglets **Projet**, **Carte** et **Modules**, et **Réglages de la couche** dans l'onglet Couches, donnent
accès à tous les réglages de GeoLeaf.

- Une case décochée : le réglage garde la valeur par défaut, montrée en gris. La cocher le rend modifiable.
- **Chercher un réglage** filtre par nom. **Modifiés**, **Avancés** et **Dépréciés** affinent la liste.
- Le point d'interrogation dit à quoi sert un réglage.
- **Annuler** et **Rétablir** valent pour chaque geste.
- Un module marqué « greffon GeoLeaf » demande un paquet de plus sur le site.

**Menu de la carte.** Onglet **Carte**, choisir **Menu**, puis **Créer le menu** : il part de celui que GeoLeaf
compose seul. `tabs` porte les onglets, `main` les fonctions toujours visibles, `bottom` le volet du bas et `settings`
les réglages ; chaque fonction se choisit par son nom. Placer une fonction ne l'allume pas : son module le fait.
**Revenir au menu de GeoLeaf** retire ce réglage.

Vos choix sont gardés avec le projet QGIS : enregistrez-le.

L'onglet **Validation** vérifie le profil. Une erreur bloque l'export, un avertissement non.
**Aller au réglage** mène à l'endroit à corriger.

## Voir avant d'exporter

**Aperçu** ouvre la carte dans votre navigateur, avec le vrai GeoLeaf. Il suit vos réglages.

La première fois, GeoLeaf est téléchargé depuis le registre public npm (environ 12 Mo) après votre accord, puis
gardé sur ce poste. L'aperçu n'est servi qu'à votre ordinateur, et s'arrête avec **Profil > Fermer l'aperçu**.

## Mettre un profil à jour

- **Exporter au même endroit** remplace le profil, après votre accord, en une seule fois. Les fichiers que vous
  y aviez ajoutés sont gardés.
- **Profil > Ouvrir un dossier…** ou **Ouvrir une archive zip…** reprend un profil existant, d'où qu'il vienne.
  Rien n'y change tant que vous ne dites pas, dans l'onglet **Couches**, ce que chaque couche prend dans QGIS.
- Si le profil a été modifié ailleurs, par exemple dans le studio de GeoLeaf-JS, la fenêtre dit ce qui est gardé,
  ce qui sera remplacé et ce que vous avez changé des deux côtés.

## Envoyer sur un serveur

L'envoi se fait par **SFTP**, avec l'OpenSSH de votre système.

1. Onglet **Export**, **Sous forme de** : **Serveur (SFTP)**.
2. **Serveurs…**, puis **Ajouter** :

   | Champ | Valeur |
   |---|---|
   | Hôte | Nom, adresse, ou alias de vos réglages SSH (`~/.ssh/config`) |
   | Port, Utilisateur | Laissés vides, vos réglages SSH décident |
   | Dossier des profils | Le dossier `profiles/` du site, par exemple `/var/www/carte/profiles` |
   | En passant par | Le serveur de rebond, s'il en faut un : `utilisateur@hôte:port` |
   | Clé privée | Seulement si votre clé habituelle ne convient pas |

3. **Tester**. La première fois, la clé du serveur s'affiche : comparez-la à celle que donne son administrateur.
4. **Exporter le profil**.

Derrière un VPN, connectez le VPN d'abord ; il n'y a rien d'autre à régler.

**Votre carte en ligne reste entière** si la connexion se coupe : le nouveau profil n'entre en service qu'une fois
tout arrivé. Renvoyez pour reprendre ; ce qui est déjà en place ne repart pas.

**Mots de passe.** Ils ne sont pas pris en charge. Utilisez une clé SSH ; si elle a une phrase secrète,
chargez-la dans l'agent SSH. Rien de secret n'est gardé par le plugin.

**Anciens fichiers.** Le plugin n'efface pas les anciennes données du serveur : un visiteur peut encore les lire.
Le compte rendu les nomme ; vous pouvez les supprimer plus tard.

## Limites

- GeoLeaf ne connaît pas tout le dessin de QGIS : cartes de chaleur, grappes, motifs, dégradés, effets et
  polices sont simplifiés ou laissés de côté. Chaque écart est annoncé.
- Les fichiers raster locaux ne sortent pas. Servez-les par WMS, WMTS ou en tuiles.
- Un thème de carte ne peut pas imposer son fond si ce n'est pas le premier.
- Une adresse qui contient un mot de passe ou une clé d'accès est refusée : elle serait lisible par tous.
  Une adresse qui nomme un compte, ou qui porte un long numéro, est seulement signalée : à vous de la vérifier.
- GeoLeaf ne charge pas un fichier FlatGeobuf de plus de 50 Mo.
- Tout ce qui sort est **public**. Relisez les attributs cochés avant d'envoyer.

## En cas de souci

| Message ou constat | Que faire |
|---|---|
| La case d'une couche est grise | La raison est en face de la couche et dans l'infobulle. |
| « Les erreurs bloquent l'export » | Onglet **Validation**, puis **Aller au réglage**. |
| « Réglage retiré par GeoLeaf 4 » | Rien d'obligatoire : il ne sort pas, la carte s'affiche. Panneau ouvert au départ : `ui.openPanel` dans l'onglet **Carte**. Bascule clair/sombre : module `theme-toggle`. |
| « Réglage que GeoLeaf 4 ne lit plus » | Rien d'obligatoire : il reste dans le profil, sans effet. |
| « Le serveur a refusé votre clé SSH » | Vérifier l'utilisateur ; charger la clé dans l'agent SSH. |
| « Le serveur ne présente plus la même clé » | Ne pas insister : appeler son administrateur. S'il confirme le changement, retirer l'ancienne ligne de `known_hosts` (dossier `.ssh`, ou `geoleaf_studio/servers` du profil QGIS). |
| « Le serveur a refusé l'écriture » | Vérifier le dossier et vos droits. |
| Une couche en ligne ne s'affiche pas sur le site | Son service refuse peut-être les autres sites (CORS) ; choisir une copie des données. |
| La carte en ligne n'a pas changé | Recharger la page sans le cache ; sinon, le serveur garde peut-être une ancienne copie. |

Signaler un défaut : <https://github.com/geoleaf/qgis/issues>.
