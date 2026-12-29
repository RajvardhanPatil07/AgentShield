# AgentShield ZIP release

The **AgentShield ZIP release** workflow runs on pushes of tags matching `v*` or when an authorized maintainer runs it manually from GitHub Actions. It packages the archive served by the AgentShield download route. Each Linux, macOS, and Windows runner verifies the same ZIP, extracts it into a fresh directory, and resolves the extracted launcher's exact direct requirements for that runner's Python and platform.

The runner accepts only wheels from the official PyPI file service with a recorded SHA-256 digest. It downloads those wheels in pip's hash-checking mode and independently checks the wheelhouse against the resolution report. The extracted `start.py --no-browser` installs with PyPI index access disabled and hashes enforced for every wheel. The job checks the install report against the resolved wheelhouse, verifies installed versions and dependency compatibility, and confirms that the local health endpoint and dashboard respond. See [pip's installation report format](https://pip.pypa.io/en/stable/reference/installation-report/) and [pip's hash-checking documentation](https://pip.pypa.io/en/stable/topics/secure-installs/).

Each [CycloneDX 1.6](https://cyclonedx.org/docs/1.6/json/) SBOM records the tested ZIP's SHA-256 digest, runner platform and Python version, and the application's installed packages and wheel hashes. The inventory covers first-launch application dependencies. Python and its bootstrapped packaging tools, later optional installations, and OS-level libraries are outside that scope. Transitive package versions are resolved during each workflow run, so they may change between runs. A laptop's normal online installation uses the ZIP's own requirements and can resolve a different set of transitive versions.

## Verify an artifact

Download `AgentShield-release` from a successful workflow run and unpack it to get `AgentShield.zip`, its SHA-256 checksum, and the three platform SBOMs. The final artifact is uploaded after all platform smoke checks and attestations succeed. From an AgentShield checkout with Python 3.11 or newer, point the verifier at the extracted artifact directory.

```bash
python scripts/release.py verify --output path/to/artifact
python scripts/release.py verify-sbom --output path/to/artifact --sbom path/to/artifact/AgentShield-Windows.cdx.json --platform Windows
```

Use `Linux` for Linux or `Darwin` for macOS in both the command and filename. The local SBOM verifier checks the inventory format and binds its platform and ZIP digest. Use GitHub CLI to verify the signatures and origin of the ZIP and any downloaded SBOM. Substitute the repository that ran the trusted release workflow if using a fork.

```bash
gh attestation verify path/to/artifact/AgentShield.zip \
  --repo RajvardhanPatil07/AgentShield \
  --signer-workflow RajvardhanPatil07/AgentShield/.github/workflows/release.yml
gh attestation verify path/to/artifact/AgentShield-Windows.cdx.json \
  --repo RajvardhanPatil07/AgentShield \
  --signer-workflow RajvardhanPatil07/AgentShield/.github/workflows/release.yml
```

GitHub also publishes each SBOM as a signed predicate for the ZIP. To inspect those predicates, verify the ZIP with `--predicate-type https://cyclonedx.org/bom` and add `--format json`. Private and internal repositories require GitHub Enterprise Cloud for artifact attestations. See [GitHub's artifact attestation documentation](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations).

## Build and smoke-test locally

Run from a checkout with the package and its dependencies installed. Smoke testing needs access to PyPI to obtain the launcher's first-run dependencies. Supply `--sbom` to run the same hash-enforced installation as CI and save the inventory for your current platform.

```bash
python scripts/release.py build --output release
python scripts/release.py smoke --output release --sbom release/AgentShield-local.cdx.json
```

For an interactive launch, fully extract `AgentShield.zip` and open the macOS or Windows launcher, or run `python start.py` from inside the extracted `AgentShield` folder. Use `python start.py --no-browser` to print the dashboard URL in the terminal.
