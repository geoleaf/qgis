---
paths:
  - "**/*.py"
---

# Code Python — propreté et sécurité

**(ruff)**, **(mypy)** et **(test)** marquent ce qu'un outil vérifie. Une exception porte sa raison sur place
(`# noqa: <code>  <raison>`).

- **Nommage** **(ruff N)** : `snake_case`, `PascalCase` pour les classes, `UPPER_SNAKE_CASE` pour les
  constantes ; booléens en `is_`, `has_`, `can_`. Seuls les noms imposés par QGIS et Qt s'en écartent.
- **Langue** : code, commentaires et docstrings en anglais. Un commentaire dit pourquoi, pas quoi.
- **Typage** **(mypy strict, ruff ANN)** : annotations partout ; `Any` réservé à ce que QGIS ne type pas et
  au JSON ; `dataclass(frozen=True)` pour une structure.
- **Fonctions** **(ruff PLR, C90)** : trois paramètres visés, quatre au plus, sinon une `dataclass` ;
  complexité 10 ; retour anticipé.
- **Erreurs** : une exception typée par cause que l'utilisateur doit comprendre ; jamais d'`except` nu ni
  d'`except Exception` qui avale. Une erreur ne laisse rien à moitié écrit.
- **Fichiers** **(ruff PTH)** : `pathlib`, `encoding="utf-8"`, `newline="\n"` à l'écriture.
- **Sécurité** **(ruff S, bandit, detect-secrets)** : ni `eval`, ni `exec`, ni `pickle`, ni `shell=True` ;
  tout fichier lu (profil, archive, style) est hostile jusqu'à validation ; aucun chemin hors de son dossier.
- **En-tête** **(test)** : `# SPDX-License-Identifier: GPL-2.0-or-later` en première ligne.
- **Tests** : un comportement par test, nommé par une phrase ; un cas hostile pour toute lecture de donnée
  externe ; aucun saut sans raison écrite.
