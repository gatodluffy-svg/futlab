import unittest
from scripts.pitchapi_utils import parse_metric_number


class PitchApiMetricParsingTests(unittest.TestCase):
    def test_valid_numbers_and_units(self):
        self.assertEqual(parse_metric_number({"home": "1234"}, "home"), 1234.0)
        self.assertEqual(parse_metric_number({"away": "12.5 km"}, "away"), 12.5)
        self.assertEqual(parse_metric_number({"home": "12,5 km"}, "home"), 12.5)

    def test_empty_or_malformed_values_are_unknown(self):
        for item, side in [
            ({"home": ""}, "home"),
            ({"home": "   "}, "home"),
            ({"home": None}, "home"),
            ({"home": "not available"}, "home"),
            ({"home": "NaN"}, "home"),
            ({"home": "inf"}, "home"),
            ({}, "home"),
            (None, "home"),
        ]:
            with self.subTest(item=item):
                self.assertIsNone(parse_metric_number(item, side))


if __name__ == "__main__":
    unittest.main()
