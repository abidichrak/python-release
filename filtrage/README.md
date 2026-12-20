# filtrage

Consomme les messages d'un topic Kafka, applique des règles de filtrage configurables et écrit le résultat dans des fichiers JSON Lines (aucune base de données) :

- `output/accepted.jsonl` : messages valides (éventuellement réduits aux champs `keep_fields`) ;
- `output/rejected.jsonl` : messages rejetés, avec les raisons et leur position Kafka (topic, partition, offset).

Traitements appliqués à chaque message, dans l'ordre :

1. décodage JSON (un objet est attendu) ;
2. vérification des champs obligatoires (`required_fields`, notation pointée possible : `customer.id`) ;
3. règles `field / op / value` (`eq`, `ne`, `gt`, `gte`, `lt`, `lte`, `in`, `not_in`, `contains`) ;
4. déduplication en mémoire sur un champ (`deduplicate_on`, cache LRU borné) ;
5. projection des champs conservés (`keep_fields`).

Les offsets sont validés après l'écriture de chaque lot sur disque : un message n'est jamais perdu, mais il peut être relu après un arrêt brutal.

## Structure

```
filtrage/
├── config/settings.toml     # configuration et règles de filtrage
├── src/filtrage/
│   ├── config.py            # lecture TOML + surcharges d'environnement
│   ├── filters.py           # règles, déduplication, projection
│   ├── consumer.py          # source Kafka
│   ├── sink.py              # écriture JSONL
│   ├── app.py               # traitement des messages + boucle de consommation
│   └── __main__.py          # CLI, arrêt propre (Ctrl+C / SIGTERM)
└── tests/
```

## Installation et exécution

Depuis le dossier `filtrage/` :

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS : source .venv/bin/activate
pip install -e ".[dev]"

filtrage                        # tourne en continu (Ctrl+C pour arrêter)
filtrage --idle-timeout 10      # s'arrête après 10 s sans message
filtrage --config autre.toml
pytest                          # tests (sans Kafka)
```

## Configuration

Fichier `config/settings.toml`. Variables d'environnement prioritaires :

| Variable                  | Rôle                               |
|---------------------------|------------------------------------|
| `FILTRAGE_CONFIG`         | chemin du fichier de configuration |
| `KAFKA_BOOTSTRAP_SERVERS` | brokers, séparés par des virgules  |
| `KAFKA_TOPIC`             | topic consommé                     |
| `KAFKA_GROUP_ID`          | groupe de consommateurs            |
| `OUTPUT_DIR`              | dossier des fichiers de sortie     |
| `LOG_LEVEL`               | `DEBUG`, `INFO`, …                 |

Exemple de règle supplémentaire :

```toml
[[filters.rules]]
field = "customer.country"
op = "not_in"
value = ["XX"]
```

## Docker

```bash
docker build -t filtrage .
docker run --rm -e KAFKA_BOOTSTRAP_SERVERS=kafka:29092 \
  -v "$PWD/output:/app/output" filtrage
```
