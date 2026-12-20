"""Tests de l'outil de versionnement, sur des dépôts git temporaires."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "release"))

import versioning as v  # noqa: E402

RELEASABLE = {"feat", "fix", "perf", "revert", "deps"}


# --- Règles Conventional Commits / SemVer --------------------------------------

@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("fix(ingestion): handle invalid JSON files", "patch"),
        ("feat(ingestion): add JSON fixture ingestion", "minor"),
        ("feat(ingestion)!: change Kafka message format", "major"),
        ("refactor(filtrage)!: drop legacy rules", "major"),
        ("fix(filtrage): x\n\nBREAKING CHANGE: new output format", "major"),
        ("perf(filtrage): faster dedup", "patch"),
        ("chore(ingestion): update dependencies", None),
        ("docs: typo", None),
        ("not conventional", None),
    ],
)
def test_commit_bump(message, expected):
    assert v.Commit("sha", message).bump(RELEASABLE) == expected


@pytest.mark.parametrize(
    ("version", "bump", "expected"),
    [("0.0.0", "patch", "0.0.1"), ("0.0.0", "minor", "0.1.0"), ("0.0.0", "major", "1.0.0"),
     ("1.0.1", "major", "2.0.0"), ("1.2.3", "minor", "1.3.0")],
)
def test_bump_version(version, bump, expected):
    assert v.bump_version(version, bump) == expected


def test_max_bump():
    assert v.max_bump([None, "patch", "major", "minor"]) == "major"
    assert v.max_bump([None, None]) is None


# --- Dépôt de test ------------------------------------------------------------------

class GitRepo:
    def __init__(self, path: Path, manifest: dict):
        self.path = path
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "test")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "commit.gpgsign", "false")
        shutil.copy(ROOT / v.CONFIG_FILE, path / v.CONFIG_FILE)
        self.write_manifest(manifest)
        self.commit("chore: initial commit")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")  # main publié
        self.git("switch", "-q", "-c", "develop")

    def git(self, *args, stdin=None) -> str:
        return subprocess.run(["git", *args], cwd=self.path, check=True, capture_output=True,
                              text=True, input=stdin).stdout.strip()

    def write_manifest(self, manifest: dict):
        (self.path / v.MANIFEST_FILE).write_text(json.dumps(manifest), encoding="utf-8")

    def commit(self, message: str, *files: str) -> str:
        for name in files:
            file = self.path / name
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("a", encoding="utf-8") as fh:
                fh.write("change\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-F", "-", stdin=message)
        return self.git("rev-parse", "HEAD")

    def merge_pr(self, branch: str, *commits: tuple[str, str]) -> tuple[str, str]:
        """Crée une PR depuis develop, la merge ; retourne (base, head) de la PR."""
        base = self.git("rev-parse", "develop")
        self.git("switch", "-q", "-c", branch, "develop")
        for message, file in commits:
            head = self.commit(message, file)
        self.git("switch", "-q", "develop")
        self.git("merge", "-q", "--no-ff", "-m", f"Merge {branch}", branch)
        return base, head

    @property
    def repo(self) -> v.Repo:
        return v.Repo(self.path)


@pytest.fixture
def git_repo(tmp_path):
    return GitRepo(tmp_path, {"ingestion": "0.0.0", "filtrage": "0.0.0", ".": "0.0.0"})


# --- Composants modifiés -----------------------------------------------------------

def test_changed_components(git_repo, capsys):
    base = git_repo.git("rev-parse", "HEAD")
    git_repo.commit("feat(filtrage): x", "filtrage/src/a.py")
    git_repo.commit("docs: readme", "README.md")
    assert git_repo.repo.changed_components(base, "HEAD") == ["filtrage"]

    assert v.main(["--repo", str(git_repo.path), "changed-components", "--base", "0" * 40]) == 0
    assert json.loads(capsys.readouterr().out) == ["ingestion", "filtrage"]


# --- Versions de développement (section 4) --------------------------------------------

def test_dev_versions_only_for_modified_component(git_repo):
    base, head = git_repo.merge_pr("pr-1", ("feat(ingestion): add JSON ingestion", "ingestion/a.py"))
    versions = v.dev_versions(git_repo.repo, base, head)
    assert [(x["component"], x["version"], x["change"]) for x in versions] == [("ingestion", "0.0.0-1", "minor")]
    v.tag_dev_versions(git_repo.repo, versions, "develop", pr="1")

    base, head = git_repo.merge_pr("pr-2", ("fix(ingestion): handle invalid JSON", "ingestion/b.py"))
    versions = v.dev_versions(git_repo.repo, base, head)
    assert [(x["component"], x["version"], x["change"]) for x in versions] == [("ingestion", "0.0.0-2", "patch")]
    v.tag_dev_versions(git_repo.repo, versions, "develop", pr="2")

    assert git_repo.git("tag", "--list", "dev/*").split() == ["dev/ingestion/0.0.0-1", "dev/ingestion/0.0.0-2"]
    assert "Type de changement : patch" in git_repo.git("tag", "-n9", "dev/ingestion/0.0.0-2")


def test_dev_version_restarts_after_release(git_repo):
    git_repo.git("tag", "dev/filtrage/0.0.0-7")
    # filtrage 0.3.0 publié sur main
    git_repo.git("switch", "-q", "main")
    git_repo.write_manifest({"ingestion": "0.0.0", "filtrage": "0.3.0", ".": "1.0.0"})
    git_repo.commit("chore(release): release filtrage 0.3.0")
    git_repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    git_repo.git("switch", "-q", "develop")

    base, head = git_repo.merge_pr("pr", ("fix(filtrage): x", "filtrage/a.py"))
    assert [x["version"] for x in v.dev_versions(git_repo.repo, base, head)] == ["0.3.0-1"]


# --- Plan de release (sections 5 et 6) --------------------------------------------------

def test_plan_release_breaking_change_example(tmp_path):
    """Exemple de l'énoncé : pipeline 1.0.1 -> 2.0.0, ingestion 0.0.0 -> 1.0.0, filtrage inchangé."""
    git_repo = GitRepo(tmp_path, {"ingestion": "0.0.0", "filtrage": "0.4.2", ".": "1.0.1"})
    git_repo.commit("feat(ingestion)!: redesign Kafka message contract", "ingestion/a.py")
    git_repo.commit("chore(filtrage): update dependencies", "filtrage/pyproject.toml")

    plan = v.plan_release(git_repo.repo, "origin/main", "HEAD", "all")

    assert plan["release_branch"] == "release-2.0.0"
    assert plan["pipeline"] == {"current": "1.0.1", "next": "2.0.0", "bump": "major"}
    assert plan["components"]["ingestion"]["next"] == "1.0.0"
    assert plan["components"]["ingestion"]["commits"] == ["feat(ingestion)!: redesign Kafka message contract"]
    assert plan["unchanged"] == {"filtrage": "0.4.2"}


