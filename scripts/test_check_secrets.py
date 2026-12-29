"""Run with python -m unittest discover -s scripts. No repository or index writes."""

import io
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

import check_secrets as checks


class SecretChecks(unittest.TestCase):
    def test_private_paths_and_literals(self):
        for path in ("a/.env", "c/.env.prod", ".local-data/notes.txt", "server.pem", "old.zip"):
            self.assertTrue(list(checks.findings(path, b"")))
        for value in (
            b"-----BEGIN " + b"PRIVATE KEY-----",
            b"sk-" + b"X" * 40,
            b"Authorization: " + b"Bearer " + b"X" * 40,
            b"client_secret=" + b"X" * 30,
            b"APP_" + b"ALIPAY={}",
            b"https://8." + b"8.8.8/path",
            b"mysql://user:" + b"example@db.example/app",
        ):
            self.assertTrue(list(checks.findings("app.txt", value)))

    def test_autocomplete_hints_do_not_mask_password_assignments(self):
        hints = b" :autocomplete=\"register ? 'new-password'" + b" : 'current-password'\""
        self.assertEqual(list(checks.findings("Form.vue", hints)), [])
        literal = b'password="' + b'X' * 20 + b'"'
        self.assertIn("literal credential", checks.findings("Form.vue", hints + literal))

    def test_public_examples(self):
        data = b"mysql://dev:local@127.0.0.1/dev\nhttp://192.0.2.1/"
        self.assertEqual(list(checks.findings("backend/.env.example", data)), [])

    def test_read_index_and_never_print_the_token(self):
        staged = b"ghp_" + b"Z" * 32
        stream = io.StringIO()
        with patch.object(checks, "git", side_effect=[b"sample.md\0", staged]) as git:
            with patch("sys.argv", ["check_secrets.py"]), redirect_stderr(stream):
                self.assertEqual(checks.main(), 1)
            git.assert_called_with("cat-file", "blob", ":sample.md")
        self.assertNotIn(staged.decode(), stream.getvalue())
        self.assertIn("provider token", stream.getvalue())


if __name__ == "__main__":
    unittest.main()
