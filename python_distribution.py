"""公式Pythonから起動する配布版。セキュリティ設定は変更しない。"""
import argparse
import ctypes
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
import webbrowser
from contextlib import contextmanager, closing
from datetime import datetime
from pathlib import Path, PurePosixPath

VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z._-]{0,79}")
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)

def default_home():
    return Path(os.environ["LOCALAPPDATA"]) / "NurseSchedulerPython"

def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)

@contextmanager
def lock(home):
    home.mkdir(parents=True, exist_ok=True)
    with (home / "operation.lock").open("a+b") as file:
        if file.tell() == 0:
            file.write(b"0"); file.flush()
        file.seek(0)
        import msvcrt
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError("起動・更新の処理中です。少し待ってください。") from error
        try:
            yield
        finally:
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)

def valid_version(value):
    if not isinstance(value, str) or not VERSION.fullmatch(value) or value.endswith("."):
        raise ValueError("版番号が不正です。")
    return value

def state(home):
    path = home / "installation.json"
    if not path.exists():
        return None
    saved = json.loads(path.read_text(encoding="utf-8"))
    valid_version(saved["current"])
    if saved.get("previous"):
        valid_version(saved["previous"])
    if type(saved["port"]) is not int or not 1024 <= saved["port"] <= 65535:
        raise ValueError("ポート番号が不正です。")
    return saved

def token(home):
    path = home / "owner"
    if not path.exists():
        path.write_text(secrets.token_hex(24), encoding="ascii")
    return path.read_text(encoding="ascii")

def health(port):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/health", timeout=1) as response:
            return json.load(response)
    except Exception:
        return None

def owned(home, info):
    record = home / "server.json"
    return bool(info and record.exists() and info.get("app") == "nurse-scheduler"
                and info.get("owner") == token(home)
                and info.get("pid") == json.loads(record.read_text())["pid"])

def stop(home, port):
    info = health(port)
    if info is None:
        return
    if not owned(home, info):
        raise RuntimeError("別のアプリが同じポートで動いています。そのアプリを閉じてください。")
    os.kill(info["pid"], signal.SIGTERM)
    for _ in range(100):
        if health(port) is None:
            return
        time.sleep(.1)
    raise RuntimeError("終了を確認できませんでした。更新を中止しました。")

