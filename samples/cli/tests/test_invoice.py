import unittest

from invoice import invoice, line_total, top

ROWS = [{"customer": "a", "country": "US", "item": "x", "qty": 2, "price": 10.0}]


class InvoiceTests(unittest.TestCase):
    def test_line_total(self):
        self.assertEqual(line_total(ROWS[0]), 20.0)

    def test_small_order_pays_shipping(self):
        self.assertEqual(invoice(ROWS, "a")["total"], 28.9)

    def test_top(self):
        self.assertEqual(top(ROWS, 1), [("a", 20.0)])
