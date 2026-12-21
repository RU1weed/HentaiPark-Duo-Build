"""Build one Apple target from the pinned upstream sources. Run from upstream/."""
import hashlib
import json
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT = Path.cwd()
BUNDLE = "com.hentaipark.hentaiPark"
PIN = "b3cc1b9f44f727bf865e84e2d9e7f53eaaf895aa"


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def target_script(source, sim):
    # Keep the upstream binding and resource pipeline, emitting only this SDK.
    # Its additional debug builds are replaced by the checks below.
    start = source.index("SLICES = {")
    stop = source.index("\n}", start) + 2
    spec = {"iphonesimulator": ("aarch64-apple-ios-sim",)} if sim else {"iphoneos": ("aarch64-apple-ios",)}
    source = source[:start] + "SLICES = " + repr(spec) + source[stop:]
    start = source.index("    for platform, sdk, product_directory in ")
    stop = source.index("    (APPLE / 'Generated').mkdir", start)
    return source[:start] + source[stop:]


def prepare(sim):
    path = ROOT / "tools/build_apple_core.py"
    code = target_script(path.read_text(encoding="utf8"), sim)
    namespace = {"__file__": str(path), "__name__": "duo_core"}
    exec(compile(code, path, "exec"), namespace)
    (ROOT / "build").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as folder:
        namespace["build"](Path(folder))


def validate(app, sdk):
    with (app / "Info.plist").open("rb") as f:
        info = plistlib.load(f)
    for key, expected in {
        "DTSDKName": sdk + "27.2", "CFBundleIdentifier": BUNDLE,
        "CFBundleShortVersionString": "0.17.5", "CFBundleVersion": "96",
        "UIDeviceFamily": [1, 2],
    }.items():
        print(key, info.get(key), flush=True)
        check(info.get(key) == expected, "Unexpected " + key)
    binary = app / info["CFBundleExecutable"]
    run("lipo", binary, "-verify_arch", "arm64")
    load = output("xcrun", "vtool", "-show-build", binary)
    print(load, flush=True)
    check(re.search(r"(?m)^\s*sdk\s+27\.2(?:\.0)?\s*$", load), "Unexpected Mach-O SDK")
    original = ROOT / "assets/sources"
    packaged = app / "ParkSources"
    index = json.loads((original / "index.json").read_bytes())
    files = [s["file"] for s in index["sources"]]
    check(index["apiVersion"] == 2 and len(files) == len(set(files)) == 102, "Bad plugin index")
    for name in ["index.json", *files]:
        check((packaged / name).read_bytes() == (original / name).read_bytes(), name)
    print("Verified all 102 bundled plugins against the pinned source.", flush=True)


def device():
    script = (ROOT / "tools/package_apple.sh").read_text()
    cut = script.index("\nbuild_app macOS ")
    run("bash", "-e", "-c", script[:cut])
    app = ROOT / "test/apple-payload/Payload/HentaiPark.app"
    validate(app, "iphoneos")
    source, = (ROOT / "test/distribution").glob("*.ipa")
    dest = ROOT.parent / "dist"
    dest.mkdir(exist_ok=True)
    ipa = dest / "HentaiPark-0.17.5-96-Duo-iOS27.2-arm64-unsigned.ipa"
    with ZipFile(source) as archive:
        check(archive.testzip() is None, "Archive CRC error")
        check(len(archive.namelist()) == len(set(archive.namelist())), "Duplicate archive members")
        for f in app.rglob("*"):
            if f.is_file():
                check(archive.read(f.relative_to(app.parents[1]).as_posix()) == f.read_bytes(), str(f))
    source.rename(ipa)
    digest = hashlib.sha256(ipa.read_bytes()).hexdigest()
    ipa.with_suffix(".ipa.sha256").write_text(f"{digest}  {ipa.name}\n")
    print(ipa.name, ipa.stat().st_size, digest, flush=True)


def simulator():
    derived = ROOT / "test/simulator"
    run("xcodebuild", "-project", "clients/apple/Park.xcodeproj", "-scheme", "HentaiPark",
        "-destination", "generic/platform=iOS Simulator", "-configuration", "Debug",
        "-derivedDataPath", str(derived), "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES",
        "CODE_SIGNING_ALLOWED=NO", "CODE_SIGN_ENTITLEMENTS=", "build")
    app = derived / "Build/Products/Debug-iphonesimulator/HentaiPark.app"
    validate(app, "iphonesimulator")
    sim = ["xcrun", "simctl"]
    devices = json.loads(output(*sim, "list", "devices", "available", "--json"))["devices"]
    choices = [(runtime, d["udid"]) for runtime, rows in devices.items() for d in rows
               if "iOS-27-" in runtime and "iPhone Duo" in d["name"]]
    if choices:
        runtime, udid = max(choices, key=lambda x: ("iOS-27-2" in x[0], x[0]))
    else:
        types = json.loads(output(*sim, "list", "devicetypes", "--json"))["devicetypes"]
        kind = next(d["identifier"] for d in types if d["name"] == "iPhone Duo")
        runtime = "com.apple.CoreSimulator.SimRuntime.iOS-27-2"
        udid = output(*sim, "create", "Duo startup check", kind, runtime)
    print("iPhone Duo", runtime, udid, flush=True)
    try:
        run(*sim, "bootstatus", udid, "-b", timeout=300)
        run(*sim, "install", udid, app)
        for attempt in (1, 2):
            pid = int(output(*sim, "launch", udid, BUNDLE).split()[-1])
            time.sleep(16)
            run("kill", "-0", str(pid))
            print(f"iPhone Duo launch {attempt} OK, pid {pid}", flush=True)
            run(*sim, "terminate", udid, BUNDLE)
    finally:
        subprocess.run([*sim, "shutdown", udid], timeout=90)


if __name__ == "__main__":
    check(output("git", "rev-parse", "HEAD") == PIN, "Unexpected upstream revision")
    check(sys.argv[1] in ("device", "simulator"), "Invalid target")
    is_sim = sys.argv[1] == "simulator"
    prepare(is_sim)
    simulator() if is_sim else device()
