"""Regressions for findings rules at the launcher entry points."""

import json
import os
from unittest.mock import patch

import test_pce as launcher


class FindingsRegressions(launcher.Base):
    def setUp(self):
        super().setUp()
        self.config = self.file("rules.toml", launcher.FINDINGS_CONFIG)
        self.file("clause.txt", launcher.LIVE_CLAUSE)
        self.file("decision.md", launcher.LIVE_DECISION)
        self.file("gabarit.md", launcher.LIVE_GABARIT)
        self.enterContext(patch.dict(os.environ, PCE_FINDINGS_RULES=str(self.config)))

    def generate(self, *options, response=None):
        return launcher.run(["generate", "--backend", "fake", "--quick", "--need", "Review the change.",
                             "--out", str(self.out), *options], response)

    def audit(self):
        prompt = self.file("audited.md", "Review the change.")
        return launcher.run(["audit", "--backend", "fake", "--role", "design", "--prompt-file", str(prompt),
                             "--out", str(self.out), "--dry-run"])

    def test_body_only_manifest_records_no_rules_in_the_prompt(self):
        profile = self.profile('name = "t"\nversion = "1"\ndescription = "audit profile"\n'
                               '[[segments]]\nid = "intro"\nkind = "generated"\ninstruction = "Intro."\n'
                               '[[segments]]\nid = "bilan"\nkind = "fixed"\nfile = "clause.txt"\nraw = true\n')
        code, _, err = self.generate("--findings", "search", "--profile", str(profile), "--body-only",
                                     response=launcher.seg("intro", "Audit."))
        self.assertEqual(code, 0, err)
        run_dir = self.only_run()
        self.assertEqual((run_dir / "prompt.md").read_bytes(), b"Audit.\n")
        request = (run_dir / "request.md").read_text(encoding="utf-8")
        self.assertIn(launcher.RBLOQ, request)
        self.assertIn(launcher.R07, request)
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest["body_only"])
        self.assertEqual(manifest["findings_rules"]["missions"], ["search"])
        self.assertEqual(manifest["findings_rules"]["inserted"], {})
        self.assertEqual(manifest["findings_rules"]["already_in_profile"], [])

    def test_explicit_configuration_must_exist_and_contain_rules(self):
        self.config.unlink()
        for content, message in ((None, "findings rules configuration not found"),
                                 ("", "expected only [[rules]] entries"),
                                 ("# No rules\n", "expected only [[rules]] entries")):
            if content is not None:
                self.config.write_text(content, encoding="utf-8")
            for command in (self.audit, lambda: self.generate("--findings", "none", "--dry-run"),
                            lambda: self.generate("--findings", "search", "--dry-run")):
                with self.subTest(content=content, command=command):
                    code, _, err = command()
                    self.assertEqual(code, 2, err)
                    self.assertIn(str(self.config), err)
                    self.assertIn(message, err)
                    self.assertFalse(self.out.exists())

    def test_missing_default_configuration_stays_optional(self):
        with patch.dict(os.environ), patch.object(launcher.pce, "FINDINGS_RULES", self.dir / "missing.toml"):
            del os.environ["PCE_FINDINGS_RULES"]
            code, _, err = self.generate("--dry-run")
        self.assertEqual(code, 0, err)
        request = (self.only_run() / "request.md").read_text(encoding="utf-8")
        self.assertTrue(request.startswith("# Prompt request"), request)
        self.assertNotIn(launcher.RBLOQ, request)

    def test_qualification_with_rules_configured(self):
        trial = launcher.Qualification("test_working_cli_passes_and_audit_verdict_is_left_to_read")
        trial.debug()

    def assert_anchor_error(self, content, message):
        self.file("clause.txt", content)
        for command in (self.audit, lambda: self.generate("--findings", "search", "--dry-run")):
            with self.subTest(command=command):
                code, _, err = command()
                self.assertEqual(code, 2, err)
                self.assertIn("findings rule r-bloq", err)
                self.assertIn(message, err)
                self.assertFalse(self.out.exists())

    def test_missing_start_anchor(self):
        self.assert_anchor_error("The rule ends here.\n", "start text found 0 times, expected once")

    def test_repeated_start_anchor(self):
        self.assert_anchor_error(launcher.LIVE_CLAUSE * 2, "start text found 2 times, expected once")

    def test_missing_end_anchor(self):
        self.assert_anchor_error("ends here.\nR-BLOQ (test) continues.\n", "end text not found after the start text")
