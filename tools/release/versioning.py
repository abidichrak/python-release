#!/usr/bin/env python3
"""Calcul des versions du monorepo à partir des Conventional Commits (stdlib uniquement).

Source de vérité :
- release-please-config.json   : composants (chemins) et types de commits publiables ;
- .release-please-manifest.json : dernières versions publiées (composants et pipeline « . »).

Sous-commandes :
- changed-components : composants modifiés entre deux révisions (liste JSON) ;
- dev-version        : version de développement X.Y.Z-N des composants modifiés par une PR ;
- plan-release       : versions de la prochaine release et configuration release-please associée ;
- check-release      : vérifie qu'une branche de release est prête à être promue sur main ;
- summary            : résumé Markdown d'un plan de release.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

CONFIG_FILE = "release-please-config.json"
MANIFEST_FILE = ".release-please-manifest.json"
PIPELINE_PATH = "."
PIPELINE_NAME = "pipeline"
DEV_TAG_PREFIX = "dev"
INITIAL_VERSION = "0.0.0"

BUMP_ORDER = ("patch", "minor", "major")

HEADER_RE = re.compile(r"^(?P<type>[a-z]+)(?:\((?P<scope>[^)]*)\))?(?P<breaking>!)?: \S")
BREAKING_FOOTER_RE = re.compile(r"^BREAKING[ -]CHANGE: ", re.MULTILINE)
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


class VersioningError(Exception):
    """Erreur fonctionnelle affichée sans trace."""


# --- Conventional Commits & SemVer ------------------------------------------

@dataclass(frozen=True)
class Commit:
    sha: str
    message: str

    @property
    def header(self) -> str:
        return self.message.strip().splitlines()[0] if self.message.strip() else ""

    def bump(self, releasable_types: set[str]) -> str | None:
        """Incrément SemVer induit par le commit (None : commit non publiable)."""
        match = HEADER_RE.match(self.header)
        if not match:
            return None
        if match["breaking"] or BREAKING_FOOTER_RE.search(self.message):
            return "major"
        if match["type"] == "feat":
            return "minor"
        if match["type"] in releasable_types:
            return "patch"
        return None


def max_bump(bumps) -> str | None:
    ranked = [b for b in bumps if b]
    return max(ranked, key=BUMP_ORDER.index) if ranked else None


def bump_version(version: str, bump: str) -> str:
    match = SEMVER_RE.match(version)
    if not match:
        raise VersioningError(f"Version SemVer invalide : {version!r}")
    major, minor, patch = (int(part) for part in match.groups())
    if bump == "major":
        return f"{major + 1}.0.0"
    if bump == "minor":
        return f"{major}.{minor + 1}.0"
    if bump == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise VersioningError(f"Incrément inconnu : {bump!r}")


# --- Accès au dépôt -----------------------------------------------------------

class Repo:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.config = json.loads((root / CONFIG_FILE).read_text(encoding="utf-8"))

    def git(self, *args: str) -> str:
        result = subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, encoding="utf-8")
        if result.returncode != 0:
            raise VersioningError(f"git {' '.join(args)} : {result.stderr.strip()}")
        return result.stdout

    @property
    def components(self) -> dict[str, str]:
        """Nom du composant -> chemin, dans l'ordre de la configuration (hors pipeline)."""
        return {
            pkg.get("component", path): path
            for path, pkg in self.config["packages"].items()
            if path != PIPELINE_PATH
        }

    @property
    def releasable_types(self) -> set[str]:
        """Types visibles dans les changelogs : ce sont eux qui déclenchent une release."""
        sections = self.config.get("changelog-sections", [])
        return {s["type"] for s in sections if not s.get("hidden")} or {"feat", "fix", "perf", "revert", "deps"}

    def release_tag(self, name: str, version: str) -> str | None:
        """Tag Release Please de la version publiée (ex. ingestion-v1.0.0), s'il existe."""
        separator = self.config.get("tag-separator", "-")
        prefix = "v" if self.config.get("include-v-in-tag", True) else ""
        tag = f"{name}{separator}{prefix}{version}"
        return tag if self.git("tag", "--list", tag).strip() else None

    def is_ancestor(self, commit: str, ref: str) -> bool:
        result = subprocess.run(["git", "merge-base", "--is-ancestor", commit, ref], cwd=self.root, capture_output=True)
        return result.returncode == 0

    def manifest(self, ref: str | None = None) -> dict[str, str]:
        """Manifeste de l'arbre de travail, ou d'une révision (repli sur l'arbre de travail)."""
        if ref:
            try:
                return json.loads(self.git("show", f"{ref}:{MANIFEST_FILE}"))
            except VersioningError:
                pass
        return json.loads((self.root / MANIFEST_FILE).read_text(encoding="utf-8"))

    def commits(self, rev_range: str, path: str) -> list[Commit]:
        out = self.git("log", "--no-merges", "--format=%H%x1f%B%x1e", rev_range, "--", path)
        commits = []
        for entry in out.split("\x1e"):
            if entry.strip():
                sha, _, message = entry.strip().partition("\x1f")
                commits.append(Commit(sha, message))
        return commits

    def changed_components(self, base: str, head: str) -> list[str]:
        files = self.git("diff", "--name-only", f"{base}...{head}").splitlines()
        return [
            name for name, path in self.components.items()
            if any(f.startswith(f"{path}/") for f in files)
        ]


