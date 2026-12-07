import unittest

from autopilot.inference_policy import InferenceMeasurement, recommend


class InferencePolicyTests(unittest.TestCase):
    def setUp(self):
        self.cpu = InferenceMeasurement("cpu", 8, 10, True)

    def test_prefers_faster_verified_gpu(self):
        a = InferenceMeasurement("directml:0", 4, 7, True, 4)
        b = InferenceMeasurement("directml:1", 3, 5, True, 2)
        self.assertEqual(recommend(self.cpu, [a, b]), "directml:1")

    def test_rejects_unverified_gpu(self):
        a = InferenceMeasurement("directml:0", 1, 2, True, 0)
        b = InferenceMeasurement("directml:1", 1, 2, False, 4)
        self.assertEqual(recommend(self.cpu, [a, b]), "cpu")

    def test_rejects_small_gain_or_invalid_measurement(self):
        a = InferenceMeasurement("directml:0", 7, 9, True, 4)
        b = InferenceMeasurement("directml:1", 1, float("nan"), True, 4)
        c = InferenceMeasurement("directml:2", 5, 3, True, 4)
        self.assertEqual(recommend(self.cpu, [a, b, c]), "cpu")

    def test_invalid_baseline(self):
        self.assertEqual(recommend(InferenceMeasurement("cpu", 0, 0, True), []), "cpu")
