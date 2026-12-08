# AcademiaLink Extension Development

## Current extension contract

An extension repository must be public and contain a root-level `academia_module.json` file. The current Developer Studio integration reads repository metadata, the default branch, the root manifest, the current branch commit SHA and the latest GitHub Actions run. It does not clone the repository or execute any extension source.

Example manifest:

```json
{
  "schema_version": "1.0",
  "key": "library-tools",
  "name": "Library Tools",
  "version": "1.0.0",
  "description": "Additional library workflows for AcademiaLink.",
  "category": "operations",
  "publisher": "Example Developer",
  "package": "library_tools",
  "dependencies": ["students"]
}
```

### Manifest fields

- `schema_version`: currently `1.0`.
- `key`: unique lowercase module slug.
- `name` and `description`: catalogue display metadata.
- `version`: semantic version (`MAJOR.MINOR.PATCH`).
- `category`: one of `academic`, `finance`, `administration`, `engagement`, `operations` or `platform`.
- `package`: dotted Python package identifier; it is metadata only in this release.
- `dependencies`: list of AcademiaLink module keys required by the extension.

## Repository requirements and review

1. Host the source in a public GitHub repository.
2. Add `academia_module.json` at the repository root.
3. Add a GitHub Actions workflow that runs the extension's own automated tests.
4. Keep the default branch CI green.
5. Connect the repository in Developer Studio and inspect the manifest.
6. Correct any validation errors and review dependency warnings.
7. Submit the extension for BC Labs platform review.
8. A BC Labs platform reviewer can approve only when the manifest is valid and the latest Actions run belongs to the exact inspected commit and has completed successfully.

A successful review does not install or publish executable code. It records an approval decision only.

## Security boundary in this release

- Only HTTPS URLs on `github.com` are accepted.
- Only public, non-archived repositories are accepted.
- The inspector reads only GitHub repository metadata, the default branch commit, the root manifest and the latest Actions run.
- The manifest is size-limited and parsed as untrusted JSON.
- Repository code is not downloaded, imported, installed or executed by the AcademiaLink web process.
- School administrators can connect and submit extensions. Approval and rejection are restricted to BC Labs platform superusers.
- Approval is not installation, certification or a guarantee that the extension is safe.

## Not yet implemented

Private repository access, GitHub App/OAuth installation, source archive inspection, isolated test runners managed by AcademiaLink, package signing, version upgrades, rollback, marketplace publication and controlled deployment/restart remain future work. Until those controls exist, approved submissions remain review records and cannot be activated as school apps.