# --- Versions de développement ----------------------------------------------

def dev_versions(repo: Repo, base: str, head: str) -> list[dict]:
    """Version X.Y.Z-N de chaque composant modifié par la PR base..head.

    X.Y.Z est la dernière version publiée (manifeste de main), N le numéro du
    prochain build de développement sur cette base.
    """
    merge_base = repo.git("merge-base", base, head).strip()
    published = repo.manifest("origin/main")
    results = []
    for name in repo.changed_components(merge_base, head):
        path = repo.components[name]
        release = published.get(path, INITIAL_VERSION)
        build = _last_dev_build(repo, name, release) + 1
        commits = repo.commits(f"{merge_base}..{head}", path)
        version = f"{release}-{build}"
        results.append({
            "component": name,
            "version": version,
            "tag": f"{DEV_TAG_PREFIX}/{name}/{version}",
            "change": max_bump(c.bump(repo.releasable_types) for c in commits) or "none",
            "commits": [c.header for c in commits],
        })
    return results


def _last_dev_build(repo: Repo, name: str, release: str) -> int:
    prefix = f"{DEV_TAG_PREFIX}/{name}/{release}-"
    builds = [
        int(tag[len(prefix):])
        for tag in repo.git("tag", "--list", f"{prefix}*").split()
        if tag[len(prefix):].isdigit()
    ]
    return max(builds, default=0)


def tag_dev_versions(repo: Repo, versions: list[dict], target: str, pr: str | None) -> None:
    for item in versions:
        lines = [f"{item['component']} {item['version']}", ""]
        if pr:
            lines.append(f"PR #{pr}")
        lines.append(f"Type de changement : {item['change']}")
        lines += [f"- {header}" for header in item["commits"]]
        repo.git("tag", "--annotate", item["tag"], target, "--message", "\n".join(lines))


# --- Plan de release ----------------------------------------------------------

