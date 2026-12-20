# Versions et releases

Ce dépôt contient deux composants indépendants, `ingestion` et `filtrage`, qui forment ensemble la **pipeline**. Les versions et les releases sont gérées automatiquement à partir des messages de commit (Conventional Commits), avec Commitlint, Semantic Versioning et Google Release Please.

## Deux niveaux de version

| Élément   | Fichier de version      | Changelog                | Tag Git              |
|-----------|-------------------------|--------------------------|----------------------|
| ingestion | `ingestion/version.txt` | `ingestion/CHANGELOG.md` | `ingestion-vX.Y.Z`   |
| filtrage  | `filtrage/version.txt`  | `filtrage/CHANGELOG.md`  | `filtrage-vX.Y.Z`    |
| pipeline  | `version.txt`           | `CHANGELOG.md`           | `pipeline-vX.Y.Z`    |

- La version d'un composant évolue uniquement quand ce composant est publié. Release Please met aussi à jour `pyproject.toml` et `__version__`.
- La version de la pipeline évolue uniquement lors d'une release, et prend l'incrément le plus fort parmi les composants publiés. Exemple : si un composant passe en majeure, la pipeline passe aussi en majeure.
- La source de vérité est [.release-please-manifest.json](../.release-please-manifest.json) : il contient les dernières versions publiées.

## Convention des commits

```
<type>(<scope>)[!]: <description>
```

| Élément | Valeurs acceptées |
|---|---|
| type  | `feat`, `fix`, `perf`, `revert`, `deps`, `docs`, `style`, `refactor`, `test`, `build`, `ci`, `chore` |
| scope | `ingestion`, `filtrage`, `pipeline`, `release`, `ci`, `deps` (facultatif) |

Effet de chaque commit sur la version :

| Commit | Incrément |
|---|---|
| `fix`, `perf`, `revert`, `deps` | PATCH |
| `feat` | MINOR |
| `!` après le type/scope, ou pied de page `BREAKING CHANGE:` | MAJOR |
| `docs`, `chore`, `test`, `ci`, `refactor`, `style`, `build` | aucun |

Le composant concerné par un commit est déterminé par **les fichiers modifiés** (`ingestion/…`, `filtrage/…`). Le scope sert à la lisibilité et au contrôle de la convention.

Le contrôle est fait par [commitlint.config.mjs](../commitlint.config.mjs) :

- **en CI** : le workflow `commitlint` vérifie chaque commit de la PR et le titre de la PR (qui devient le message du commit en cas de squash) ;
- **en local** (facultatif) : `npm ci && pip install pre-commit && pre-commit install`.

## Flux de travail

```
feature/* ──PR──► develop ──(workflow release-branch)──► release-X.Y.Z ──PR──► main
                     │                                        ▲                    │
             tags dev/<composant>/X.Y.Z-N          PR release-please       tags, GitHub Releases,
                                                (versions + changelogs)    images Docker
                     ◄──────────────────── PR de back-merge main → develop ◄──────┘
```

| Workflow | Déclencheur | Rôle |
|---|---|---|
| [commitlint](../.github/workflows/commitlint.yml) | PR ouverte ou mise à jour | bloque les commits non conformes |
| [ci](../.github/workflows/ci.yml) | PR, push develop/main | teste les composants modifiés, l'outillage, et contrôle les promotions vers main |
| [dev-version](../.github/workflows/dev-version.yml) | PR mergée dans develop | versions de développement des composants modifiés |
| [release-branch](../.github/workflows/release-branch.yml) | manuel, depuis develop | calcule les versions et crée `release-X.Y.Z` |
| [publish](../.github/workflows/publish.yml) | push sur main (promotion) | tags, GitHub Releases, images Docker, back-merge |

Les calculs de version sont faits par [tools/release/versioning.py](../tools/release/versioning.py), testé dans `tools/release/tests`.

### 1. Versions de développement (develop)

Quand une PR est mergée dans develop, chaque composant modifié par cette PR reçoit la version `X.Y.Z-N` :

- `X.Y.Z` est sa dernière version publiée ;
- `N` est le numéro du build de développement sur cette base.

Cette version est enregistrée par un tag annoté `dev/<composant>/X.Y.Z-N`. Le tag contient le numéro de PR, le type de changement calculé (`major`, `minor`, `patch` ou `none`) et la liste des commits. Les composants non modifiés ne reçoivent pas de tag.

| Événement | ingestion | filtrage |
|---|---|---|
| état initial | 0.0.0 | 0.0.0 |
| PR `feat(ingestion): add JSON ingestion` | `0.0.0-1` | 0.0.0 |
| 2e PR sur ingestion | `0.0.0-2` | 0.0.0 |
| release d'ingestion en 1.0.0, puis nouvelle PR | `1.0.0-1` | 0.0.0 |

Des tags plutôt que des fichiers : ainsi aucun commit automatique n'est fait sur develop. Cela évite les conflits avec les fichiers de version gérés par Release Please, et le contrôle des commits n'a pas à être contourné.

### 2. Préparer une release

