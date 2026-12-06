"""Initial interface for test-summary regression tests."""
import unittest

class ReportResult(unittest.TextTestResult):
    pass

def render_summary(result, title):
    raise NotImplementedError

def main(argv=None):
    raise NotImplementedError
