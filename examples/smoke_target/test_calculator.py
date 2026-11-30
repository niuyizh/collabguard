import unittest

import calculator


class ExistingBehaviorTest(unittest.TestCase):
    def test_add(self) -> None:
        self.assertEqual(calculator.add(2, 3), 5)


if __name__ == "__main__":
    unittest.main()
