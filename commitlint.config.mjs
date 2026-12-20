// Convention de commits du monorepo (Conventional Commits).
//   <type>(<scope>)[!]: <description>
// Exemples : feat(ingestion): add JSON fixture ingestion
//            feat(ingestion)!: change Kafka message format
//
// Les types publiables (feat, fix, perf, revert, deps) et le « ! » / « BREAKING CHANGE: »
// déterminent les versions : voir release-please-config.json et docs/RELEASE.md.
export default {
  extends: ['@commitlint/config-conventional'],
  rules: {
    'type-enum': [
      2,
      'always',
      ['feat', 'fix', 'perf', 'revert', 'deps', 'docs', 'style', 'refactor', 'test', 'build', 'ci', 'chore'],
    ],
    // Un composant (ingestion, filtrage) ou un périmètre transverse.
    'scope-enum': [2, 'always', ['ingestion', 'filtrage', 'pipeline', 'release', 'ci', 'deps']],
    // Les changelogs générés par release-please contiennent des lignes longues.
    'body-max-line-length': [0],
    'footer-max-line-length': [0],
    // Dependabot écrit « chore(deps): Bump … » : la majuscule initiale est tolérée.
    'subject-case': [2, 'never', ['start-case', 'pascal-case', 'upper-case']],
  },
};
