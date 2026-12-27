# Correctifs de la recette finale

Un écart = une tâche = un test qui échoue avant et passe après. Ordre : P1, P2, P3.

- [x] **A1 (P1)** Un export peut supprimer les données d'une couche non cochée. `sources_in` ne regarde que les couches cochées. Une couche du projet non cochée, dont le fichier est cité par l'ancien profil, est remplacée avec lui. Preuve : Reproduit sur `output/folder.py`, filtre lu dans `ui/studio.py`.
- [x] **A2 (P1)** Des mots de passe d'adresse passent sans refus. Les noms `user`, `login`, `pass`, `pw`, `cle` ne sont pas reconnus, ni une clé de 32 caractères dans le chemin. L'adresse sortirait dans un profil public. Preuve : Reproduit sur `profile/url_policy.py`.
- [x] **A3 (P2)** Le compte rendu d'export n'a pas d'ascenseur. La fenêtre impose jusqu'à 1 856 px de haut sur un écran de 1 152, sa dernière ligne est coupée, et un chemin long l'élargit. Preuve : Captures 006, 011, 033, 036.
- [x] **A4 (P2)** Renommer un profil déjà écrit en crée un second. L'identifiant suit le nom : l'export suivant part dans un autre dossier, sur le disque comme sur un serveur, sans le dire. Preuve : `preuves.json`, « FlatGeobuf et titre ».
- [x] **A5 (P2)** Une clé de serveur d'un autre type passe pour un premier contact. Si le serveur connu ne présente qu'une clé d'un type nouveau, le plugin propose de l'accepter au lieu de bloquer. Preuve : Reproduit sur `output/sftp.py`.
- [x] **A6 (P2)** Les données d'un profil ouvert sortent sans contrôle. Un chemin du poste ou un mot de passe dans un fichier de données déjà présent ne donne aucun avertissement. Preuve : Reproduit sur `output/source.py`.
- [x] **A7 (P2)** Le plafond d'entrées d'une archive se contourne. Un long commentaire cache le repère zip64 : 2 Go de mémoire et 12 s avant le refus. Preuve : Reproduit.
- [x] **A8 (P2)** Un WFS qui ne donne pas son compte fait échouer la coche. `numberMatched: "unknown"`, permis par WFS 2.0, lève une erreur au lieu de copier les données. Preuve : Reproduit sur `reader/probe.py`.
- [x] **A9 (P3)** Un nom de couche s'interprète dans une infobulle. L'infobulle « Annuler » montre le nom d'une couche sans l'échapper. Preuve : Lu dans `ui/dock.py`.
- [x] **A10 (P3)** Un fichier de l'utilisateur est réécrit sans être nommé. Un README complété à la main est remplacé en silence ; la liste des serveurs s'efface si son fichier est illisible. Preuve : Reproduit.
- [x] **A11 (P3)** Un chemin du poste après « = » n'est pas vu. `chemin=/home/…` ne donne ni erreur ni avertissement. Preuve : Reproduit sur `profile/advice.py`.
- [x] **A12 (P3)** Deux erreurs ne sont pas traduites. Archive abîmée et dossier sans droit de lecture donnent un texte technique. Preuve : Reproduit.
- [x] **A13 (P3)** Textes et accessibilité à finir. Trois listes sans nom pour un lecteur d'écran ; note de l'onglet Modules au milieu ; « Oui » près d'une case décochée ; noms internes de QGIS dans les pertes ; « Kio » en anglais ; espace manquante avant « : ». Preuve : Captures 011, 015, 022, 031, 041.

## Second tour : constats de la contre-recette (0.9.1), repris dans la 0.9.2

- [x] **C1 (P2)** Une note du README se perdait si le profil était ouvert avant l'export : elle est dite à l'ouverture et à l'export.
- [x] **C2 (P2)** Un profil nommé après la coche gardait « ma_carte » : l'identifiant suit le nom jusqu'à la première sortie.
- [x] **C3 (P2)** Un mot de passe dans un lien HTML ou entre parenthèses sortait : les adresses sont cherchées dans tout le texte.
- [x] **C4 (P3)** A5 n'était pas un défaut : OpenSSH refuse déjà une clé d'une autre sorte. Correctif retiré, il refusait à tort des serveurs neufs.
- [x] **C5 (P3)** Archive lue sous la forme `/vsizip/{…}` : reconnue.
- [x] **C6 (P3)** `cle`, `pw`, `pin` ne bloquent que si leur valeur a l'allure d'une clé ; `psw`, `x_pass`, `userpass`, `;pass=` bloquent.
- [x] **C7 (P3)** Une case oui/non dit « Oui » ou « Non » selon son état ; l'aide de `id` est à jour.
- [x] **C8 (P3)** Chemins après « = » ou « : » vus pour tous les dossiers usuels.
- [x] **C9 (P3)** Un identifiant refusé est remplacé par celui en vigueur, et le refus est dit.
- [x] **C10 (P3)** Une liste de serveurs mal formée ne lève plus d'erreur ; un dossier fermé n'est plus dit étranger.

## Troisième tour : constats de la seconde contre-recette (0.9.2), repris dans la 0.9.3

- [x] **C11 (P2)** Une clé `token=` ou `apikey=` dans un lien ou au milieu d'un texte sortait sans avis : elle est signalée comme l'adresse seule.
- [x] **C12 (P3)** Un profil jamais vu sur ce poste perdait la note de son README : il est comparé à celui que le plugin écrirait.
- [x] **C13 (P3)** Un projet enregistré après son premier export oubliait ses profils : ils lui sont rattachés à l'enregistrement.
- [x] **C14 (P3)** Adresses légitimes bloquées : seul un nom de secret entier bloque, un nom qui finit ainsi (`old_pass`) est signalé. `pass=` seul bloque toujours, c'est voulu.
- [x] **C15 (P3)** `a.b=/home/…` est vu de nouveau ; un chemin après `#` dans une adresse ne bloque plus.
- Sans suite (préférence) : après « Enregistrer sous », un profil jamais nommé suit le nouveau nom.

## Quatrième tour : constats de la troisième passe (0.9.3), repris dans la 0.9.4

- [x] **C16 (P3)** « Enregistrer sous » après un export rattachait les profils au nouveau projet : seul un projet encore sans nom les adopte.
- [x] **C17 (P3)** Un README gardé était dit remplacé, puis sa note partait sans avis à l'export suivant : l'annonce est juste, et la note reste signalée.

## Cinquième tour : constat de la vérification finale (0.9.4), repris dans la 0.9.5

- [x] **C18 (P3)** Le même message faux restait pour un profil réexporté ailleurs qu'à son origine : les deux README sont comparés.

## Sixième tour : remarque de Mattieu, reprise dans la 0.9.6

- [x] **A16 (P2)** Le fond de carte se choisit dans la liste des couches, à droite, et non par des boutons sur la carte.
- [x] **C19 (P2)** Un groupe nommé « POI », « Route » ou « Basemap » prenait un nom réservé par GeoLeaf : ses couches manquaient à la liste.