def backup(home):
    database = home / "data/staff.sqlite3"
    if not database.exists():
        return None
    target = home / "data/backups" / ("before_update_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".sqlite3")
    target.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(database, timeout=15)
    dest = sqlite3.connect(target)
    try:
        source.backup(dest)
    finally:
        source.close(); dest.close()
    return target

def code_path(home, saved):
    return home / "versions" / valid_version(saved["current"])

def prepare_imports(code):
    sys.path.insert(0, str(code))
    sys.path.insert(0, str(code / "vendor"))

def self_check(code):
    prepare_imports(code)
    from markupsafe import _escape_inner
    if _escape_inner.__module__ != "markupsafe._native":
        raise RuntimeError("純粋なPython版のMarkupSafeではありません。")
    with tempfile.TemporaryDirectory() as folder:
        os.environ["NURSE_SCHEDULER_DATABASE"] = str(Path(folder) / "check.sqlite3")
        from app import app
        app.config.update(TESTING=True, AUTO_BACKUP_ENABLED=False, DATABASE=os.environ["NURSE_SCHEDULER_DATABASE"])
        from flask import url_for
        with app.test_request_context():
            paths = [url_for(name) for name in ("index", "staff_settings", "monthly_settings", "doctor_import", "coverage_settings", "leave_history", "help_availability", "schedule", "manual_schedule", "data_backup")]
        client = app.test_client()
        for path in paths + ["/static/style.css"]:
            if client.get(path, follow_redirects=True).status_code != 200:
                raise RuntimeError("起動確認に失敗しました: " + path)


def serve(code, home, port):
    prepare_imports(code)
    data = home / "data"
    data.mkdir(parents=True, exist_ok=True)
    os.environ["NURSE_SCHEDULER_DATABASE"] = str(data / "staff.sqlite3")
    saved = state(home)
    os.environ["NURSE_SCHEDULER_OWNER"] = token(home)
    os.environ["NURSE_SCHEDULER_VERSION"] = saved["current"]
    from automatic_backup import backup_database
    backup_database(data / "staff.sqlite3", "start")
    from app import app
    from werkzeug.serving import make_server
    make_server("127.0.0.1", port, app, threaded=True).serve_forever()

def launch(home, browser=True):
    saved = state(home)
    if not saved:
        raise RuntimeError("先に初回設定を実行してください。")
    port = saved["port"]
    info = health(port)
    if info and (not owned(home, info) or info.get("version") != saved["current"]):
        raise RuntimeError("別のアプリや版が起動しています。先に終了してください。")
    if not info:
        data = home / "data"
        data.mkdir(parents=True, exist_ok=True)
        entry = code_path(home, saved) / "python_distribution.py"
        with (data / "server.log").open("ab") as log:
            process = subprocess.Popen([sys.executable, "-I", "-S", "-B", str(entry), "--serve", "--home", str(home)],
                                       cwd=home, stdout=log, stderr=log, creationflags=FLAGS)
        write_json(home / "server.json", {"pid": process.pid})
        for _ in range(150):
            info = health(port)
            if owned(home, info) and info.get("version") == saved["current"]:
                break
            if process.poll() is not None:
                break
            time.sleep(.2)
        if not owned(home, info) or info.get("version") != saved["current"]:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
            raise RuntimeError("起動できませんでした。data/server.logを確認してください。セキュリティ設定は変更せず、開発者へ連絡してください。")
    if browser:
        webbrowser.open(f"http://127.0.0.1:{port}/")

def validate_bundle(bundle):
    manifest = json.loads((bundle / "package.json").read_text(encoding="utf-8"))
    if manifest.get("format") != 1 or not isinstance(manifest.get("files"), dict):
        raise ValueError("配布ファイルの形式が不正です。")
    valid_version(manifest["version"])
    payload = bundle / "payload"
    expected = manifest["files"]
    actual = {p.relative_to(payload).as_posix() for p in payload.rglob("*") if p.is_file()}
    if not expected or actual != set(expected):
        raise ValueError("配布ファイルの構成が一致しません。ZIPをもう一度展開してください。")
    for name, digest in expected.items():
        relative = PurePosixPath(name)
        if relative.is_absolute() or any(part in (".", "..") for part in relative.parts) or ":" in name or "\\" in name:
            raise ValueError("配布ファイルのパスが不正です。")
        path = payload / name
        if path.is_symlink() or not path.resolve().is_relative_to(payload.resolve()):
            raise ValueError("配布ファイルにリンクが含まれています。")
        if path.suffix.lower() in (".exe", ".dll", ".pyd", ".so", ".vbs", ".ps1", ".sqlite3", ".xlsx"):
            raise ValueError("配布対象外のファイルが含まれています。")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("配布ファイルのチェックサムが一致しません。")
    return manifest

def activate(home, next_state, start=True):
    old = state(home)
    port = (old or next_state)["port"]
    stop(home, port)
    backup(home)
    write_json(home / "installation.json", next_state)
    if not start:
        return
    try:
        launch(home, browser=False)
    except Exception:
        stop(home, next_state["port"])
        if old:
            write_json(home / "installation.json", old)
            launch(home, browser=False)
        else:
            (home / "installation.json").unlink(missing_ok=True)
        raise

def install(bundle, home, port=5050, shortcuts=True, start=True):
    manifest = validate_bundle(bundle)
    version = manifest["version"]
    with lock(home):
        old = state(home)
        if old:
            port = old["port"]
        versions = home / "versions"
        versions.mkdir(exist_ok=True)
        destination = versions / version
        if destination.exists():
            if (destination / ".package.json").read_text(encoding="utf-8") != json.dumps(manifest, ensure_ascii=False):
                raise ValueError("同じ版番号で内容の違う更新はできません。開発者へ連絡してください。")
        else:
            with tempfile.TemporaryDirectory(prefix=".stage-", dir=versions) as folder:
                staging = Path(folder) / "app"
                shutil.copytree(bundle / "payload", staging)
                result = subprocess.run([sys.executable, "-I", "-S", "-B", str(staging / "python_distribution.py"), "--self-check"],
                                        capture_output=True, timeout=120, creationflags=FLAGS)
                if result.returncode:
                    (home / "setup-check.log").write_bytes(result.stdout + result.stderr)
                    raise RuntimeError("起動前の確認に失敗しました。setup-check.logを開発者へ渡してください。")
                (staging / ".package.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
                staging.rename(destination)
        previous = old["current"] if old and old["current"] != version else (old or {}).get("previous")
        activate(home, dict(current=version, previous=previous, port=port), start=start)
        write_entry_points(home)
        warning = ""
        if shortcuts:
            try:
                create_shortcuts(home)
            except Exception:
                (home / "shortcut-error.log").write_text(traceback.format_exc(), encoding="utf-8")
                warning = "\nショートカットを作れませんでした。保存先の「勤務表を開く.pyw」から開けます。"
        return "設定が完了しました。勤務データはこのPC内に保存します。" + warning

def rollback(home, shortcuts=True):
    with lock(home):
        old = state(home)
        if not old or not old.get("previous"):
            raise RuntimeError("戻せる前の版はありません。")
        activate(home, dict(current=old["previous"], previous=old["current"], port=old["port"]))
        if shortcuts:
            try:
                create_shortcuts(home)
            except Exception:
                (home / "shortcut-error.log").write_text(traceback.format_exc(), encoding="utf-8")

def create_shortcuts(home, desktop=None):
    # WindowsのCOM APIで作成。PowerShellやVBS、実行ポリシー変更は使わない。
    from ctypes import wintypes
    from uuid import UUID
    GUID = ctypes.c_byte * 16
    def guid(value):
        return GUID.from_buffer_copy(UUID(value).bytes_le)
    ole = ctypes.OleDLL("ole32")
    ole.CoInitializeEx(None, 2)
    def method(pointer, index, restype, *args):
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *args)(table[index])
    desktop_id = guid("B4BFCC3A-DB2C-424C-B029-7FE99A87C641")
    desktop_buffer = ctypes.c_void_p()
    shell = ctypes.OleDLL("shell32")
    try:
        if desktop is None:
            shell.SHGetKnownFolderPath(ctypes.byref(desktop_id), 0, None, ctypes.byref(desktop_buffer))
            desktop = Path(ctypes.wstring_at(desktop_buffer))
        exe = Path(sys.executable).with_name("pythonw.exe")
        if not exe.exists():
            exe = Path(sys.executable)
        entry = code_path(home, state(home)) / "python_distribution.py"
        for title, extra in (("看護師勤務表", "--launch"), ("看護師勤務表の管理", "--manage")):
            link = ctypes.c_void_p()
            persist = ctypes.c_void_p()
            try:
                ole.CoCreateInstance(ctypes.byref(guid("00021401-0000-0000-C000-000000000046")), None, 1,
                                     ctypes.byref(guid("000214F9-0000-0000-C000-000000000046")), ctypes.byref(link))
                method(link, 20, ctypes.HRESULT, wintypes.LPCWSTR)(link, str(exe))
                method(link, 11, ctypes.HRESULT, wintypes.LPCWSTR)(link, f'-I -S -B "{entry}" --home "{home}" {extra}')
                method(link, 9, ctypes.HRESULT, wintypes.LPCWSTR)(link, str(home))
                method(link, 17, ctypes.HRESULT, wintypes.LPCWSTR, ctypes.c_int)(link, str(entry.parent / "static/app-icon.ico"), 0)
                method(link, 0, ctypes.HRESULT, ctypes.c_void_p, ctypes.c_void_p)(link, ctypes.byref(guid("0000010B-0000-0000-C000-000000000046")), ctypes.byref(persist))
                method(persist, 6, ctypes.HRESULT, wintypes.LPCWSTR, wintypes.BOOL)(persist, str(desktop / (title + ".lnk")), True)
            finally:
                if persist.value:
                    method(persist, 2, ctypes.c_ulong)(persist)
                if link.value:
                    method(link, 2, ctypes.c_ulong)(link)
    finally:
        if desktop_buffer.value:
            ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
            ole.CoTaskMemFree(desktop_buffer)
        ole.CoUninitialize()


def legacy_database():
    return Path(os.environ["LOCALAPPDATA"]) / "NurseScheduler/data/staff.sqlite3"

def database_has_rows(path):
    if not path.exists():
        return False
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)) as db:
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
            escaped = table.replace('"', '""')
            if db.execute('SELECT 1 FROM "' + escaped + '" LIMIT 1').fetchone():
                return True
        return False


