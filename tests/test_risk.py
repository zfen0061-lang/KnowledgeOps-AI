from unittest import TestCase
from ktem.research.risk import analyze, review, scenarios

D = [f"2025-01-0{i}" for i in range(1, 7)]


class TestRisk(TestCase):
    def test_episode(self):
        r = analyze(D, [1, 1.2, 1.2, 0.9, 1, 1.2])
        self.assertAlmostEqual(r["drawdown"], -25)
        self.assertEqual(r["longest"], 2)
        self.assertEqual(
            r["episode"], dict(peak=D[2], bottom=D[3], recovered=D[5], sessions=2)
        )

    def test_unrecovered(self):
        r = analyze(D, [0.95, 0.93, 0.9, 0.8, 0.8, 0.83])
        self.assertEqual(r["episode"]["peak"], "期初")
        self.assertIsNone(r["episode"]["recovered"])
        self.assertAlmostEqual(r["worst5"]["gain"], -20)
        self.assertEqual(r["longest"], 6)

    def test_cash(self):
        r = scenarios(D, [2, 2, 1, 1, 1, 1.2])[2]
        self.assertAlmostEqual(r["gain"], 10)
        self.assertAlmostEqual(r["drawdown"], -100 / 3)
        self.assertEqual(r["worst5"]["start"], D[1])

    def test_flat(self):
        r = analyze(D[:2], [1, 1])
        self.assertIsNone(r["episode"])
        self.assertIsNone(r["worst5"])

    def test_invalid(self):
        for dates, nav in [
            ([], []),
            (D, [1]),
            (D, [float("nan")] * 6),
            (D[::-1], [1] * 6),
            ([D[0]] * 6, [1] * 6),
        ]:
            with self.assertRaises(ValueError):
                analyze(dates, nav)
        with self.assertRaises(ValueError):
            review({"schema": "v2"})