def plan_release(repo: Repo, from_ref: str, to_ref: str, selection: str) -> dict:
    """Calcule les versions de la prochaine release.

    Pour chaque composant, les commits analysés sont ceux de to_ref postérieurs à sa dernière
    release (tag <composant>-vX.Y.Z), comme le fait Release Please. Un commit promu sur main
    sans que son composant soit publié (release sélective d'un autre composant) reste donc
    en attente pour la release suivante de ce composant. from_ref (main) sert à repérer les
    PR mergées par merge commit depuis la dernière promotion.
    """
    selected = _parse_selection(repo, selection)
    manifest = repo.manifest()
    releases, unchanged = {}, {}

    for name, path in repo.components.items():
        current = manifest.get(path, INITIAL_VERSION)
        since = repo.release_tag(name, current)
        rev_range = f"{since}..{to_ref}" if since else to_ref  # jamais publié : tout l'historique
        commits = repo.commits(rev_range, path) if name in selected else []
        releasable = [c for c in commits if c.bump(repo.releasable_types)]
        bump = max_bump(c.bump(repo.releasable_types) for c in releasable)
        if bump is None:
            unchanged[name] = current
            continue
        releases[name] = {
            "path": path,
            "current": current,
            "next": bump_version(current, bump),
            "bump": bump,
            "commits": [c.header for c in releasable],
        }

    if not releases:
        raise VersioningError(
            f"Aucun commit publiable (feat, fix, breaking change…) pour {', '.join(sorted(selected))} "
            f"depuis sa dernière release."
        )

    pipeline_bump = max_bump(r["bump"] for r in releases.values())
    pipeline_current = manifest.get(PIPELINE_PATH, INITIAL_VERSION)
    pipeline_next = bump_version(pipeline_current, pipeline_bump)

    return {
        "release_branch": f"release-{pipeline_next}",
        "warnings": merge_commit_warnings(repo, from_ref, to_ref),
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {"from": repo.git("rev-parse", from_ref).strip(), "to": repo.git("rev-parse", to_ref).strip()},
        "pipeline": {"current": pipeline_current, "next": pipeline_next, "bump": pipeline_bump},
        "components": releases,
        "unchanged": unchanged,
    }


def merge_commit_warnings(repo: Repo, from_ref: str, to_ref: str) -> list[str]:
    """PR de fonctionnalité mergées par merge commit (au lieu d'un squash).

    Release Please compte alors le changement deux fois : via le titre de la PR porté par
    le merge commit et via les commits de la PR. Les back-merges main -> develop, dont le
    second parent est déjà dans from_ref, ne sont pas concernés.
    """
    out = repo.git("log", "--merges", "--format=%H %P%x1f%s", f"{from_ref}..{to_ref}")
    warnings = []
    for line in out.splitlines():
        shas, _, subject = line.partition("\x1f")
        sha, *parents = shas.split()
        if len(parents) >= 2 and not repo.is_ancestor(parents[1], from_ref):
            warnings.append(
                f"{sha[:7]} « {subject} » : PR mergée par merge commit au lieu d'un squash, "
                "ses entrées peuvent apparaître en double dans les changelogs."
            )
    return warnings


def release_please_config(repo: Repo, plan: dict) -> dict:
    """Configuration release-please limitée à la release : seuls les composants publiés y
    figurent, avec leur version imposée (release-as) pour correspondre exactement au plan."""
    config = copy.deepcopy(repo.config)
    packages = config["packages"]
    config["packages"] = {
        release["path"]: {**packages[release["path"]], "release-as": release["next"]}
        for release in plan["components"].values()
    }
    config["packages"][PIPELINE_PATH] = {**packages[PIPELINE_PATH], "release-as": plan["pipeline"]["next"]}
    return config


def _parse_selection(repo: Repo, selection: str) -> set[str]:
    names = {s.strip() for s in selection.split(",") if s.strip()}
    if not names or names == {"all"}:
        return set(repo.components)
    unknown = names - set(repo.components)
    if unknown:
        raise VersioningError(
            f"Composant(s) inconnu(s) : {', '.join(sorted(unknown))} (connus : {', '.join(repo.components)})"
        )
    return names


def check_release(repo: Repo, plan: dict) -> list[str]:
    """Erreurs empêchant la promotion : le manifeste doit contenir les versions du plan,
    c'est-à-dire que la PR release-please a été mergée dans la branche de release."""
    manifest = repo.manifest()
    expected = {r["path"]: (name, r["next"]) for name, r in plan["components"].items()}
    expected[PIPELINE_PATH] = (PIPELINE_NAME, plan["pipeline"]["next"])
    return [
        f"{name} : version {manifest.get(path)} dans le manifeste, {version} attendue"
        for path, (name, version) in expected.items()
        if manifest.get(path) != version
    ]