def test_plan_release_pipeline_takes_highest_bump(git_repo):
    git_repo.commit("fix(ingestion): a", "ingestion/a.py")
    git_repo.commit("feat(filtrage): b", "filtrage/b.py")
    plan = v.plan_release(git_repo.repo, "origin/main", "HEAD", "all")
    assert {n: r["next"] for n, r in plan["components"].items()} == {"ingestion": "0.0.1", "filtrage": "0.1.0"}
    assert plan["pipeline"]["next"] == "0.1.0"
    assert plan["release_branch"] == "release-0.1.0"


def test_plan_release_for_a_single_component(git_repo):
    git_repo.commit("fix(ingestion): a", "ingestion/a.py")
    git_repo.commit("feat(filtrage): b", "filtrage/b.py")
    plan = v.plan_release(git_repo.repo, "origin/main", "HEAD", "ingestion")
    assert list(plan["components"]) == ["ingestion"]
    assert plan["unchanged"] == {"filtrage": "0.0.0"}
    assert plan["pipeline"]["next"] == "0.0.1"


def release(git_repo, manifest: dict, tags: list[str]):
    """Simule une release promue : manifeste mis à jour, tags posés, main avancé."""
    git_repo.write_manifest(manifest)
    git_repo.commit("chore(release): release")
    for tag in tags:
        git_repo.git("tag", tag)
    git_repo.git("update-ref", "refs/remotes/origin/main", "HEAD")


def test_plan_release_ignores_already_released_commits(git_repo):
    git_repo.commit("feat(ingestion): released", "ingestion/a.py")
    release(git_repo, {"ingestion": "0.1.0", "filtrage": "0.0.0", ".": "0.1.0"}, ["ingestion-v0.1.0", "pipeline-v0.1.0"])
    git_repo.commit("fix(ingestion): new", "ingestion/a.py")
    plan = v.plan_release(git_repo.repo, "origin/main", "HEAD", "all")
    assert plan["components"]["ingestion"]["commits"] == ["fix(ingestion): new"]
    assert plan["components"]["ingestion"]["next"] == "0.1.1"


