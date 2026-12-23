import unittest

from app import Store


class StoreTests(unittest.TestCase):
    def test_add_and_list(self):
        store = Store()
        store.add("a")
        self.assertEqual([t["title"] for t in store.list()], ["a"])

    def test_blank_title_is_refused(self):
        with self.assertRaises(ValueError):
            Store().add("  ")

    def test_finish(self):
        store = Store()
        store.add("a")
        self.assertTrue(store.finish(1, True)["done"])