Dans **Actions → release-branch → Run workflow**, choisir la branche `develop` et les composants à publier : `all`, `ingestion` ou `ingestion,filtrage`. Le workflow effectue les étapes suivantes :

1. Il vérifie que develop contient bien la dernière release de main.
2. Il analyse, composant par composant, les commits de develop postérieurs à la dernière release du composant (tag `<composant>-vX.Y.Z`), et calcule les nouvelles versions SemVer. Un changement promu sur main lors de la release sélective d'un autre composant reste ainsi en attente jusqu'à la prochaine release de son composant.
3. Il calcule la version de la pipeline, qui prend l'incrément le plus fort parmi les composants.
4. Il crée la branche `release-<version pipeline>` avec deux fichiers :
   - `release/plan.json` : les métadonnées et les versions calculées ;
   - `release/release-please-config.json` : la configuration Release Please limitée aux composants publiés, avec leur version imposée (`release-as`).
5. Il lance Release Please, qui ouvre une PR vers cette branche. Cette PR contient les fichiers de version, les changelogs et le manifeste mis à jour.
6. Il ouvre la PR de promotion `release-X.Y.Z → main`.

Un composant qui n'est pas sélectionné, ou qui n'a pas de commit publiable, **conserve sa version** : il n'apparaît pas dans la configuration Release Please de cette release.

Exemple tiré de l'énoncé :

| Élément | Avant | Commit | Après |
|---|---|---|---|
| pipeline  | 1.0.1 | | **2.0.0** |
| ingestion | 0.0.0 | `feat(ingestion)!: redesign Kafka message contract` | **1.0.0** |
| filtrage  | 0.4.2 | (aucun commit publiable) | 0.4.2 |

### 3. Publier

1. Relire et merger la PR Release Please dans `release-X.Y.Z`.
2. Merger la PR de promotion dans main, **avec un merge commit**. Le contrôle `promotion-guard` refuse la promotion dans deux cas :
   - la PR ne vient pas d'une branche `release-X.Y.Z` ;
   - les versions du manifeste ne correspondent pas au plan (la PR Release Please n'a pas encore été mergée).
3. Le workflow `publish` crée alors les tags et les GitHub Releases. Il pousse aussi sur GHCR les images Docker des composants publiés : `ghcr.io/<owner>/<composant>:X.Y.Z` et `:latest`.
4. Il ouvre enfin la PR de back-merge `main → develop`. Elle est à merger avec un **merge commit**.

Le résumé du plan (dans le run du workflow et dans la PR de promotion) liste aussi les **points à vérifier**. Il signale notamment les PR de fonctionnalité mergées par merge commit : leurs entrées peuvent apparaître en double dans les changelogs générés, à corriger dans la PR Release Please avant de la merger.

## Configuration du dépôt GitHub (à faire une fois)

1. **Branches :** créer `develop` à partir de `main`. Définir `develop` comme branche par défaut.
2. **Secret `RELEASE_TOKEN` :** un fine-grained PAT ou un token de GitHub App, limité à ce dépôt, avec les droits *Contents* et *Pull requests* en écriture. Sans ce secret, le `GITHUB_TOKEN` est utilisé, mais les PR qu'il crée (PR Release Please, promotion, back-merge) ne déclenchent pas la CI. Les contrôles requis restent alors en attente : il faut fermer puis rouvrir chaque PR pour les lancer.
3. **Settings → Actions → General :** cocher *Allow GitHub Actions to create and approve pull requests*.
4. **Rulesets** sur `develop` et `main` :
   - *Require a pull request before merging* ;
   - *Require status checks to pass* avec `commitlint` et `ci-ok` ;
   - sur `main` : méthode de merge autorisée = *merge commit* uniquement. Les tags créés par Release Please doivent rester des ancêtres de main puis de develop.
5. **Merge des PR dans develop :**
   - PR de fonctionnalité : **squash** uniquement. Le titre de la PR (contrôlé par commitlint) devient l'unique commit. Avec un merge commit, Release Please compte le changement deux fois : via le titre de la PR et via chaque commit de la PR.
   - PR de back-merge `main → develop` : **merge commit** uniquement, pour que les tags de release restent des ancêtres de develop.

   GitHub ne permet pas d'imposer une méthode de merge selon la branche source, donc `develop` accepte les deux. Pour l'imposer strictement, on peut passer `develop` en squash seul et faire pousser le back-merge directement par le workflow `publish`. Cela exige toutefois d'autoriser GitHub Actions à contourner la protection de `develop`.

## Limites connues

- Le fichier `CHANGELOG.md` d'un nouveau composant doit être **vide** (ou absent) avant sa première release. Un titre `# Changelog` déjà présent serait rétrogradé par Release Please en `## Changelog` sous la nouvelle entrée.
- Les correctifs urgents directement sur main (hotfix) ne sont pas couverts. Ils passent par develop puis une release de patch.
- Release Please marque l'option `release-as` comme dépréciée, mais elle reste supportée. Elle n'est utilisée que dans la configuration générée pour une release (`release/`). La configuration de base n'est jamais modifiée.