def migrate_legacy(home, source=None, restart=True):
    """明示した旧版DBを読取専用でコピー。元DBは変更せず、入力済みの移行先は保護する。"""
    source = (source or legacy_database()).resolve()
    if not source.is_file():
        raise ValueError("以前の保存データが見つかりません。バックアップから復元する場合は勤務表画面の「バックアップ・復元」を使ってください。")
    with lock(home):
        saved = state(home)
        if not saved:
            raise ValueError("先に初回設定を完了してください。")
        target = home / "data/staff.sqlite3"
        if source == target.resolve():
            raise ValueError("移行元と移行先が同じです。")
        was_running = owned(home, health(saved["port"]))
        stop(home, saved["port"])
        old_payload = target.read_bytes() if target.exists() else None
        replaced = False
        try:
            if database_has_rows(target):
                raise ValueError("この版に入力済みデータがあるため上書きしていません。勤務表画面の「バックアップ・復元」で内容を確認して移行してください。")
            with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=15)) as db, closing(sqlite3.connect(":memory:")) as memory:
                db.backup(memory)
                snapshot = memory.serialize()
            # スキーマや制約を既存の復元処理で検査。コピーするのは整合性を確認した元DBそのもの。
            prepare_imports(code_path(home, saved))
            from data_backup import validated_backup
            validated_backup(snapshot)
            backup(home)
            folder = home / "data/backups"
            folder.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            (folder / ("legacy_import_" + stamp + ".sqlite3")).write_bytes(snapshot)
            temporary = target.with_suffix(".migration.tmp")
            try:
                temporary.write_bytes(snapshot)
                temporary.replace(target)
                replaced = True
            finally:
                temporary.unlink(missing_ok=True)
            if restart:
                launch(home, browser=False)
        except Exception:
            if replaced:
                if old_payload is None:
                    target.unlink(missing_ok=True)
                else:
                    target.write_bytes(old_payload)
            if was_running and restart:
                launch(home, browser=False)
            raise
    return "以前のスタッフ・全月の入力・保存済み勤務表を引き継ぎました。元データも残しています。"

