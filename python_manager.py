"""初回設定・終了・データ移行の、PC内だけで開く管理画面。Tcl/Tkは使用しない。"""
import html
import json
import secrets
import threading
import time
import urllib.parse
import webbrowser
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import python_distribution as runtime

def matches(value, secret):
    return secrets.compare_digest(value.encode("utf-8"), secret.encode("ascii"))

STYLE = "body{font:17px/1.7 'Yu Gothic',sans-serif;margin:40px auto;padding:20px;max-width:850px;background:#f3f7f6;color:#213a3b}section{background:white;border:1px solid #d4e4df;border-radius:14px;padding:26px;margin:20px 0}h1{font-size:28px}h2{font-size:21px}button,.button{font:inherit;background:#206c5b;color:white;padding:12px 20px;border:0;border-radius:8px;text-decoration:none;display:inline-block;cursor:pointer}form{margin:15px 0}.message{background:#e5f2ec;padding:18px}.error{background:#fff0ec}label{display:block;margin:12px 0}small{color:#526a67}code{overflow-wrap:anywhere}"

class ManagerServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, home, bundle=None, port=5050, shortcuts=True, legacy_source=None):
        super().__init__(("127.0.0.1", 0), ManagerHandler)
        self.home = Path(home)
        self.bundle = Path(bundle) if bundle else None
        self.app_port = port
        self.shortcuts = shortcuts
        self.legacy_source = legacy_source
        self.secret = secrets.token_urlsafe(32)
        self.last_used = time.monotonic()
        self.operation = threading.Lock()

    @property
    def origin(self):
        return f"http://127.0.0.1:{self.server_port}"

    @property
    def start_url(self):
        return self.origin + "/?access=" + self.secret

    def perform(self, action, confirmed=False):
        with self.operation:
            if action == "install" and self.bundle:
                return runtime.install(self.bundle, self.home, self.app_port, shortcuts=self.shortcuts)
            if action == "launch":
                with runtime.lock(self.home):
                    runtime.launch(self.home, browser=False)
                return "起動しました。下の「勤務表を開く」から使えます。"
            if action == "stop":
                with runtime.lock(self.home):
                    runtime.stop(self.home, runtime.state(self.home)["port"])
                return "勤務表アプリを終了しました。"
            if action == "open-data":
                import os
                os.startfile(self.home / "data")
                return "保存場所を開きました。"
            if action in ("rollback", "migrate") and not confirmed:
                raise ValueError("確認欄にチェックを入れてください。")
            if action == "rollback":
                # この環境で初回設定時に選択したショートカット方針を保つ。
                runtime.rollback(self.home, shortcuts=self.shortcuts)
                return "アプリを前の版に戻しました。勤務データは保持しています。"
            if action == "migrate":
                return runtime.migrate_legacy(self.home, self.legacy_source)
            raise ValueError("この操作はできません。")

    def page(self, message="", error=False):
        escape = html.escape
        saved = runtime.state(self.home)
        csrf = '<input type="hidden" name="csrf_token" value="' + self.secret + '">'
        def form(action, title, confirmation=None):
            checked = ('<label><input type="checkbox" name="confirm" value="yes" required> ' + confirmation + '</label>') if confirmation else ""
            return '<form method="post" action="/action">' + csrf + '<input type="hidden" name="action" value="' + action + '">' + checked + '<button>' + title + '</button></form>'
        body = '<p>看護師勤務表・PC内の設定</p><h1>' + ("初回設定・更新" if self.bundle else "勤務表の管理") + '</h1>'
        body += '<p>コマンド入力やセキュリティ設定の変更は必要ありません。</p>'
        if message:
            body += '<p role="status" class="message' + (" error" if error else "") + '">' + escape(message) + '</p>'
        if self.bundle:
            body += '<section><h2>このPCで使えるようにする</h2><p>勤務データを残してアプリを設定・更新します。完了まで数十秒かかる場合があります。</p>'
            body += form("install", "初回設定／更新する") + '</section>'
        if saved:
            app_url = f'http://127.0.0.1:{saved["port"]}/'
            body += '<section><h2>勤務表を使う</h2><p>使用する版：' + escape(saved["current"]) + '</p>'
            body += '<p><a class="button" href="' + app_url + '" target="_blank" rel="noopener noreferrer">勤務表を開く →</a></p>'
            body += '<small>まだ起動していない場合は「起動する」を押してください。</small>'
            body += form("launch", "起動する") + form("stop", "保存してからアプリを終了する") + '</section>'
            body += '<section><h2>以前のEXE版のデータを引き継ぐ</h2><p>以前のNurseScheduler.exeを起動せずに、このPC内の保存データをコピーします。元データは残します。</p>'
            body += form("migrate", "以前のEXE版のデータを引き継ぐ", "旧版の編集を終了しました。移行先に入力がある場合は上書きしません。")
            body += '<small>旧版データが見つからない場合や移行先に入力がある場合は、勤務表内の「バックアップ・復元」を使います。</small></section>'
            body += '<section><h2>保存場所・更新前への復帰</h2><p><code>' + escape(str(self.home)) + '</code></p>'
            body += form("open-data", "保存場所を開く")
            if saved.get("previous"):
                body += form("rollback", "アプリを前の版に戻す", "編集中の内容を保存しました。勤務データは巻き戻しません。")
            body += '</section>'
        body += '<section><h2>終わるとき</h2><p>この設定画面を閉じるだけでは、勤務表アプリは終了しません。上の終了ボタンを使ってください。</p>'
        body += form("close", "この設定画面のサーバーを終了する") + '</section>'
        body += '<small>設定画面は30分操作がないと終了します。デスクトップの「看護師勤務表の管理」から開き直せます。Windowsにブロックされた場合は設定を変えず、開発者へ連絡してください。</small>'
        return '<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>看護師勤務表の設定</title><style>' + STYLE + '</style><main>' + body + '</main></html>'

class ManagerHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # 起動URLのアクセス用トークンや入力情報を記録しない。

    def send(self, status, body="", extra=None):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def host_ok(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def authenticated(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            return matches(cookie["NurseManager" + str(self.server.server_port)].value, self.server.secret)
        except (KeyError, ValueError, CookieError):
            return False

    def do_GET(self):
        if not self.host_ok():
            self.send(403, "このPCの設定画面から開いてください。"); return
        parsed = urllib.parse.urlsplit(self.path)
        access = urllib.parse.parse_qs(parsed.query).get("access", [""])[0]
        if parsed.path == "/" and matches(access, self.server.secret):
            self.send(303, extra={"Location": "/", "Set-Cookie": "NurseManager" + str(self.server.server_port) + "=" + self.server.secret + "; HttpOnly; SameSite=Strict; Path=/"})
            return
        if not self.authenticated():
            self.send(403, "デスクトップの管理画面から開き直してください。"); return
        if parsed.path != "/":
            self.send(404); return
        self.server.last_used = time.monotonic()
        self.send(200, self.server.page())

    def do_POST(self):
        if not self.host_ok() or not self.authenticated() or self.headers.get("Origin") != self.server.origin:
            self.send(403); return
        if self.path != "/action" or self.headers.get("Content-Type", "").split(";")[0] != "application/x-www-form-urlencoded":
            self.send(400); return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send(400); return
        if not 0 < size <= 4096:
            self.send(413); return
        try:
            fields = urllib.parse.parse_qs(self.rfile.read(size).decode("utf-8"))
        except UnicodeDecodeError:
            self.send(400); return
        if not matches(fields.get("csrf_token", [""])[0], self.server.secret):
            self.send(403); return
        self.server.last_used = time.monotonic()
        action = fields.get("action", [""])[0]
        if action == "close":
            self.send(200, '<meta charset="utf-8"><p>設定画面のサーバーを終了しました。このタブを閉じてください。</p>')
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        try:
            message = self.server.perform(action, confirmed=fields.get("confirm", [""])[0] == "yes")
            self.send(200, self.server.page(message))
        except Exception as error:
            self.server.home.mkdir(parents=True, exist_ok=True)
            import traceback
            (self.server.home / "operation-error.log").write_text(traceback.format_exc(), encoding="utf-8")
            self.send(400, self.server.page(str(error), error=True))

def open_manager(home, bundle=None, port=5050):
    server = ManagerServer(home, bundle=bundle, port=port)
    def idle_check():
        while not stopped.wait(10):
            if time.monotonic() - server.last_used > 1800 and not server.operation.locked():
                server.shutdown()
                return
    stopped = threading.Event()
    watcher = threading.Thread(target=idle_check, daemon=True)
    watcher.start()
    try:
        webbrowser.open(server.start_url)
        server.serve_forever(poll_interval=.25)
    finally:
        stopped.set()
        server.server_close()
