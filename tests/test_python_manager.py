import http.cookiejar
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import patch

from python_manager import ManagerServer

class PythonManagerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "home"
        self.server = ManagerServer(self.home, bundle=Path(self.temp.name), shortcuts=False)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def login(self):
        with self.opener.open(self.server.start_url) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.geturl(), self.server.origin + "/")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(response.headers["Referrer-Policy"], "same-origin")
            self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
            return response.read().decode("utf-8")

    def post(self, fields, origin=None, host=None):
        headers = {"Origin": origin or self.server.origin, "Content-Type": "application/x-www-form-urlencoded"}
        if host:
            headers["Host"] = host
        request = urllib.request.Request(self.server.origin + "/action", data=urllib.parse.urlencode(fields).encode(), headers=headers)
        return self.opener.open(request)

    def test_requires_access_secret(self):
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.opener.open(self.server.origin + "/")
        self.assertEqual(error.exception.code, 403)

    def test_bootstrap_removes_secret_from_address_bar(self):
        body = self.login()
        self.assertIn("初回設定／更新する", body)
        self.assertNotIn("<script", body)

    def test_rejects_dns_rebinding_host(self):
        self.login()
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.opener.open(urllib.request.Request(self.server.origin + "/", headers={"Host": "attacker.invalid"}))
        self.assertEqual(error.exception.code, 403)

    def test_rejects_other_origin_even_with_token(self):
        self.login()
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.post(dict(action="install", csrf_token=self.server.secret), origin="https://attacker.invalid")
        self.assertEqual(error.exception.code, 403)

    def test_rejects_missing_or_wrong_csrf(self):
        self.login()
        for token in ("", "wrong"):
            with self.subTest(token=token), self.assertRaises(urllib.error.HTTPError) as error:
                self.post(dict(action="install", csrf_token=token))
            self.assertEqual(error.exception.code, 403)

    def test_setup_button_calls_installer_without_shell(self):
        self.login()
        with patch("python_manager.runtime.install", return_value="設定完了") as install:
            with self.post(dict(action="install", csrf_token=self.server.secret)) as response:
                self.assertIn("設定完了", response.read().decode("utf-8"))
        install.assert_called_once_with(self.server.bundle, self.home, 5050, shortcuts=False)

    def test_migration_requires_confirmation(self):
        self.login()
        with patch("python_manager.runtime.migrate_legacy") as migration:
            with self.assertRaises(urllib.error.HTTPError) as error:
                self.post(dict(action="migrate", csrf_token=self.server.secret))
            self.assertEqual(error.exception.code, 400)
            migration.assert_not_called()

    def test_unknown_action_is_rejected(self):
        self.login()
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.post(dict(action="run-command", csrf_token=self.server.secret))
        self.assertEqual(error.exception.code, 400)

    def test_body_size_is_limited(self):
        self.login()
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.post(dict(action="install", csrf_token=self.server.secret, extra="a" * 5000))
        self.assertEqual(error.exception.code, 413)

if __name__ == "__main__":
    unittest.main()