def write_entry_points(home):
    """ショートカットを作れなくても、画面操作だけで開ける入口を残す。"""
    for filename, action in (("勤務表を開く.pyw", "--launch"), ("勤務表の管理.pyw", "--manage")):
        code = '#! python3.14\nimport json, pathlib, re, subprocess, sys, ctypes\n'
        code += 'home = pathlib.Path(__file__).resolve().parent\n'
        code += 'try:\n'
        code += '    version = json.loads((home / "installation.json").read_text(encoding="utf-8"))["current"]\n'
        code += '    if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z._-]{0,79}",version) or version.endswith("."): raise ValueError("Invalid version")\n'
        code += '    subprocess.Popen([sys.executable,"-I","-S","-B",str(home/"versions"/version/"python_distribution.py"),"--home",str(home),' + repr(action) + '],creationflags=0x08000000)\n'
        code += 'except Exception as error:\n    ctypes.windll.user32.MessageBoxW(0,str(error),"看護師勤務表",16)\n'
        (home / filename).write_text(code, encoding="utf-8")

def gui(args, home):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from python_manager import open_manager
    open_manager(home, bundle=Path(__file__).parent if args.setup else None, port=args.port)


def main():
    parser = argparse.ArgumentParser()
    for name in ("setup", "install", "launch", "serve", "manage", "stop", "self-check"):
        parser.add_argument("--" + name, action="store_true")
    parser.add_argument("--home", type=Path)
    parser.add_argument("--port", type=int, default=5050)
    parser.add_argument("--no-shortcuts", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if sys.version_info[:2] not in ((3, 13), (3, 14)):
        raise RuntimeError("同梱の公式Python 3.14を入れてから初回設定を開いてください。コマンド入力は不要です。")
    if args.self_check:
        self_check(Path(__file__).parent); return
    home = (args.home or default_home()).resolve()
    if args.serve:
        saved = state(home)
        serve(code_path(home, saved), home, saved["port"]); return
    if args.install:
        print(install(Path(__file__).parent, home, args.port, not args.no_shortcuts)); return
    if args.launch:
        with lock(home):
            launch(home, browser=not args.no_browser)
        return
    if args.stop:
        with lock(home):
            stop(home, state(home)["port"])
        return
    gui(args, home)

if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        if "--self-check" in sys.argv or "--install" in sys.argv or "--serve" in sys.argv:
            traceback.print_exc()
        else:
            ctypes.windll.user32.MessageBoxW(0, str(error), "看護師勤務表", 16)
        sys.exit(1)
