import unittest

from procure_iq.core.registry import Registry


class RegistryTests(unittest.TestCase):
    def test_explicit_registration_and_selection(self):
        registry = Registry[str]()
        registry.register("naive", lambda: "naive implementation")
        registry.register("gbm", lambda: "gbm implementation")
        self.assertEqual(registry.names, ("gbm", "naive"))
        self.assertEqual(registry.create("gbm"), "gbm implementation")

    def test_missing_registration_fails_closed(self):
        with self.assertRaises(LookupError):
            Registry[str]().create("not_registered")

    def test_duplicate_registration_rejected(self):
        registry = Registry[str]()
        registry.register("same", lambda: "first")
        with self.assertRaises(ValueError):
            registry.register("same", lambda: "second")
