"""Builds the extensions and puts their APKs, icons and store indexes in this repository.

Run `python publish.py`, then commit and push. It stops without changing anything when an extension changed but its
versionCode didn't go up, or when an APK isn't signed with the store's key.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parent
RAW_URL = "https://raw.githubusercontent.com/Arihany/Minamo_extension/main"
WEBSITE = "https://github.com/Arihany/Minamo_extension"

# SHA-256 of the certificate the APKs are signed with. The app trusts every extension signed with it.
SIGNING_KEY = "abd0d56a18da66fa600e7e1cbf66e3abbb49c76d18733aa83ceb226c7e280cc7"

CONTENT_WARNINGS = ["UNSPECIFIED", "SAFE", "MIXED", "NSFW"]


@dataclass
class Extension:
    store: str  # Manga, anime and TV each have their own index
    repo: Path
    module: str
    tasks: list[str]

    @property
    def dir(self) -> Path:
        return self.repo / "src" / self.module.replace(".", "/")


EXTENSIONS = [
    # Its assembleDebug doesn't write the metadata
    Extension("manga", WORKSPACE / "11t/extensions-source", "ko.toon11", ["assembleDebug", "generateSourceInfo"]),
    Extension("anime", WORKSPACE / "aniweek/anime-extensions", "ko.aniweek", ["assembleDebug"]),
    Extension("tv", WORKSPACE / "aniweek/anime-extensions", "ko.kotbc", ["assembleDebug"]),
]

# What a store's index has of its own. A TV store is added among the anime stores, where its type sets it apart.
STORES = {
    "manga": {"name": "Minamo"},
    "anime": {"name": "Minamo"},
    "tv": {"name": "Minamo TV", "type": "tv"},
}

# Two Gradle builds in the same repository would fight over its locks
REPO_LOCKS = {extension.repo: Lock() for extension in EXTENSIONS}

ANDROID_HOME = Path(os.environ.get("ANDROID_HOME") or Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk")
JAVA_HOME = Path(os.environ.get("JAVA_HOME") or "C:/Program Files/Android/Android Studio/jbr")
BUILD_TOOLS = max(
    (ANDROID_HOME / "build-tools").iterdir(),
    key=lambda path: [int(part) for part in re.findall(r"\d+", path.name)],
)


def run(*command, **kwargs) -> str:
    result = subprocess.run(
        [str(part) for part in command], capture_output=True, text=True, encoding="utf-8", errors="replace", **kwargs
    )
    if result.returncode != 0:
        raise RuntimeError(f"{command[0]} failed:\n{(result.stdout + result.stderr)[-3000:]}")
    return result.stdout


def build(extension: Extension):
    """Returns the metadata of the extension and its freshly built, checked APK."""
    tasks = [f":src:{extension.module.replace('.', ':')}:{task}" for task in extension.tasks]
    env = os.environ | {"JAVA_HOME": str(JAVA_HOME), "ANDROID_HOME": str(ANDROID_HOME)}
    with REPO_LOCKS[extension.repo]:
        run(extension.repo / "gradlew.bat", *tasks, "--console=plain", cwd=extension.repo, env=env)

    info = json.loads((extension.dir / "build/keiyoushi-source-info.json").read_text(encoding="utf-8"))
    output_dir = extension.dir / "build/outputs/apk/debug"
    output = json.loads((output_dir / "output-metadata.json").read_text(encoding="utf-8"))
    apk = output_dir / output["elements"][0]["outputFile"]

    badging = run(BUILD_TOOLS / "aapt2.exe", "dump", "badging", apk)
    package, code, version = re.search(r"name='([^']+)' versionCode='(\d+)' versionName='([^']+)'", badging).groups()
    if (package, int(code), version) != (info["packageName"], info["versionCode"], info["versionName"]):
        raise RuntimeError(f"{apk.name} is {package} {version} ({code}), which isn't what its metadata says")

    certificates = run(
        JAVA_HOME / "bin/java.exe", "-jar", BUILD_TOOLS / "lib/apksigner.jar", "verify", "--print-certs", apk
    )
    if re.findall(r"certificate SHA-256 digest: (\w+)", certificates) != [SIGNING_KEY]:
        raise RuntimeError(f"{apk.name} isn't signed with the store's key")
    return info, apk


def contents(apk: Path) -> dict[str, int]:
    """What is in the APK, without its signature."""
    with zipfile.ZipFile(apk) as archive:
        return {entry.filename: entry.CRC for entry in archive.infolist() if not entry.filename.startswith("META-INF/")}


def published(store: str) -> dict[str, dict]:
    index = ROOT / store / "index.json"
    if not index.exists():
        return {}
    extensions = json.loads(index.read_text(encoding="utf-8"))["extensionList"]["extensions"]
    return {extension["packageName"]: extension for extension in extensions}


def is_new(extension: Extension, info: dict, apk: Path) -> bool:
    old = published(extension.store).get(info["packageName"])
    if old is None or info["versionCode"] > old["versionCode"]:
        return True
    old_apk = ROOT / "apk" / old["resources"]["apkUrl"].rsplit("/", 1)[-1]
    if info["versionCode"] == old["versionCode"] and contents(apk) == contents(old_apk):
        return False
    raise RuntimeError(
        f"{info['name']} changed, but its version {info['versionName']} isn't above the published "
        f"{old['versionName']}. Raise versionCode in {extension.dir / 'build.gradle.kts'}"
    )


def entry(info: dict, apk_name: str) -> dict:
    return {
        "name": info["name"],
        "packageName": info["packageName"],
        "resources": {
            "apkUrl": f"{RAW_URL}/apk/{apk_name}",
            "iconUrl": f"{RAW_URL}/icon/{info['packageName']}.png",
        },
        "extensionLib": info["extensionLib"],
        "versionCode": info["versionCode"],
        "versionName": info["versionName"],
        "contentWarning": f"CONTENT_WARNING_{CONTENT_WARNINGS[info['contentWarning']]}",
        "sources": [
            {"id": source["id"], "name": source["name"], "language": source["lang"], "homeUrl": source["baseUrl"]}
            for source in info["sources"]
        ],
    }


def main():
    with ThreadPoolExecutor() as executor:
        built = list(zip(EXTENSIONS, executor.map(build, EXTENSIONS)))
    # Every check comes before the first change
    news = [is_new(extension, info, apk) for extension, (info, apk) in built]

    for folder in ("apk", "icon"):
        (ROOT / folder).mkdir(exist_ok=True)

    stores: dict[str, list[dict]] = {}
    for (extension, (info, apk)), new in zip(built, news):
        apk_name = apk.name.replace("-debug.apk", ".apk")
        if new:
            for old_apk in (ROOT / "apk").glob(f"*-{extension.module}-v*.apk"):
                old_apk.unlink()
            shutil.copyfile(apk, ROOT / "apk" / apk_name)
        icon = extension.dir / "res/mipmap-xxxhdpi/ic_launcher.png"
        shutil.copyfile(icon, ROOT / "icon" / f"{info['packageName']}.png")
        stores.setdefault(extension.store, []).append(entry(info, apk_name))
        print(f"{info['name']} {info['versionName']}: {'updated' if new else 'unchanged'}")
        if run("git", "-C", extension.repo, "status", "--porcelain", "--", extension.dir):
            print("  note: its source has changes that aren't committed")

    for store, extensions in stores.items():
        index = {
            **STORES[store],
            "badgeLabel": "MINAMO",
            "signingKey": SIGNING_KEY,
            "contact": {"website": WEBSITE},
            "extensionList": {"extensions": extensions},
        }
        (ROOT / store).mkdir(exist_ok=True)
        text = json.dumps(index, ensure_ascii=False, indent=2) + "\n"
        (ROOT / store / "index.json").write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.exit(f"Stopped, nothing was changed.\n{error}")
