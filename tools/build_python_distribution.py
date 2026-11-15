"""実データを含まない、純粋なPython依存だけの配布ZIPを作る。"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from python_distribution import valid_version, validate_bundle

NATIVE = {".exe", ".dll", ".pyd", ".so", ".dylib"}
STATIC = {".css", ".js", ".png", ".ico"}
EXCLUDED_MODULES = {"desktop_setup.py", "desktop_entry.py", "desktop_runtime.py", "launcher.py", "runtime_tools.py"}


OFFICIAL_NAME = "python-3.14.10-amd64.exe"
OFFICIAL_SHA256 = "92480239264744fe0386a1bd8275786fefa126e3129e56a68e22b52c73329965"
OFFICIAL_URL = "https://www.python.org/ftp/python/3.14.10/" + OFFICIAL_NAME

def verify_official_installer(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != OFFICIAL_SHA256:
        raise ValueError("公式PythonのSHA-256が掲載値と一致しません。")
    env = dict(os.environ, NURSE_OFFICIAL_INSTALLER=str(path.resolve()))
    command = "$s=Get-AuthenticodeSignature -LiteralPath $env:NURSE_OFFICIAL_INSTALLER; @{status=$s.Status.ToString();signer=$s.SignerCertificate.Subject} | ConvertTo-Json -Compress"
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                            env=env, capture_output=True, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    signature = json.loads(result.stdout.decode("utf-8-sig"))
    if signature["status"] != "Valid" or "CN=Python Software Foundation," not in signature["signer"]:
        raise ValueError("公式Pythonの署名を確認できません。")
    return dict(file=OFFICIAL_NAME, sha256=OFFICIAL_SHA256, source=OFFICIAL_URL, **signature)

def add_official_installer(bundle, path):
    verification = verify_official_installer(path)
    folder = bundle / "公式Python"
    folder.mkdir()
    shutil.copy2(path, folder / OFFICIAL_NAME)
    (folder / "verification.json").write_text(json.dumps(verification, ensure_ascii=False, indent=2), encoding="utf-8")
    # 公式にサポートされたインストール回答ファイル。保護設定や実行ポリシーには触れない。
    options = dict(InstallAllUsers=0, InstallLauncherAllUsers=0, Include_launcher=1, AssociateFiles=1,
                   Include_pip=0, Include_test=0, Include_tcltk=0, PrependPath=0, AppendPath=0,
                   SimpleInstall=1, Include_freethreaded=0)
    text = '<Options>\n' + ''.join(f'  <Option Name="{name}" Value="{value}" />\n' for name,value in options.items())
    text += '  <Option Name="SimpleInstallDescription">看護師勤務表に使用する公式Pythonを、この使用者だけにインストールします。</Option>\n</Options>\n'
    (folder / "unattend.xml").write_text(text, encoding="utf-8")

def build(version, output, wheels, download=False, installer=None):
    valid_version(version)
    output.mkdir(parents=True, exist_ok=True)
    wheels.mkdir(parents=True, exist_ok=True)
    if download:
        # ターゲットはWindows CPython 3.13。利用者のPCではpipを実行しない。
        subprocess.run([sys.executable, "-m", "pip", "download", "--only-binary=:all:",
                        "--dest", str(wheels), "--platform", "win_amd64",
                        "--python-version", "3.13", "--implementation", "cp", "--abi", "cp313",
                        "-r", str(ROOT / "requirements.txt"), "colorama==0.4.6"], check=True)
    artifacts = sorted(wheels.glob("*.whl"))
    required = {}
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines() + ["colorama==0.4.6"]:
        if line.strip() and not line.startswith("#"):
            name, release = line.split("==")
            required[name.lower().replace("-", "_")] = release
    found = {}
    for wheel in artifacts:
        name, release = wheel.name.split("-")[:2]
        if name.lower().replace("-", "_") in found:
            raise ValueError("依存ライブラリが重複しています。専用のwheelフォルダーを使ってください。")
        found[name.lower().replace("-", "_")] = release
    if found != required:
        raise ValueError("必要な固定バージョンのwheel一式がありません。--downloadで取得してください。")
    with tempfile.TemporaryDirectory(prefix="python-package-") as folder:
        bundle = Path(folder) / "看護師勤務表_Python版"
        payload = bundle / "payload"
        payload.mkdir(parents=True)
        for path in ROOT.glob("*.py"):
            if path.name not in EXCLUDED_MODULES:
                shutil.copy2(path, payload / path.name)
        for dirname in ("templates", "static"):
            for path in (ROOT / dirname).rglob("*"):
                if path.is_file() and path.suffix.lower() in (STATIC if dirname == "static" else {".html"}):
                    target = payload / path.relative_to(ROOT)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, target)
        vendor = payload / "vendor"
        removed = []
        wheel_info = []
        for wheel in artifacts:
            wheel_info.append(dict(file=wheel.name, sha256=hashlib.sha256(wheel.read_bytes()).hexdigest()))
            with zipfile.ZipFile(wheel) as archive:
                for entry in archive.infolist():
                    relative = Path(entry.filename)
                    if relative.is_absolute() or ".." in relative.parts:
                        raise ValueError("wheelのパスが不正です。")
                    if entry.is_dir():
                        continue
                    if relative.suffix.lower() in NATIVE:
                        # MarkupSafeの公式_nativeフォールバックを利用。ソースの書換えはしない。
                        if "markupsafe" not in wheel.name.lower() or relative.suffix.lower() != ".pyd":
                            raise ValueError("想定外のネイティブ依存です: " + entry.filename)
                        removed.append(entry.filename)
                        continue
                    if relative.name == "RECORD":
                        continue  # 元wheelとは構成が異なる。来歴と除外一覧は別ファイルで保持。
                    target = vendor / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.read(entry))
        if not (vendor / "markupsafe/_native.py").exists():
            raise ValueError("MarkupSafeの純粋Python実装がありません。")
        (payload / "dependencies.json").write_text(json.dumps(dict(wheels=wheel_info, omitted_optional_extensions=removed,
            note="Upstream Python sources and licenses retained. Optional MarkupSafe binary acceleration omitted."), indent=2), encoding="utf-8")
        shutil.copy2(ROOT / "requirements.txt", payload / "requirements.txt")
        shutil.copy2(ROOT / "python_distribution.py", bundle / "python_distribution.py")
        shutil.copy2(ROOT / "python_manager.py", bundle / "python_manager.py")
        initial = '#! python3.14\nimport sys, pathlib, subprocess, ctypes\n'
        initial += 'try:\n    subprocess.Popen([sys.executable,"-I","-S","-B",str(pathlib.Path(__file__).with_name("python_distribution.py")),"--setup"],creationflags=0x08000000)\n'
        initial += 'except Exception as error:\n    ctypes.windll.user32.MessageBoxW(0,str(error),"看護師勤務表",16)\n'
        (bundle / "01_初回設定.pyw").write_text(initial, encoding="utf-8")
        if installer:
            add_official_installer(bundle, installer)
        (bundle / "00_最初に読む.html").write_text('<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>看護師勤務表を使い始める</title>\n<style>body{font:18px/1.8 "Yu Gothic",sans-serif;background:#f3f7f6;color:#213a3b;max-width:850px;margin:40px auto;padding:24px}main{background:white;padding:35px;border-radius:16px}h1{font-size:30px}li{margin:22px 0}strong{color:#206c5b}.note{background:#f1f6f4;padding:18px;border-radius:8px}a{color:#206c5b}</style>\n<main><p>PC内で使う看護師勤務表</p><h1>最初の設定は、画面操作だけです</h1>\n<ol><li>ZIPを<strong>「すべて展開」</strong>する。</li><li><strong>「公式Python」</strong>フォルダーの<br>python-3.14.10-amd64.exeを開き、<strong>Install</strong>を押す。<br>発行元はPython Software Foundationです。</li>\n<li><strong>「01_初回設定.pyw」</strong>を開き、<strong>「初回設定／更新する」</strong>を押す。</li><li>デスクトップの<strong>「看護師勤務表」</strong>から使う。</li></ol>\n<p class="note">旧版が開けなくても、設定画面の<strong>「以前のEXE版のデータを引き継ぐ」</strong>からコピーできます。元データは残ります。</p>\n<p>コマンド入力、pip、Gitの操作は不要です。職員情報はPC内に保存します。</p>\n<p>Windowsにブロックされた場合は、設定を変更せず、ファイル名と画面を開発者へ伝えてください。</p>\n<p>対応：Windows 11・64ビット（x64）。使用者のPCでの最終確認は別途必要です。</p>\n<p><a href="はじめに.txt">詳しい説明と、バックアップ・更新の手順</a></p></main></html>', encoding="utf-8")
        shutil.copy2(ROOT / "docs/python-install.md", bundle / "はじめに.txt")
        (bundle / "公式Pythonダウンロード.url").write_text("[InternetShortcut]\nURL=https://www.python.org/downloads/windows/\n", encoding="utf-8")
        manifest = dict(format=1, version=version, files={p.relative_to(payload).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in sorted(payload.rglob("*")) if p.is_file()})
        (bundle / "package.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        validate_bundle(bundle)
        archive_path = output / "看護師勤務表_Python版.zip"
        with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(bundle.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(bundle.parent))
        digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
        (output / (archive_path.name + ".sha256")).write_text(digest + "  " + archive_path.name + "\n", encoding="utf-8")
        print(json.dumps(dict(zip=str(archive_path), version=version, files=len(manifest["files"]), sha256=digest,
                              bytes=archive_path.stat().st_size, omitted=removed), ensure_ascii=False))
        return archive_path

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--wheels", type=Path, default=ROOT / ".runtime/python-distribution-wheels")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--installer", type=Path)
    args = parser.parse_args()
    build(args.version, args.output.resolve(), args.wheels.resolve(), args.download, args.installer)
