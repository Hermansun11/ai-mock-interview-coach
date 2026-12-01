"""The submission is reproducible and excludes local state and secret files."""

import shutil
import subprocess
from zipfile import ZipFile

import pytest

from scripts.build_project2_zip import FILES, ROOT, build_archive, submission_paths


def test_submission_allowlist_and_reproducibility(tmp_path):
    for name in FILES:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    included = [
        "coach/module.py", "tests/test_module.py", "docs/demo-slides.md", "scripts/build_project2_zip.py",
    ]
    excluded = [
        ".env", ".env.local", ".streamlit/secrets.toml", ".git/config",
        ".venv/lib/module.py", "venv/lib/module.py", "coach/__pycache__/module.py",
        "tests/.pytest_cache/test.py", "docs/.DS_Store", "docs/.vscode/settings.md",
        "samples/credentials.txt", "samples/secrets.txt", "samples/.env.txt",
        "samples/private_key.txt", "samples/cache/resume.txt", "samples/my_resume.pdf", "coach/run.log",
        "project2.zip", "docs/notes.md~", "uploads/customer.pdf", "tests/local-only.cjs",
        "docs/media/recording/raw.webm", "docs/media/private-screenshot.png", "artifacts/browser/private.png",
    ]
    for name in included + excluded:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture", encoding="utf-8")
    output = build_archive(tmp_path)
    first = output.read_bytes()
    with ZipFile(output) as archive:
        assert set(archive.namelist()) == set(FILES) | set(included)
        assert archive.testzip() is None
    assert build_archive(tmp_path).read_bytes() == first


def test_submission_rejects_symlinks(tmp_path):
    for name in FILES:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture", encoding="utf-8")
    (tmp_path / "coach").mkdir()
    try:
        (tmp_path / "coach" / "linked.py").symlink_to(tmp_path / "app.py")
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows account lacks symlink creation privilege")
        raise
    with pytest.raises(ValueError, match="Symlinks"):
        build_archive(tmp_path)



def test_extracted_package_runs_the_offline_node_voice_suite(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is required to execute the packaged voice suite")
    stage = tmp_path / "stage"
    for source in submission_paths(ROOT):
        target = stage / source.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    packet = build_archive(stage)
    extracted = tmp_path / "extracted"
    with ZipFile(packet) as archive:
        names = set(archive.namelist())
        assert {"LICENSE", "Start-MockMate.cmd", "scripts/windows_web_app.py", "scripts/build_desktop.py",
                "tests/voice_manual_turn.test.cjs"} <= names
        assert "PLAN.md" not in names
        assert {"docs/demo/index.html", "docs/demo/sample.js", "docs/media/walkthrough.mp4",
                "evals/review_cases.json", "evals/results.json"} <= names
        assert not {"scripts/build_windows_client.py", "scripts/windows_host.py", "scripts/mockmate-installer.iss"} & names
        assert not any(name.startswith("desktop/windows/") for name in names)
        archive.extractall(extracted)
    result = subprocess.run(
        [node, "--test", "tests/voice_manual_turn.test.cjs"],
        cwd=extracted, capture_output=True, text=True, timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr
