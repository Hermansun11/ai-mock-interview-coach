"""Build the course archive from an explicit allowlist; never traverse local state."""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "app.py", "voice_component.py", "workspace_component.py", "service_settings.py", "product_ui.py", "review_view.py", "README.md",
    "requirements.txt", "requirements-desktop.txt", "runtime.txt", "LICENSE", "pytest.ini", "Start-MockMate.cmd",
    "requirements-dev.txt", "evals/review_cases.json", "evals/results.json", "evals/README.md",
    "docs/index.html", "docs/.nojekyll", "docs/demo/index.html", "docs/demo/style.css",
    "docs/demo/demo.js", "docs/demo/sample.js",
    "docs/media/preparation.png", "docs/media/room.png", "docs/media/report.png",
    "docs/media/records.png",
    "docs/media/evidence.png", "docs/media/walkthrough.mp4",
    ".env.example", ".streamlit/config.toml", ".streamlit/secrets.toml.example", ".gitignore",
    "tests/voice_manual_turn.test.cjs",
    "samples/data_analyst_jd.txt", "samples/data_analyst_resume.pdf", "samples/data_analyst_resume.txt",
    "samples/software_engineer_jd.txt", "samples/software_engineer_resume.pdf", "samples/software_engineer_resume.txt",
    "samples/failure_empty.pdf", "samples/failure_empty_paste.txt", "samples/failure_unreadable.pdf",
)
TREES = {
    "coach": {".py"}, "tests": {".py"},
    "docs": {".md", ".pdf", ".pptx"}, "scripts": {".py"},
}
EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".cache", "cache", "caches", "logs", "tmp", "uploads",
    ".idea", ".vscode", "node_modules", "build", "dist", "htmlcov",
}


def submission_paths(root: Path) -> list[Path]:
    paths = [root / name for name in FILES]
    for directory, extensions in TREES.items():
        for path in (root / directory).rglob("*"):
            relative = path.relative_to(root)
            if any(part in EXCLUDED_DIRS or part.startswith(".") for part in relative.parts):
                continue
            if path.suffix.lower() not in extensions:
                continue
            if any(word in path.name.lower() for word in ("secret", "credential", "token", "private_key")):
                continue
            if path.is_file():
                paths.append(path)
    # Reject symlinks, including symlinked parents, rather than copying external files.
    for path in paths:
        if not path.is_file():
            raise ValueError(f"Missing required submission file: {path.relative_to(root)}")
        if any(part.is_symlink() for part in (path, *path.parents) if part != root.parent):
            raise ValueError(f"Symlinks are not allowed: {path.relative_to(root)}")
    return sorted(paths, key=lambda path: path.relative_to(root).as_posix())


def build_archive(root: Path = ROOT, *, output: Path | None = None) -> Path:
    root = root.absolute()
    paths = submission_paths(root)
    destination = output.absolute() if output is not None else root / "project2.zip"
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
            for path in paths:
                entry = ZipInfo(path.relative_to(root).as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                entry.compress_type = ZIP_DEFLATED
                archive.writestr(entry, path.read_bytes(), compresslevel=9)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write a candidate archive without replacing project2.zip.")
    output = build_archive(output=parser.parse_args().output)
    with ZipFile(output) as archive:
        print(f"Built {output.name} ({len(archive.namelist())} files)")
        print("\n".join(archive.namelist()))
