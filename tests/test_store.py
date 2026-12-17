"""Tests for the Supabase store helpers."""

import unittest
from unittest import mock

from src import store


class FakeQuery:
    def __init__(self, rows):
        self.rows = rows

    def select(self, *args):
        return self

    def eq(self, *args):
        return self

    def order(self, *args):
        return self

    def upsert(self, rows, on_conflict=None):
        self.upserted = rows
        return self

    def execute(self):
        return mock.Mock(data=self.rows)


class FakeClient:
    def __init__(self, rows):
        self.rows = rows
        self.query = None

    def table(self, name):
        self.query = FakeQuery(self.rows)
        return self.query


class StoreTests(unittest.TestCase):
    def test_actions_include_seen(self):
        self.assertEqual(store.ACTION_SEEN, "seen")

    def test_load_progress_groups_every_action(self):
        rows = [
            {"movie_id": 1, "action": "like", "created_at": "2024-01-01"},
            {"movie_id": 2, "action": "pass", "created_at": "2024-01-02"},
            {"movie_id": 3, "action": "watchlist", "created_at": "2024-01-03"},
            {"movie_id": 4, "action": "seen", "created_at": "2024-01-04"},
        ]
        fake = FakeClient(rows)
        with mock.patch.object(store, "client", return_value=fake):
            progress = store.load_progress("user-1")
        self.assertEqual(
            progress,
            {"likes": [1], "passes": [2], "watchlist": [3], "seen": [4]},
        )

    def test_save_actions_sends_one_batch_with_unique_ids(self):
        fake = FakeClient([])
        with mock.patch.object(store, "client", return_value=fake):
            store.save_actions("user-1", [7, 7, 8], store.ACTION_SEEN)
        self.assertEqual(
            fake.query.upserted,
            [
                {"user_id": "user-1", "movie_id": 7, "action": "seen"},
                {"user_id": "user-1", "movie_id": 8, "action": "seen"},
            ],
        )

    def test_save_actions_skips_empty_list(self):
        fake = FakeClient([])
        with mock.patch.object(store, "client", return_value=fake):
            store.save_actions("user-1", [], store.ACTION_SEEN)
        self.assertIsNone(fake.query)


if __name__ == "__main__":
    unittest.main()
