"""Guards on the deployment files.

No corpus, dump or secret may enter an image, and the container must not run as root.
These checks read the files; the image is built and run by hand, and in CI later."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MUST_IGNORE = ("data/", "backups/", "eval/runs/", ".env", "*.dump", ".git", ".venv")


def _lines(name: str) -> list[str]:
    return (ROOT / name).read_text(encoding="utf-8").splitlines()


def test_dockerignore_keeps_corpus_and_secrets_out() -> None:
    ignored = {line.strip() for line in _lines(".dockerignore") if line.strip()}
    missing = [p for p in MUST_IGNORE if p not in ignored]
    assert not missing, f".dockerignore must list: {missing}"


def test_dockerfile_runs_as_non_root() -> None:
    users = [line.split()[1] for line in _lines("Dockerfile") if line.startswith("USER ")]
    assert users, "the runtime stage needs a USER line"
    assert users[-1].split(":")[0] not in {"root", "0"}


def test_dockerfile_copies_only_code() -> None:
    copied = [
        line for line in _lines("Dockerfile") if line.startswith("COPY ") and "--from=" not in line
    ]
    for line in copied:
        for banned in ("data", "backups", "eval", ".env", "dump"):
            assert banned not in line.split()[1:-1], f"image must not copy {banned}: {line}"


def test_dockerfile_pins_the_installer_and_uses_the_lock() -> None:
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "UV_VERSION" in text
    assert "--frozen" in text
