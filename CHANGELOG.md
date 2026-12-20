# Changelog

## [1.0.1](https://github.com/abidichrak/python-release/compare/pipeline-v1.0.0...pipeline-v1.0.1) (2026-12-20)


### Bug Fixes

* **release:** plan each component from its last release tag ([#25](https://github.com/abidichrak/python-release/issues/25)) ([a334136](https://github.com/abidichrak/python-release/commit/a33413620a8061427550c0df2f9eb25cc521ee06))

## [1.0.0](https://github.com/abidichrak/python-release/compare/pipeline-v0.1.0...pipeline-v1.0.0) (2026-12-20)


### ⚠ BREAKING CHANGES

* **ingestion:** the fixtures directory is now overridden with INGESTION_FIXTURES_DIR; FIXTURES_DIR is no longer read.

### Features

* **ingestion:** rename FIXTURES_DIR environment variable to INGESTION_FIXTURES_DIR ([#20](https://github.com/abidichrak/python-release/issues/20)) ([afeb8dd](https://github.com/abidichrak/python-release/commit/afeb8dd07d7318a7da92efb7e9bcc78bf6fce51d))


### Bug Fixes

* **filtrage:** reject blank required fields ([#21](https://github.com/abidichrak/python-release/issues/21)) ([c328b52](https://github.com/abidichrak/python-release/commit/c328b52b9bb827d22a9d7bed5f79bd340146e7fc))

## 0.1.0 (2026-12-20)


### Features

* **filtrage:** add contains filter operator ([#15](https://github.com/abidichrak/python-release/issues/15)) ([365b6c2](https://github.com/abidichrak/python-release/commit/365b6c2f408137cdfc2549cc2de459d626fac4c3))
* **ingestion:** add --fixtures-dir CLI option ([#13](https://github.com/abidichrak/python-release/issues/13)) ([49a639b](https://github.com/abidichrak/python-release/commit/49a639b296b9fe2da55e683cf08dc8b090df1e27))


### Bug Fixes

* **ingestion:** report empty fixture files as invalid ([cf8d2c0](https://github.com/abidichrak/python-release/commit/cf8d2c01fbf9ffd19237a9258aa18824bb85ae2c))
