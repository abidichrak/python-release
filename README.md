# Pipeline Kafka : ingestion → filtrage

Deux applications Python indépendantes, sans base de données :

| Application                  | Rôle                                                                 |
|------------------------------|----------------------------------------------------------------------|
| [ingestion](ingestion/)      | lit les fixtures JSON d'un dossier et les publie dans le topic Kafka |
| [filtrage](filtrage/)        | consomme le topic, filtre les messages, écrit les résultats en JSONL |

```
fixtures/*.json ──► ingestion ──► Kafka (topic "orders") ──► filtrage ──► output/accepted.jsonl
                                                                      └──► output/rejected.jsonl
```

Chaque application possède son propre `pyproject.toml` (dépendances), son `config/settings.toml`, ses tests, son `Dockerfile` et son README. Elles ne partagent aucun code : seul le format des messages (JSON) et le nom du topic les relient.

## Versions et releases

Chaque composant a sa propre version SemVer, son changelog et son cycle de release ; la pipeline a sa version globale. Tout est piloté par les messages de commit ([Conventional Commits](https://www.conventionalcommits.org/), contrôlés par commitlint) et Google Release Please : voir [docs/RELEASE.md](docs/RELEASE.md).

```
feat(ingestion): add JSON fixture ingestion
fix(filtrage): handle invalid JSON files
feat(ingestion)!: change Kafka message format
```

## Démarrage rapide (Docker)

```bash
docker compose up --build
```

Les résultats du filtrage apparaissent dans `filtrage/output/`.

## Démarrage en local

```bash
docker compose up -d kafka kafka-init            # Kafka sur localhost:9092

cd filtrage  && pip install -e ".[dev]" && filtrage      # terminal 1
cd ingestion && pip install -e ".[dev]" && ingestion     # terminal 2
```

Utiliser un environnement virtuel par application (voir le README de chacune).
