"""Build the macOS MockMate app and disk image."""

import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]


def launcher_icon(directory: Path) -> Path:
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (512, 512))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((22, 22, 490, 490), radius=105, fill="#553EC5")
    points = [(104, 256), (160, 256), (194, 200), (240, 318), (285, 170), (335, 292), (366, 256), (408, 256)]
    draw.line(points, fill="#FFFFFF", width=22, joint="curve")
    for x, y in (points[0], points[-1]):
        draw.ellipse((x - 10, y - 10, x + 10, y + 10), fill="#FFFFFF")
    target = directory / "MockMate.icns"
    image.save(target)
    return target


def finish_macos_bundle(bundle: Path, entitlements: Path, identity: str | None) -> None:
    info = bundle / "Contents" / "Info.plist"
    attributes = plistlib.loads(info.read_bytes())
    attributes["NSMicrophoneUsageDescription"] = (
        "MockMate uses your microphone only when you start a voice interview. "
        "MockMate 仅在你开始语音面试时使用麦克风。"
    )
    info.write_bytes(plistlib.dumps(attributes))
    sign = ["codesign", "--force", "--sign", identity or "-", "--entitlements", str(entitlements)]
    if identity:
        sign += ["--options", "runtime"]
    subprocess.run([*sign, str(bundle)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(bundle)], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "desktop")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("Build the macOS app on macOS. Use Start-MockMate.cmd on Windows.")
    output = args.output.absolute()
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="mockmate-build-") as temp:
        command = [
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--windowed",
            "--name", "MockMate", "--icon", str(launcher_icon(Path(temp))), "--distpath", str(output), "--workpath", temp,
            "--specpath", temp, "--paths", str(ROOT), "--collect-all", "streamlit",
            "--collect-submodules", "uvicorn", "--hidden-import", "app",
            "--hidden-import", "keyring.backends.macOS",
            "--add-data", f"{ROOT / 'app.py'}:.",
        ]
        for filename in ("data_analyst_resume.pdf", "software_engineer_resume.pdf"):
            command += ["--add-data", f"{ROOT / 'samples' / filename}:samples"]
        identity = os.environ.get("MOCKMATE_CODESIGN_IDENTITY")
        entitlements = Path(temp) / "MockMate.entitlements"
        entitlements.write_bytes(plistlib.dumps({"com.apple.security.device.audio-input": True}))
        command += ["--osx-bundle-identifier", "com.mockmate.desktop", "--exclude-module", "tkinter"]
        if identity:
            command += ["--codesign-identity", identity]
        subprocess.run([*command, str(ROOT / "scripts" / "desktop_app.py")], cwd=ROOT, check=True)
        finish_macos_bundle(output / "MockMate.app", entitlements, identity)
    with TemporaryDirectory(prefix="mockmate-dmg-") as temp:
        stage = Path(temp)
        subprocess.run(["ditto", str(output / "MockMate.app"), str(stage / "MockMate.app")], check=True)
        (stage / "Applications").symlink_to("/Applications", target_is_directory=True)
        subprocess.run([
            "hdiutil", "create", "-ov", "-format", "UDZO", "-volname", "MockMate",
            "-srcfolder", str(stage), str(output / "MockMate.dmg"),
        ], check=True)


if __name__ == "__main__":
    main()
