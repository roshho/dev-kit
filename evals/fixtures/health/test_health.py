import unittest

from health import payload


class HealthTest(unittest.TestCase):
    def test_preserves_status(self):
        self.assertEqual(payload()["status"], "ok")
