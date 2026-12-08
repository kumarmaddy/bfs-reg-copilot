# ADR-0023: Build, scan and record the image in CI, with every moving part pinned

- Status: Proposed
- Date: 2026-12-08
- Deciders: Project owner

## Context

Until now the image was built by hand and loaded into kind. A bank asks three things of a release:
what exactly is in it, is anything in it known to be vulnerable, and can the same inputs be built
again. It also asks what we trust to answer those questions. In March 2026 the Trivy GitHub Action
(`aquasecurity/trivy-action`) was compromised: almost every version tag was force-pushed to code that
stole credentials from the CI runner, before the legitimate scan ran (advisory GHSA-69fq-xp46-6x23).
Anyone who referenced the action by tag ran the attacker's code. That is the case for the choices
below.

## Decision

1. **A CI job builds the image from the Dockerfile exactly as a deployment would**, smoke-tests the
   container (refuses to start without a key, `/health` answers, `/status` is refused without the
   key, runs as uid 10001), scans it, and records a software bill of materials. A failure of any
   step fails the build.
2. **The scanner is a container pinned by digest, not a third-party action.** The job uses no action
   from outside `actions/*`. The image reference is `ghcr.io/aquasecurity/trivy:0.69.3@sha256:...`.
   A tag can be re-pointed; a digest names exact content. Version 0.69.3 is the highest version the
   advisory lists as safe, `[to verify]` when bumping.
3. **The scanner reads a file, not the Docker socket.** The job saves the image to a tar file and the
   scanner container is given that file read-only. A container with the Docker socket can control
   the host.
4. **Fixable HIGH and CRITICAL findings fail the build; unfixed ones do not.** An unfixed finding
   cannot be acted on, so failing on it would teach people to ignore the build. Exceptions live in
   `ci/trivyignore`: each needs a reason line above it and an expiry date no more than 90 days away,
   which Trivy enforces and a test checks. Empty is the goal.
5. **The SBOM is CycloneDX JSON, stored as a build artefact** (the list of every package in the image
   and its version). It is evidence for a later review and an input for a future vulnerability
   alert, not a control by itself.
6. **Base images and the Dockerfile frontend are pinned by digest**, and Dependabot's Docker
   ecosystem proposes the updates weekly. Pinning stops the base from changing without a review;
   the scan and Dependabot stop it from going stale.
7. **The installer version comes from the workflow, not a memory.** The Dockerfile still requires
   `UV_VERSION`; CI sets it in one place.
8. **Nothing is pushed.** No registry exists and nothing deploys from one. The chart can already run
   an image by digest (`image.digest`), so the push step later changes configuration, not design.

## Alternatives considered

| Option | Why not |
|---|---|
| `aquasecurity/trivy-action` pinned to a commit SHA | A SHA pin is safe, but I could not verify a SHA from here and the action adds nothing a pinned container does not |
| Pin third-party actions by SHA generally | Right in principle and listed as a follow-up (F-20); needs the real SHAs from GitHub, which must be fetched with an authenticated tool |
| Grype and Syft (Anchore) | Equally reasonable; one tool for scan and SBOM means one thing to pin and review |
| Docker Scout or a hosted scanner | Needs an account and sends the image metadata to a third party |
| Push to GitHub's registry on every merge | No consumer yet; adds a credential and a permission (`packages: write`) for no benefit now |
| Fail on every finding, including unfixed | Noise; the build would be red permanently |

## Consequences

- The first run may fail because a fixable HIGH or CRITICAL exists in the Debian base or a Python
  dependency today. That is the control working. The fix is a base-image digest bump or a
  dependency bump, not an exception.
- The scanner downloads its vulnerability database at run time from a public registry, so a rate
  limit or outage there can fail the job for reasons unrelated to our code. `[to verify]` how often.
- The job's result is only as good as the scanner's database. A clean scan means "no known fixable
  HIGH or CRITICAL as of today", not "secure".
- Existing workflow actions are still pinned by tag. `astral-sh/setup-uv` is third-party and has the
  weakness described above (F-20).