def test_unreleased_commit_promoted_with_another_component_is_released_later(git_repo):
    """Release sélective : le fix de filtrage part sur main avec la release d'ingestion,
    sans publier filtrage ; il doit être publié à la release suivante de filtrage."""
    git_repo.commit("feat(filtrage): first", "filtrage/a.py")
    git_repo.commit("feat(ingestion): first", "ingestion/a.py")
    release(git_repo, {"ingestion": "0.1.0", "filtrage": "0.1.0", ".": "0.1.0"},
            ["ingestion-v0.1.0", "filtrage-v0.1.0", "pipeline-v0.1.0"])

    git_repo.commit("feat(ingestion)!: breaking", "ingestion/b.py")
    git_repo.commit("fix(filtrage): pending", "filtrage/b.py")
    plan = v.plan_release(git_repo.repo, "origin/main", "HEAD", "ingestion")
    assert list(plan["components"]) == ["ingestion"] and plan["unchanged"] == {"filtrage": "0.1.0"}
    release(git_repo, {"ingestion": "1.0.0", "filtrage": "0.1.0", ".": "1.0.0"}, ["ingestion-v1.0.0", "pipeline-v1.0.0"])

    plan = v.plan_release(git_repo.repo, "origin/main", "HEAD", "filtrage")
    assert plan["components"]["filtrage"]["commits"] == ["fix(filtrage): pending"]
    assert plan["components"]["filtrage"]["next"] == "0.1.1"
    assert plan["pipeline"] == {"current": "1.0.0", "next": "1.0.1", "bump": "patch"}
    assert plan["unchanged"] == {"ingestion": "1.0.0"}


def test_plan_release_without_releasable_commit(git_repo):
    git_repo.commit("chore(ingestion): deps", "ingestion/a.py")
    with pytest.raises(v.VersioningError, match="Aucun commit publiable"):
        v.plan_release(git_repo.repo, "origin/main", "HEAD", "all")


def test_plan_release_rejects_unknown_component(git_repo):
    with pytest.raises(v.VersioningError, match="inconnu"):
        v.plan_release(git_repo.repo, "origin/main", "HEAD", "ingestion,api")


# --- Configuration release-please et contrôle de promotion -----------------------------

def test_release_please_config_contains_only_released_packages(git_repo):
    git_repo.commit("feat(ingestion)!: x", "ingestion/a.py")
    plan = v.plan_release(git_repo.repo, "origin/main", "HEAD", "all")
    config = v.release_please_config(git_repo.repo, plan)
    assert set(config["packages"]) == {"ingestion", "."}
    assert config["packages"]["ingestion"]["release-as"] == "1.0.0"
    assert config["packages"]["."]["release-as"] == "1.0.0"
    assert config["packages"]["ingestion"]["extra-files"]  # le reste de la configuration est conservé
    assert "release-as" not in git_repo.repo.config["packages"]["ingestion"]  # config de base intacte


def test_check_release(git_repo):
    git_repo.commit("feat(ingestion): x", "ingestion/a.py")
    plan = v.plan_release(git_repo.repo, "origin/main", "HEAD", "all")
    assert v.check_release(git_repo.repo, plan) == [
        "ingestion : version 0.0.0 dans le manifeste, 0.1.0 attendue",
        "pipeline : version 0.0.0 dans le manifeste, 0.1.0 attendue",
    ]
    git_repo.write_manifest({"ingestion": "0.1.0", "filtrage": "0.0.0", ".": "0.1.0"})  # PR release-please mergée
    assert v.check_release(git_repo.repo, plan) == []


def test_cli_plan_release_writes_files(git_repo, capsys):
    git_repo.commit("feat(ingestion): x", "ingestion/a.py")
    code = v.main(["--repo", str(git_repo.path), "plan-release", "--output-dir", "release"])
    assert code == 0
    assert json.loads((git_repo.path / "release" / "plan.json").read_text())["release_branch"] == "release-0.1.0"
    assert (git_repo.path / "release" / v.CONFIG_FILE).is_file()

    assert v.main(["--repo", str(git_repo.path), "summary"]) == 0
    assert "| ingestion | 0.0.0 | **0.1.0** | minor |" in capsys.readouterr().out


def test_plan_warns_about_feature_pr_merged_with_merge_commit(git_repo):
    git_repo.merge_pr("feat-a", ("feat(ingestion): a", "ingestion/a.py"))   # merge commit (--no-ff)
    plan = v.plan_release(git_repo.repo, "origin/main", "HEAD", "all")
    assert len(plan["warnings"]) == 1 and "Merge feat-a" in plan["warnings"][0]
    assert "Points à vérifier" in v.plan_summary(plan)


def test_plan_does_not_warn_about_back_merge(git_repo):
    git_repo.git("switch", "-q", "main")
    git_repo.commit("chore(release): release 0.1.0", "version.txt")
    git_repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    git_repo.git("switch", "-q", "develop")
    git_repo.git("merge", "-q", "--no-ff", "-m", "Merge main into develop", "main")   # back-merge
    git_repo.commit("fix(filtrage): x", "filtrage/a.py")                             # commit squashé
    plan = v.plan_release(git_repo.repo, "origin/main", "HEAD", "all")
    assert plan["warnings"] == []
