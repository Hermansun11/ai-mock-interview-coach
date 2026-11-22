"""Start MockMate with the shell environment taking priority over Secrets."""

from pathlib import Path
import sys

from coach.deployment import capture_launch_environment


def launch(app_path: Path, args: list[str]) -> None:
    capture_launch_environment()
    from streamlit.web.cli import main

    sys.argv = ["streamlit", "run", str(app_path), *args]
    main()


if __name__ == "__main__":
    launch(Path(__file__).resolve().parents[1] / "app.py", sys.argv[1:])
