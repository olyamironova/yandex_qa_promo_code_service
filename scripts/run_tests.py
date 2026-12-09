"""Run unittest suites and publish per-test Markdown to GitHub's job summary."""
import argparse
from collections import Counter
from dataclasses import dataclass, field
import html
import os
from pathlib import Path
import platform
from time import perf_counter
import unittest


@dataclass
class TestRow:
    name: str
    status: str = 'NOT_FINISHED'
    elapsed: float = 0.0
    started: float | None = None
    details: list[tuple[str, str]] = field(default_factory=list)
    subtests: list[tuple[str, str]] = field(default_factory=list)


class ReportResult(unittest.TextTestResult):
    """Keep normal unittest semantics and aggregate subtest failures per method."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.rows: dict[str, TestRow] = {}

    def row(self, test) -> TestRow:
        parent = getattr(test, 'test_case', test)
        name = parent.id()
        return self.rows.setdefault(name, TestRow(name))

    def startTest(self, test):
        self.row(test).started = perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        row = self.row(test)
        # unittest does not call addSuccess when one parameter case is skipped.
        if row.status == 'NOT_FINISHED' and row.subtests:
            row.status = 'PASSED' if any(status == 'PASSED' for _, status in row.subtests) else 'SKIPPED'
        if row.started is not None:
            row.elapsed = perf_counter() - row.started
        super().stopTest(test)

    def addSuccess(self, test):
        self.row(test).status = 'PASSED'
        super().addSuccess(test)

    def record_error(self, test, err, status):
        row = self.row(test)
        if row.status != 'ERROR':
            row.status = status
        row.details.append((test.id(), self._exc_info_to_string(err, test)))

    def addFailure(self, test, err):
        self.record_error(test, err, 'FAILED')
        super().addFailure(test, err)

    def addError(self, test, err):
        self.record_error(test, err, 'ERROR')
        super().addError(test, err)

    def addSubTest(self, test, subtest, err):
        status = 'PASSED'
        if err is not None:
            status = 'FAILED' if issubclass(err[0], test.failureException) else 'ERROR'
            self.record_error(subtest, err, status)
        self.row(test).subtests.append((subtest.id(), status))
        super().addSubTest(test, subtest, err)

    def addSkip(self, test, reason):
        row = self.row(test)
        if getattr(test, 'test_case', None) is not None:
            row.subtests.append((test.id(), 'SKIPPED'))
        else:
            row.status = 'SKIPPED'
        row.details.append((test.id(), reason))
        super().addSkip(test, reason)

    def addExpectedFailure(self, test, err):
        self.record_error(test, err, 'XFAIL')
        super().addExpectedFailure(test, err)

    def addUnexpectedSuccess(self, test):
        self.row(test).status = 'XPASS'
        self.row(test).details.append((test.id(), 'Expected failure unexpectedly passed.'))
        super().addUnexpectedSuccess(test)


def escape_cell(value: str) -> str:
    return html.escape(value).replace('|', '&#124;').replace('\n', ' ')


def status_label(status: str) -> str:
    icon = {'PASSED': '✅', 'FAILED': '❌', 'ERROR': '❌', 'SKIPPED': '⏭️',
            'XFAIL': '🟡', 'XPASS': '❌', 'NOT_FINISHED': '⚠️'}[status]
    return f'{icon} {status}'


def render_summary(result: ReportResult, title: str) -> str:
    """Render methods separately from parameter cases, escaping failure text."""
    rows = list(result.rows.values())
    counts = Counter(row.status for row in rows)
    lines = [f'## {escape_cell(title)} — Python {platform.python_version()}', '']
    if not rows:
        return '\n'.join(lines + ['❌ Тесты не найдены. Проверьте конфигурацию запуска.', ''])
    lines += [f'Методов запущено: **{result.testsRun}**. ' + '; '.join(
        f'{status_label(status)}: **{count}**' for status, count in sorted(counts.items())),
        '', '| Тест | Статус | Время, с |', '| --- | --- | ---: |']
    for row in rows:
        lines.append(f'| <code>{escape_cell(row.name)}</code> | '
                     f'{status_label(row.status)} | {row.elapsed:.3f} |')
    cases = [case for row in rows for case in row.subtests]
    if cases:
        lines += ['', '<details>', f'<summary>Параметризованные случаи: {len(cases)}</summary>',
                  '', '| Случай | Статус |', '| --- | --- |']
        lines += [f'| <code>{escape_cell(name)}</code> | {status_label(status)} |'
                  for name, status in cases]
        lines += ['', '</details>']
    for row in rows:
        if row.details:
            lines += ['', '<details>', f'<summary>Подробности: {escape_cell(row.name)}</summary>', '']
            for name, detail in row.details:
                lines += [f'<b>{escape_cell(name)}</b>', '', f'<pre>{html.escape(detail)}</pre>', '']
            lines += ['</details>']
    return '\n'.join(lines) + '\n\n'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', nargs='+', required=True, help='unittest module names')
    parser.add_argument('--title', default='Tests')
    parser.add_argument('--summary-file', type=Path, help='Optional local Markdown report')
    args = parser.parse_args(argv)
    suite = unittest.defaultTestLoader.loadTestsFromNames(args.suite)
    result = unittest.TextTestRunner(verbosity=2, resultclass=ReportResult).run(suite)
    summary = render_summary(result, args.title)
    if args.summary_file is not None:
        args.summary_file.parent.mkdir(parents=True, exist_ok=True)
        args.summary_file.write_text(summary, encoding='utf-8')
    if path := os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(path, 'a', encoding='utf-8') as stream:
            stream.write(summary)
    if not result.rows:
        return 2
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
