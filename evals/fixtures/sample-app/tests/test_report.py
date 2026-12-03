import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import report  # noqa: E402


class ReportTest(unittest.TestCase):
    def test_format_result(self):
        self.assertEqual(report.format_result(5), "Result: 5")


if __name__ == "__main__":
    unittest.main()
