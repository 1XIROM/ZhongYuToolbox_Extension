import base64
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import bootstrap
import cloudnotes
import pipeline


@unittest.skipUnless(os.name == "nt", "Windows DPAPI integration")
class FirstRunTests(unittest.TestCase):
    ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ORIGIN = "https://school.example.test"

    def fake_environment(self):
        clean = {key: value for key, value in os.environ.items() if not key.upper().startswith("MIX_")}
        clean["MIX_CLOUD_API_ORIGIN"] = self.ORIGIN
        return patch.dict(os.environ, clean, clear=True)

    def fixture(self, folder="Codex"):
        claims = base64.urlsafe_b64encode(json.dumps({"sub": "test-user", "exp": int(time.time()) + 3600}).encode()).decode()
        token = "header." + claims.rstrip("=") + ".signature"
        paths = []

        def request(url, method, body, headers, **kwargs):
            self.assertTrue(url.startswith(self.ORIGIN + "/"))
            path = url.removeprefix(self.ORIGIN)
            paths.append((method, path))
            if path == "/api/TokenAuth/Login":
                self.assertEqual(method, "POST")
                self.assertEqual(json.loads(body)["password"], "test-password")
                return cloudnotes.pack({"success": True, "result": {"roleType": 1, "accessToken": token}})
            self.assertEqual((method, path), ("GET", "/CloudNotes/api/Notes/GetAll"))
            self.assertEqual(headers["Authorization"], "Bearer " + token)
            notes = [{"fileId": "folder-id", "parentId": "0", "type": "0", "fileName": folder}]
            data = cloudnotes.codec(json.dumps({"userId": "test-user", "noteList": notes}), alphabet=self.ALPHABET)
            return cloudnotes.pack({"code": 0, "data": data})

        return request, paths

    def test_setup_and_reopen_without_codec_env_or_relogin(self):
        request, paths = self.fixture()
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as st:
            state = Path(td)
            st.enter_context(patch.object(pipeline, "STATE", state))
            # Do not let this host's private model-keys.local.toml change the
            # isolated first-run fixture's expected folder list.
            st.enter_context(patch.object(pipeline.model_config, "configured_routes", return_value=({}, [])))
            st.enter_context(self.fake_environment())
            st.enter_context(patch.object(cloudnotes, "request", side_effect=request))
            local = st.enter_context(patch.object(pipeline, "check_local"))
            st.enter_context(patch("builtins.input", side_effect=["1", "y", "test-account"]))
            st.enter_context(patch.object(pipeline.getpass, "getpass", side_effect=[self.ALPHABET, "test-password"]))
            output = st.enter_context(contextlib.redirect_stdout(io.StringIO()))
            self.assertEqual(pipeline.main(["--setup"]), 0)
            encrypted = (state / "account.dpapi").read_bytes()
            self.assertNotIn(self.ALPHABET.encode(), encrypted)
            self.assertNotIn(b"test-password", encrypted)
            self.assertEqual(pipeline.main(["--check"]), 0)
            self.assertEqual([call.args[1] for call in local.call_args_list], [["codex"], ["codex"]])
            self.assertIn("0 条题目笔记", output.getvalue())
            self.assertEqual([method for method, _ in paths], ["POST", "GET", "GET"])

    def test_setup_does_not_replace_account_on_missing_folder(self):
        request, paths = self.fixture("Wrong folder")
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as st:
            state = Path(td)
            account = state / "account.dpapi"
            account.write_bytes(b"existing settings")
            st.enter_context(patch.object(pipeline, "STATE", state))
            # Keep host-local model routes from changing this fixture's expected folder list.
            st.enter_context(patch.object(pipeline.model_config, "configured_routes", return_value=({}, [])))
            st.enter_context(self.fake_environment())
            st.enter_context(patch.object(cloudnotes, "request", side_effect=request))
            st.enter_context(patch.object(pipeline, "check_local"))
            st.enter_context(patch("builtins.input", side_effect=["1", "y", "test-account"]))
            st.enter_context(patch.object(pipeline.getpass, "getpass", side_effect=[self.ALPHABET, "test-password"]))
            st.enter_context(contextlib.redirect_stdout(io.StringIO()))
            st.enter_context(contextlib.redirect_stderr(io.StringIO()))
            self.assertEqual(pipeline.main(["--setup"]), 2)
            self.assertEqual(account.read_bytes(), b"existing settings")
            self.assertEqual([method for method, _ in paths], ["POST", "GET"])

    def test_workbuddy_setup_preserves_saved_mixed_routes(self):
        request, _ = self.fixture("WorkBuddy")
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as st:
            state = Path(td)
            account = state / "account.dpapi"
            cloudnotes.save_secret(account, {"origin": self.ORIGIN, "routes": ["deepseek", "workbuddy"],
                                             "dsEngine": "api"})
            st.enter_context(patch.object(pipeline, "STATE", state))
            st.enter_context(self.fake_environment())
            st.enter_context(patch.object(cloudnotes, "request", side_effect=request))
            local = st.enter_context(patch.object(pipeline, "check_local"))
            st.enter_context(patch("builtins.input", side_effect=["y", "test-account"]))
            st.enter_context(patch.object(pipeline.getpass, "getpass", side_effect=[self.ALPHABET, "test-password"]))
            st.enter_context(contextlib.redirect_stdout(io.StringIO()))
            self.assertEqual(pipeline.main(["--route", "workbuddy", "--setup"]), 0)
            self.assertEqual(local.call_args.args[1], ["workbuddy"])
            secret = cloudnotes.CloudNotes(account).secret
            self.assertEqual(secret["routes"], ["deepseek"])
            self.assertEqual(secret["dsEngine"], "api")

    def test_setup_refuses_echoing_sensitive_input(self):
        import getpass
        import warnings

        def fallback(prompt):
            warnings.warn("input may echo", getpass.GetPassWarning)
            self.fail("Should not reach echoing input")

        with patch.object(getpass, "getpass", side_effect=fallback):
            with self.assertRaises(cloudnotes.AuthError):
                pipeline.read_hidden("Secret: ")

    def test_only_selected_cli_is_used_and_ready_venv_is_reused(self):
        args = type("Options", (), {})()
        with (patch.object(pipeline.shutil, "which", return_value="node.exe"),
              patch("answer_pipeline.latex.find_chrome", return_value="chrome.exe"),
              patch.object(pipeline, "program", return_value="codex.cmd") as program,
              patch.object(pipeline, "run_worker") as run):
            run.return_value.returncode = 0
            pipeline.check_local(args, ["codex"])
            program.assert_called_once_with("codex")
        with (patch.object(bootstrap, "usable", return_value=True),
              patch.object(bootstrap.subprocess, "run") as run):
            self.assertEqual(bootstrap.prepare(Path("fixture")), Path("fixture/.venv/Scripts/python.exe"))
            run.assert_not_called()

    def test_broken_venv_is_recreated_from_the_running_python(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            python = root / ".venv" / "Scripts" / "python.exe"
            python.parent.mkdir(parents=True)
            python.write_bytes(b"stale launcher")
            with (patch.object(bootstrap, "low_integrity_python", return_value=False),
                  patch.object(bootstrap, "usable", side_effect=[False, True]),
                  patch.object(bootstrap, "DEPENDENCY_PROBE", "import sys"),
                  patch.object(bootstrap.subprocess, "run") as run):
                self.assertEqual(bootstrap.prepare(root), python)
            run.assert_called_once_with(
                [bootstrap.sys.executable, "-Im", "venv", str(root / ".venv")], check=True)
