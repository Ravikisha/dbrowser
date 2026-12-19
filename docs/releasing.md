# Releasing

Releases are tag driven. Nothing publishes to PyPI automatically.

## Cut a release

1. Move the `Unreleased` entries in `CHANGELOG.md` under a new `## [X.Y.Z] - date` heading.
2. Set the same version in `pyproject.toml` and `dbrowser/__init__.py` (a test fails if they differ).
3. Commit, then tag and push: `git tag vX.Y.Z && git push origin vX.Y.Z`.

Pushing the tag triggers:

- `.github/workflows/release.yml`: checks the tag matches the package version, runs the fast tests (everything except the
  real-Chromium extension tests, which run in CI), builds the sdist and wheel, zips the extension, and creates a GitHub
  release with those files attached. Notes come from the matching CHANGELOG section (`scripts/release_notes.py`); if the
  version has no section of its own, the `Unreleased` section is used. Tags with a `-` (for example `v1.0.0-rc1`) are marked
  as pre-releases.
- `.github/workflows/docker.yml`: builds and pushes `ghcr.io/ravikisha/dbrowser:X.Y.Z` and `:latest` with the built-in
  `GITHUB_TOKEN`. After the first push, open the package settings on GitHub and make the package public.

Build locally to check: `python -m build`, `dbrowser package-extension`. Output goes to `dist/`, which is git-ignored.

## Publish to PyPI (manual, one-time setup first)

The workflow `.github/workflows/pypi.yml` only runs from the Actions tab (`workflow_dispatch`). It uses PyPI trusted
publishing, so no API token is stored anywhere.

One-time setup:

1. Create an account on https://pypi.org and enable two-factor authentication.
2. Check that the name `dbrowser` is free. If it is taken, change `name` in `pyproject.toml` and the install docs.
3. On PyPI go to Your projects > Publishing (for a new project: "Add a new pending publisher") and enter:
   owner `Ravikisha`, repository `dbrowser`, workflow `pypi.yml`, environment `pypi`.
4. In the GitHub repository go to Settings > Environments, create an environment named `pypi`, and add yourself as a
   required reviewer so each publish needs a click.
5. Optional: repeat on https://test.pypi.org to rehearse.

To publish: Actions > "Publish to PyPI" > Run workflow, enter the tag (for example `v0.2.0`) and type `publish`.
A published version cannot be replaced, only yanked, so check the GitHub release artifacts first.
