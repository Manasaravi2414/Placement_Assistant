import unittest
from unittest.mock import patch

from placement_assistant import auth


class AuthTests(unittest.TestCase):
    def test_password_hash_is_salted_and_verified(self):
        with patch.object(auth, "PASSWORD_ITERATIONS", 100_000):
            salt_a, hash_a, iterations = auth.hash_password("correct horse battery")
            salt_b, hash_b, _ = auth.hash_password("correct horse battery")

        self.assertNotEqual(salt_a, salt_b)
        self.assertNotEqual(hash_a, hash_b)
        self.assertEqual(iterations, 100_000)
        self.assertTrue(auth.verify_password(
            "correct horse battery",
            {
                "password_salt": salt_a,
                "password_hash": hash_a,
                "password_iterations": iterations,
            },
        ))

    def test_rejects_short_or_whitespace_padded_passwords(self):
        with self.assertRaisesRegex(ValueError, "at least 12"):
            auth.hash_password("too short")
        with self.assertRaisesRegex(ValueError, "whitespace"):
            auth.hash_password(" padded password ")


if __name__ == "__main__":
    unittest.main()
