import unittest
from datetime import date
from unittest.mock import Mock, patch

from ktem.research.screen import evaluate, periods, render

END = "2025-09-30"
CODE = "600519.SH"


def sample():
    return {
        END: ["2025-10-30", "", ["110", "20", "1", None, "60"]],
        "2024-09-30": ["2024-10-30", "", ["100", "20"]],
    }


class ScreenTests(unittest.TestCase):
    def test_matching_period_and_inclusive_bounds(self):
        self.assertEqual(periods(date(2025, 10, 1))[0], END)
        self.assertEqual(evaluate(sample(), END, 10, 0, 60, True)[0], "通过")
        self.assertEqual(evaluate(sample(), END, 10.001, 0, 60, True)[0], "未通过")

    def test_incomplete_or_unusable_base(self):
        for value in ("0", "-1", None, "NaN"):
            rows = sample()
            rows["2024-09-30"][2][1] = value
            self.assertEqual(evaluate(rows, END, 10, 0, 60, True)[0], "待核实")
        self.assertEqual(evaluate(sample(), "2025-06-30", 10, 0, 60, True)[0], "待核实")

    def test_optional_cash_and_debt(self):
        rows = sample()
        rows[END][2][2] = "0"
        self.assertEqual(evaluate(rows, END, 10, 0, 60, True)[0], "未通过")
        self.assertEqual(evaluate(rows, END, 10, 0, 60, False)[0], "通过")
        self.assertEqual(evaluate(rows, END, 10, 0, 59, False)[0], "未通过")

    def test_partial_failure_and_source(self):
        feed = Mock(notes=["缓存"])
        feed.company.side_effect = [ValueError(), sample()]
        html = render(feed, {"002594.SZ": "<x>", CODE: "公司"}, END, 10, 0, 60, True)
        for token in ("1 / 2", "待核实", "缓存", "SH600519", "&lt;x&gt;"):
            self.assertIn(token, html)

    def test_panel_callback_and_invalidation(self):
        import gradio as gr
        from ktem.research.dashboard import panel

        tab = Mock()
        with gr.Blocks() as app:
            tab._app.user_id = gr.State(1)
            panel(tab, True)
        handler = next(
            f for f in app.fns.values() if f.fn and f.fn.__name__ == "apply_screen"
        )
        with patch("ktem.research.dashboard.Feeds") as feeds:
            feeds.return_value.stocks.return_value = {CODE: ["公司", ""]}
            feeds.return_value.company.return_value = sample()
            feeds.return_value.notes = []
            self.assertIn("1 / 1", handler.fn(1, [CODE], END, 10, 0, 60, True))
        reset = next(
            f for f in app.fns.values() if f != handler and f.outputs == handler.outputs
        )
        self.assertEqual(reset.fn(), "")
        self.assertEqual(len(reset.targets), 6)
