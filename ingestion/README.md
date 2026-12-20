# ingestion

Lit les fichiers JSON (fixtures) d'un dossier et publie chaque objet comme un message dans un topic Kafka.

- Un fichier peut contenir **un objet** ou **une liste d'objets** : chaque objet devient un message.
- La clé Kafka est la valeur de `key_field` (ex. `order_id`), ce qui garantit l'ordre par clé.
- Chaque message porte un header `source_file` avec le nom du fichier d'origine.
- Un fichier invalide est ignoré et signalé ; une erreur Kafka arrête le traitement.
- Avec `processed_directory`, les fichiers publiés sont déplacés pour ne pas être republiés.

## Structure

```
ingestion/
├── config/settings.toml     # configuration
├── fixtures/                # fichiers JSON à publier
├── src/ingestion/
│   ├── config.py            # lecture TOML + surcharges d'environnement
│   ├── reader.py            # lecture et validation des fixtures
│   ├── publisher.py         # KafkaPublisher / LoggingPublisher (dry-run)
│   ├── app.py               # orchestration
│   └── __main__.py          # CLI
└── tests/
```

## Installation et exécution

Depuis le dossier `ingestion/` :

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS : source .venv/bin/activate
pip install -e ".[dev]"

ingestion --dry-run             # affiche les messages sans Kafka
ingestion                       # publie dans Kafka
ingestion --config autre.toml   # autre fichier de configuration
ingestion --fixtures-dir data/  # autre dossier de fixtures
pytest                          # tests (sans Kafka)
```

Code de sortie : `0` succès, `1` erreur bloquante (Kafka…), `2` au moins une fixture invalide.

## Configuration

Fichier `config/settings.toml`. Variables d'environnement prioritaires :

| Variable                  | Rôle                               |
|---------------------------|------------------------------------|
| `INGESTION_CONFIG`        | chemin du fichier de configuration |
| `KAFKA_BOOTSTRAP_SERVERS` | brokers, séparés par des virgules  |
| `KAFKA_TOPIC`             | topic cible                        |
| `FIXTURES_DIR`            | dossier des fixtures               |
| `LOG_LEVEL`               | `DEBUG`, `INFO`, …                 |

## Docker

```bash
docker build -t ingestion .
docker run --rm -e KAFKA_BOOTSTRAP_SERVERS=kafka:29092 \
  -v "$PWD/fixtures:/app/fixtures:ro" ingestion
```
