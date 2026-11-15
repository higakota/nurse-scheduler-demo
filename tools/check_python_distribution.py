"""Python配布ZIPの隔離環境での検証。実データを使わない。"""
import argparse
import hashlib
import http.cookiejar
import json
import re
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import uuid
import zipfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def check(archive_path, output, python_executable=None):
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    home = output / "isolated-home"
    python = str(python_executable or getattr(sys, "_base_executable", sys.executable))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with zipfile.ZipFile(archive_path) as archive:
        for name in archive.namelist():
            path = Path(name)
            if path.is_absolute() or ".." in path.parts or ":" in name:
                raise ValueError("ZIPのパスが不正です。")
            if name.endswith("/公式Python/python-3.14.10-amd64.exe"):
                from tools.build_python_distribution import OFFICIAL_SHA256
                if hashlib.sha256(archive.read(name)).hexdigest() != OFFICIAL_SHA256:
                    raise ValueError("公式インストーラーのハッシュ不一致")
                continue
            if path.suffix.lower() in (".exe", ".pyd", ".dll", ".sqlite3", ".xlsx", ".vbs", ".ps1"):
                raise ValueError("配布対象外のファイルが含まれています。")
        if archive.testzip():
            raise ValueError("ZIPが破損しています。")
        archive.extractall(output / "extracted")
    bundle = output / "extracted/看護師勤務表_Python版"
    manifest = json.loads((bundle / "package.json").read_text(encoding="utf-8"))
    original_version = manifest["version"]
    entry = bundle / "python_distribution.py"
    def invoke(script, *args):
        result = subprocess.run([python, "-I", "-S", "-B", str(script), "--home", str(home), *args],
                                capture_output=True, timeout=150, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            raise RuntimeError((result.stdout + result.stderr).decode("utf-8", errors="replace"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    base = f"http://127.0.0.1:{port}"
    def get(path):
        with opener.open(base + path, timeout=30) as response:
            assert response.status == 200, path
            return response.read().decode("utf-8")
    report = {}
    try:
        invoke(entry, "--install", "--no-shortcuts", "--port", str(port))
        report["fresh_install"] = True
        report["stdlib_python_with_site_disabled"] = True
        report["native_dependency_files_absent"] = True
        database = home / "data/staff.sqlite3"
        get("/staff")
        with closing(sqlite3.connect(database)) as db:
            assert db.execute("SELECT COUNT(*) FROM staff").fetchone()[0] == 0
        report["fresh_database_empty"] = True
        body = get("/staff")
        csrf = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', body).group(1)
        payload = urllib.parse.urlencode(dict(csrf_token=csrf, name="看護サンプル", role="nurse", employment="full")).encode()
        with opener.open(urllib.request.Request(base + "/staff", data=payload), timeout=30) as response:
            assert "看護サンプル" in response.read().decode()
        routes = ["/?month=2026-11", "/doctors?month=2026-11", "/monthly?month=2026-11",
                  "/coverage?month=2026-11", "/leave-history?month=2026-11",
                  "/help?month=2026-11", "/schedule?month=2026-11",
                  "/backup?month=2026-11"]
        for route in routes:
            get(route)
        report["routes_checked"] = routes
        assert list((home / "data/backups/automatic").glob("*.sqlite3"))
        report["automatic_backup_after_save"] = True
        first_pid = json.loads(get("/health"))["pid"]
        invoke(entry, "--launch", "--no-browser")
        assert json.loads(get("/health"))["pid"] == first_pid
        report["repeated_launch_reuses_process"] = True
        manifest["version"] = original_version + ".test2"
        (bundle / "package.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        invoke(entry, "--install", "--no-shortcuts")
        assert json.loads(get("/health"))["version"] == manifest["version"]
        assert "看護サンプル" in get("/staff")
        report["update_preserves_staff"] = True
        # 開発用の隔離環境に限りショートカット作成を抑止して復帰処理を確認。
        rollback_code = "import sys;sys.path.insert(0,sys.argv[1]);import python_distribution as d;d.create_shortcuts=lambda home:None;d.rollback(__import__('pathlib').Path(sys.argv[2]))"
        result = subprocess.run([python, "-I", "-S", "-B", "-c", rollback_code,
                                 str(home / "versions" / manifest["version"]), str(home)],
                                capture_output=True, timeout=150)
        if result.returncode:
            raise RuntimeError(result.stderr.decode(errors="replace"))
        assert json.loads(get("/health"))["version"] == original_version
        assert "看護サンプル" in get("/staff")
        report["rollback_preserves_staff"] = True
        assert list((home / "data/backups").glob("before_update_*.sqlite3"))
        report["before_update_backup"] = True
        invoke(entry, "--stop")
        report["stop"] = True
        report["scope"] = "同じWindows PCの隔離した保存先で確認。使用者のWindows 11 PCでSmart App Control有効状態の確認は未実施。"
        report["zip_sha256"] = hashlib.sha256(archive_path.read_bytes()).hexdigest()
        report["version"] = original_version
        (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
    finally:
        if (home / "installation.json").exists():
            invoke(entry, "--stop")
    return report

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", type=Path, default=ROOT / "dist/看護師勤務表_Python版.zip")
    parser.add_argument("--python", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / ".runtime" / ("python-distribution-check-" + uuid.uuid4().hex[:8]))
    args = parser.parse_args()
    check(args.zip.resolve(), args.output, args.python)
