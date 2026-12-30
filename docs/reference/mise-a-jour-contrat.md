# Mettre à jour le contrat GeoLeaf

Le plugin embarque une copie du contrat de GeoLeaf-JS : schémas, descripteur des réglages, page de l'application
et styles témoins. `geoleaf_studio/contract/contract.json` dit de quel commit elle vient.

**Quand.** `make parity` rouge sans changement ici, ou une nouvelle version de GeoLeaf-JS à suivre.

## Étapes

1. Dans GeoLeaf-JS, le changement est **committé** : la copie lit un commit, jamais des fichiers en cours.
2. `make contract` copie le contrat. Le dernier commit par défaut ; `tools/sync_contract.py --source <dépôt>
   --ref <commit>` pour un autre.
3. Lire `git diff geoleaf_studio/contract/`. Une **clé nouvelle** du descripteur s'affiche sans code. Une **clé
   retirée** s'inscrit dans `profile/retired.py` : `REFUSED` si le schéma la refuse (elle ne sort plus, c'est dit),
   `IGNORED` si GeoLeaf ne la lit plus (elle reste, c'est dit). Sans cela, un ancien profil est bloqué sans recours.
4. Lire aussi ce qui a changé dans les règles, qui ne sont pas copiées mais portées en Python :

   ```bash
   git -C ../geoleaf-js diff <ancien commit>..HEAD -- packages/libs/profile-kit/src packages/libs/profile-bundle/src
   ```

   | Fichier de GeoLeaf-JS | Ici, dans `geoleaf_studio/profile/` |
   |---|---|
   | `checks.ts`, `validate.ts` | `checks.py`, `validate.py` |
   | `menu.ts` | `menu.py` ; une fonction nouvelle demande aussi son nom dans `ui/menu.py` (un test le dit) |
   | `source.ts` | `source.py` |
   | `compile.ts`, `profile-out.ts` | `compile.py`, `json_text.py` |
   | `open-draft.ts` | `open_draft.py` |
   | `export.ts`, `readme.ts` | `readme.py` |
   | `url-policy.ts` | `url_policy.py` |
   | `profile-tree.ts`, `paths.ts` | `paths.py` |
   | `profile-bundle/src/index.ts` | `bundle.py` |

5. `make engine` fige le moteur de l'aperçu. Une version absente de npm cède la place à la dernière publiée ; un
   greffon absent est nommé dans `ABSENT`, et l'aperçu le dit.
6. `make check`, `make parity` (zéro désaccord), `make test-qgis`, `make package`.
7. `CHANGELOG.md` si l'utilisateur y gagne quelque chose, puis un commit `chore(contrat): GeoLeaf-JS <version>`.

## Pièges

- Un réglage d'un type nouveau (`widget`) tombe sur l'éditeur JSON : utilisable, à améliorer ensuite.
- Un test de `tests/test_preview.py` échoue si la page charge un greffon qui n'est ni figé ni déclaré absent.
- Ne jamais corriger une copie à la main : le hook la refuse.

**Essayé** le 27/12/2026 en passant de 3.33.2 à 3.34.0 (couches datées, greffon `timeline`) : deux règles à porter,
un greffon absent de npm.

**Essayé** le 30/12/2026 en passant à 4.0.1 (nouvelle interface) : le fichier du menu, ses constats et le dossier de données
en `../` à porter ; les vingt et un paquets de l'aperçu sont sur npm.