def plan_summary(plan: dict) -> str:
    pipeline = plan["pipeline"]
    lines = [
        f"## Release `{plan['release_branch']}`",
        "",
        "| Élément | Version actuelle | Nouvelle version | Incrément |",
        "|---|---|---|---|",
        f"| **{PIPELINE_NAME}** | {pipeline['current']} | **{pipeline['next']}** | {pipeline['bump']} |",
    ]
    lines += [
        f"| {name} | {r['current']} | **{r['next']}** | {r['bump']} |"
        for name, r in plan["components"].items()
    ]
    lines += [f"| {name} | {version} | inchangée | — |" for name, version in plan["unchanged"].items()]
    if plan.get("warnings"):
        lines += ["", "### Points à vérifier dans la PR Release Please", *[f"- ⚠️ {w}" for w in plan["warnings"]]]
    for name, release in plan["components"].items():
        lines += ["", f"### {name}", *[f"- `{header}`" for header in release["commits"]]]
    return "\n".join(lines) + "\n"


# --- CLI ------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2], help="Racine du dépôt")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("changed-components", help="Composants modifiés (liste JSON)")
    p.add_argument("--base", default="", help="Révision de base (vide ou 000… : tous les composants)")
    p.add_argument("--head", default="HEAD")

    p = sub.add_parser("dev-version", help="Versions de développement des composants modifiés par une PR")
    p.add_argument("--base", required=True, help="Branche cible de la PR (avant merge)")
    p.add_argument("--head", required=True, help="Dernier commit de la PR")
    p.add_argument("--tag", metavar="TARGET", help="Crée les tags annotés sur ce commit")
    p.add_argument("--pr", help="Numéro de PR (mentionné dans les tags)")

    p = sub.add_parser("plan-release", help="Calcule la prochaine release")
    p.add_argument("--from", dest="from_ref", default="origin/main", help="Dernier état publié")
    p.add_argument("--to", dest="to_ref", default="HEAD", help="État à publier")
    p.add_argument("--components", default="all", help="« all » ou liste séparée par des virgules")
    p.add_argument("--output-dir", type=Path, help="Écrit plan.json et release-please-config.json")

    p = sub.add_parser("check-release", help="Vérifie qu'une branche de release peut être promue")
    p.add_argument("--plan", type=Path, default=Path("release/plan.json"))

    p = sub.add_parser("summary", help="Résumé Markdown d'un plan")
    p.add_argument("--plan", type=Path, default=Path("release/plan.json"))

    args = parser.parse_args(argv)
    repo = Repo(args.repo.resolve())

    try:
        if args.command == "changed-components":
            if not args.base.strip("0"):
                result = list(repo.components)
            else:
                result = repo.changed_components(args.base, args.head)
            print(json.dumps(result))

        elif args.command == "dev-version":
            versions = dev_versions(repo, args.base, args.head)
            if args.tag:
                tag_dev_versions(repo, versions, args.tag, args.pr)
            print(json.dumps(versions, indent=2, ensure_ascii=False))

        elif args.command == "plan-release":
            plan = plan_release(repo, args.from_ref, args.to_ref, args.components)
            if args.output_dir:
                out = args.output_dir if args.output_dir.is_absolute() else repo.root / args.output_dir
                out.mkdir(parents=True, exist_ok=True)
                _write_json(out / "plan.json", plan)
                _write_json(out / CONFIG_FILE, release_please_config(repo, plan))
            print(json.dumps(plan, indent=2, ensure_ascii=False))

        elif args.command == "check-release":
            errors = check_release(repo, _read_plan(repo, args.plan))
            for error in errors:
                print(f"::error::{error}")
            if errors:
                print("Mergez d'abord la PR release-please dans la branche de release.", file=sys.stderr)
                return 1
            print("Branche de release prête à être promue.")

        elif args.command == "summary":
            print(plan_summary(_read_plan(repo, args.plan)), end="")

    except VersioningError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1
    return 0


def _read_plan(repo: Repo, path: Path) -> dict:
    full = path if path.is_absolute() else repo.root / path
    if not full.is_file():
        raise VersioningError(f"Plan de release introuvable : {path}")
    return json.loads(full.read_text(encoding="utf-8"))


def _write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
