# Changelog

## [1.0.0](https://github.com/abidichrak/python-release/compare/ingestion-v0.1.0...ingestion-v1.0.0) (2026-12-20)


### ⚠ BREAKING CHANGES

* **ingestion:** the fixtures directory is now overridden with INGESTION_FIXTURES_DIR; FIXTURES_DIR is no longer read.

### Features

* **ingestion:** rename FIXTURES_DIR environment variable to INGESTION_FIXTURES_DIR ([#20](https://github.com/abidichrak/python-release/issues/20)) ([afeb8dd](https://github.com/abidichrak/python-release/commit/afeb8dd07d7318a7da92efb7e9bcc78bf6fce51d))

## 0.1.0 (2026-12-20)


### Features

* **ingestion:** add --fixtures-dir CLI option ([#13](https://github.com/abidichrak/python-release/issues/13)) ([49a639b](https://github.com/abidichrak/python-release/commit/49a639b296b9fe2da55e683cf08dc8b090df1e27))


### Bug Fixes

* **ingestion:** report empty fixture files as invalid ([cf8d2c0](https://github.com/abidichrak/python-release/commit/cf8d2c01fbf9ffd19237a9258aa18824bb85ae2c))
