import tempfile
import unittest
from pathlib import Path

from src import db


class AccountDatabaseTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._original_path = db.DB_PATH
        db.DB_PATH = Path(self._tmp.name) / "moodflix.db"
        self.addCleanup(setattr, db, "DB_PATH", self._original_path)

    def test_create_validation_and_case_insensitive_username(self):
        user = db.create_user("  Alice  ", "secret1")
        self.assertEqual(user["username"], "Alice")
        self.assertEqual(db.authenticate_user("alice", "secret1")["id"], user["id"])
        with self.assertRaisesRegex(ValueError, "already taken"):
            db.create_user("ALICE", "another1")
        with self.assertRaisesRegex(ValueError, "Enter a username"):
            db.create_user("   ", "secret1")
        with self.assertRaisesRegex(ValueError, "at least 6"):
            db.create_user("bob", "123")
        with self.assertRaisesRegex(ValueError, "at least 2"):
            db.create_user("x", "secret1")

    def test_authentication_rejects_bad_credentials(self):
        db.create_user("Alice", "secret1")
        self.assertIsNone(db.authenticate_user("Alice", "wrong-password"))
        self.assertIsNone(db.authenticate_user("Nobody", "secret1"))
        self.assertIsNone(db.authenticate_user("", "secret1"))
        self.assertIsNone(db.authenticate_user("Alice", ""))

    def test_password_is_not_stored_in_plain_text(self):
        db.create_user("Alice", "secret1")
        raw = db.DB_PATH.read_bytes()
        self.assertNotIn(b"secret1", raw)
        state = db.get_user_state(1)
        self.assertEqual(
            state,
            {"liked": [], "disliked": [], "watchlist": [], "seen": []},
        )

    def test_save_replaces_lists_and_isolates_accounts(self):
        alice = db.create_user("Alice", "secret1")
        bob = db.create_user("Bob", "secret2")
        self.assertTrue(
            db.save_user_state(
                alice["id"],
                liked=[1, 2, 2, "bad"],
                disliked=[3],
                watchlist=[4],
                seen=[5],
            )
        )
        self.assertEqual(
            db.get_user_state(alice["id"]),
            {
                "liked": [1, 2],
                "disliked": [3],
                "watchlist": [4],
                "seen": [5],
            },
        )
        self.assertTrue(db.save_user_state(alice["id"], liked=[2]))
        self.assertEqual(
            db.get_user_state(alice["id"]),
            {"liked": [2], "disliked": [], "watchlist": [], "seen": []},
        )
        self.assertEqual(
            db.get_user_state(bob["id"]),
            {"liked": [], "disliked": [], "watchlist": [], "seen": []},
        )
        self.assertFalse(db.save_user_state(9999, liked=[1]))

    def test_delete_user_removes_account_and_rows(self):
        user = db.create_user("Alice", "secret1")
        db.save_user_state(user["id"], liked=[1], watchlist=[2])
        self.assertTrue(db.delete_user(user["id"]))
        self.assertFalse(db.delete_user(user["id"]))
        self.assertIsNone(db.authenticate_user("Alice", "secret1"))
        self.assertEqual(
            db.get_user_state(user["id"]),
            {"liked": [], "disliked": [], "watchlist": [], "seen": []},
        )


if __name__ == "__main__":
    unittest.main()
