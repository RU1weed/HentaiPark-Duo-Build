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


def adapt_webkit():
    # Select WKWebView's async result overload. The callback overload with
    # an omitted handler returns Void under this SDK. Leave callbacks alone.
    paths = {
        "clients/apple/App/SiteConfirmation.swift": 2,
        "clients/apple/Sources/ParkCore/AppleSourceBrowser.swift": 1,
    }
    for name, expected in paths.items():
        path = ROOT / name
        data = path.read_text(encoding="utf8")
        updated, count = re.subn(
            r'(await view\.evaluateJavaScript\((?:script|"navigator\.userAgent"), in: nil, )in: \.defaultClient\)',
            r'\1contentWorld: .defaultClient)', data)
        check(count == expected, f"Unrecognized WebKit calls in {name}")
        path.write_text(updated, encoding="utf8")
    run("git", "diff", "--check")
    run("git", "diff", "-U0", "--", *paths)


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
    ipa = dest / "HentaiPark-0.17.5-96-Duo-iOS27.2-r2-arm64-unsigned.ipa"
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


def display_stats(command, udid):
    # The available display IDs depend on the model and runtime.
    try:
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "display.png"
            code, status = command("io", udid, "screenshot", str(image), timeout=120, strict=False)
            if code == 0:
                displays = [None]
            else:
                displays = sorted(set(re.findall(r"--display=(\d+)\s", status)))
                if not displays:
                    print("No simulator display found", flush=True)
                    return
            for display in displays:
                try:
                    if display is not None:
                        image = Path(folder) / f"display-{display}.png"
                        command("io", udid, "screenshot", f"--display={display}", str(image), timeout=120)
                    print("Display", display or "default", flush=True)
                    run("swift", ROOT.parent / "display.swift", image, timeout=120)
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
                    print("Display statistics unavailable", display, exc, flush=True)
    except subprocess.TimeoutExpired as exc:
        print("Display enumeration timeout", exc, flush=True)


def simulator():
    derived = ROOT / "test/simulator"
    run("xcodebuild", "-project", "clients/apple/Park.xcodeproj", "-scheme", "HentaiPark",
        "-destination", "generic/platform=iOS Simulator", "-configuration", "Debug",
        "-derivedDataPath", str(derived), "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES",
        "CODE_SIGNING_ALLOWED=NO", "CODE_SIGN_ENTITLEMENTS=", "build")
    app = derived / "Build/Products/Debug-iphonesimulator/HentaiPark.app"
    validate(app, "iphonesimulator")
    sim = ["xcrun", "simctl"]
    # Simulator services can keep inherited pipes open. Use a file and
    # bound each simctl invocation, including installation and launch.
    def command(*args, timeout=90, strict=True):
        with tempfile.TemporaryFile() as log:
            print("simctl", args[0], flush=True)
            result = subprocess.run([*sim, *args], stdout=log, stderr=subprocess.STDOUT,
                                    timeout=timeout)
            log.seek(0)
            text = log.read().decode("utf8", errors="replace").strip()
        if text:
            print(text[-600:], flush=True)
        if strict:
            result.check_returncode()
        return result.returncode, text

    def stop(udid):
        try:
            command("shutdown", udid, timeout=60, strict=False)
        except subprocess.TimeoutExpired:
            print("Simulator shutdown timed out", flush=True)

    devices = json.loads(output(*sim, "list", "devices", "available", "--json"))["devices"]
    choices = sorted(((runtime, d["udid"]) for runtime, rows in devices.items() for d in rows
                      if "iOS-27-" in runtime and "iPhone Duo" in d["name"]), reverse=True)
    if not choices:
        types = json.loads(output(*sim, "list", "devicetypes", "--json"))["devicetypes"]
        kind = next(d["identifier"] for d in types if d["name"] == "iPhone Duo")
        runtime = "com.apple.CoreSimulator.SimRuntime.iOS-27-2"
        choices.append((runtime, output(*sim, "create", "Duo startup check", kind, runtime)))
    for runtime, udid in choices[:2]:
        print("iPhone Duo", runtime, udid, flush=True)
        try:
            for boot in (1, 2):
                try:
                    code, status = command("bootstatus", udid, "-b", timeout=270, strict=False)
                    if code or "Data Migration Failed" in status:
                        if boot == 1:
                            print("First boot incomplete. Restarting the same simulator.", flush=True)
                            stop(udid)
                            continue
                        print("Checking simulator readiness through install.", flush=True)
                    command("install", udid, str(app), timeout=230)
                    command("get_app_container", udid, BUNDLE, "app", timeout=180)
                    break
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
                    print("Simulator not ready", exc, flush=True)
                    stop(udid)
            else:
                continue
            previous_pid = None
            for attempt in (1, 2):
                flags = ["--terminate-running-process"] if attempt == 2 else []
                _, answer = command("launch", *flags, udid, BUNDLE, timeout=300)
                found = re.search(re.escape(BUNDLE) + r":\s+(\d+)", answer)
                check(found, "Launch did not return an app PID")
                pid = int(found[1])
                check(pid != previous_pid, "Relaunch reused the previous process")
                previous_pid = pid
                time.sleep(16)
                run("kill", "-0", str(pid))
                process = output("ps", "-p", str(pid), "-o", "comm=")
                check("HentaiPark" in process, "Expected HentaiPark process")
                print(f"iPhone Duo launch {attempt} OK, pid {pid}", flush=True)
            # Collect only aggregate display measurements on the disposable runner.
            # No screen image is printed or uploaded. This is a diagnostic, not a UI test.
            display_stats(command, udid)
            return
        finally:
            stop(udid)
    raise RuntimeError("No iPhone Duo simulator completed installation")


if __name__ == "__main__":
    check(output("git", "rev-parse", "HEAD") == PIN, "Unexpected upstream revision")
    check(sys.argv[1] in ("device", "simulator"), "Invalid target")
    is_sim = sys.argv[1] == "simulator"
    adapt_webkit()
    prepare(is_sim)
    simulator() if is_sim else device()
