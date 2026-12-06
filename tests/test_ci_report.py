"""Validate reporting against deliberately failing isolated fixture suites."""
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from scripts.run_tests import ReportResult, main, render_summary


def run_fixture(case):
    return unittest.TextTestRunner(stream=io.StringIO(), resultclass=ReportResult).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(case))


class ReportTests(unittest.TestCase):
    def test_pass_and_failure_are_listed_separately(self):
        class Fixture(unittest.TestCase):
            def test_pass(self): pass
            def test_fail(self): self.fail('expected fixture failure')
        result = run_fixture(Fixture)
        self.assertEqual(sorted(row.status for row in result.rows.values()), ['FAILED', 'PASSED'])
        self.assertFalse(result.wasSuccessful())
        text = render_summary(result, 'Sample')
        self.assertIn('test_pass', text)
        self.assertIn('test_fail', text)
        self.assertIn('expected fixture failure', text)

    def test_error_and_skip_are_distinct(self):
        class Fixture(unittest.TestCase):
            def test_error(self): raise RuntimeError('fixture exception')
            @unittest.skip('fixture skip')
            def test_skip(self): pass
        result = run_fixture(Fixture)
        self.assertEqual(sorted(row.status for row in result.rows.values()), ['ERROR', 'SKIPPED'])
        self.assertIn('fixture skip', render_summary(result, 'Sample'))

    def test_failed_subtest_marks_parent_failed(self):
        class Fixture(unittest.TestCase):
            def test_cases(self):
                for value in [0, 1]:
                    with self.subTest(value=value): self.assertEqual(value, 0)
        result = run_fixture(Fixture)
        row = next(iter(result.rows.values()))
        self.assertEqual(row.status, 'FAILED')
        self.assertEqual([status for _, status in row.subtests], ['PASSED', 'FAILED'])
        self.assertIn('value=1', render_summary(result, 'Sample'))

    def test_skipped_subtest_is_shown_without_skipping_parent(self):
        class Fixture(unittest.TestCase):
            def test_cases(self):
                with self.subTest(value=0): self.skipTest('one case skipped')
                with self.subTest(value=1): self.assertTrue(True)
        result = run_fixture(Fixture)
        row = next(iter(result.rows.values()))
        self.assertEqual(row.status, 'PASSED')
        self.assertEqual([status for _, status in row.subtests], ['SKIPPED', 'PASSED'])
        self.assertIn('one case skipped', render_summary(result, 'Sample'))

    def test_expected_failure_and_unexpected_success(self):
        class Fixture(unittest.TestCase):
            @unittest.expectedFailure
            def test_expected(self): self.fail('known failure')
            @unittest.expectedFailure
            def test_unexpected(self): pass
        result = run_fixture(Fixture)
        self.assertEqual(sorted(row.status for row in result.rows.values()), ['XFAIL', 'XPASS'])
        self.assertFalse(result.wasSuccessful())

    def test_class_fixture_error_is_not_lost(self):
        class Fixture(unittest.TestCase):
            @classmethod
            def setUpClass(cls): raise RuntimeError('setup failed')
            def test_unreached(self): pass
        result = run_fixture(Fixture)
        self.assertEqual(result.testsRun, 0)
        self.assertEqual(next(iter(result.rows.values())).status, 'ERROR')
        text = render_summary(result, 'Sample')
        self.assertIn('setUpClass', text)
        self.assertIn('setup failed', text)

    def test_report_escapes_markup(self):
        class Fixture(unittest.TestCase):
            def test_fail(self): self.fail('</pre><script>unsafe</script> | text')
        text = render_summary(run_fixture(Fixture), 'A | <title>')
        self.assertNotIn('<script>', text)
        self.assertNotIn('<title>', text)
        self.assertIn('&lt;script&gt;', text)
        self.assertIn('&#124;', text)

    def test_cli_writes_summary_and_fails_for_a_failed_test(self):
        class Fixture(unittest.TestCase):
            def test_fail(self): self.fail('intentional negative control')
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'summary.md'
            suite = unittest.defaultTestLoader.loadTestsFromTestCase(Fixture)
            with patch.object(unittest.defaultTestLoader, 'loadTestsFromNames', return_value=suite), \
                    patch.dict(os.environ, {'GITHUB_STEP_SUMMARY': str(path)}), \
                    patch('sys.stderr', io.StringIO()):
                code = main(['--suite', 'fixture', '--title', 'Negative control'])
            self.assertEqual(code, 1)
            text = path.read_text()
            self.assertIn('test_fail', text)
            self.assertIn('FAILED', text)
            self.assertIn('intentional negative control', text)

    def test_empty_suite_is_not_reported_as_success(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'summary.md'
            with patch.object(unittest.defaultTestLoader, 'loadTestsFromNames', return_value=unittest.TestSuite()), \
                    patch.dict(os.environ, {'GITHUB_STEP_SUMMARY': str(path)}), \
                    patch('sys.stderr', io.StringIO()):
                code = main(['--suite', 'fixture'])
            self.assertEqual(code, 2)
            self.assertIn('Тесты не найдены', path.read_text())


    def test_all_parameter_cases_skipped(self):
        class Fixture(unittest.TestCase):
            def test_cases(self):
                for value in [0, 1]:
                    with self.subTest(value=value): self.skipTest('not applicable')
        result = run_fixture(Fixture)
        self.assertTrue(result.wasSuccessful())
        self.assertEqual(next(iter(result.rows.values())).status, 'SKIPPED')
