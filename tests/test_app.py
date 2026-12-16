"""Streamlit UI regression tests for the main MoodFlix flows."""

import tempfile
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from src import db

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


class AppUITests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._original_path = db.DB_PATH
        db.DB_PATH = Path(self._tmp.name) / "moodflix.db"
        self.addCleanup(setattr, db, "DB_PATH", self._original_path)

    def _app(self):
        at = AppTest.from_file(str(APP_PATH), default_timeout=90)
        at.run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        return at

    def _sign_up(self, at, username="Alice", password="secret1"):
        inputs = {field.label: field for field in at.sidebar.text_input}
        inputs["Choose a username"].set_value(username)
        inputs["Choose a password (6+ characters)"].set_value(password)
        inputs["Confirm password"].set_value(password)
        buttons = [button for button in at.sidebar.button if button.label == "Create account"]
        self.assertTrue(buttons)
        buttons[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])

    def test_guest_never_writes_database(self):
        at = self._app()
        self.assertFalse(db.DB_PATH.exists())

        at.sidebar.radio[0].set_value("Discover").run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertFalse(db.DB_PATH.exists())

        like_buttons = [button for button in at.button if "Like" in button.label]
        self.assertTrue(like_buttons)
        like_buttons[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertFalse(db.DB_PATH.exists())

    def test_home_posters_have_no_quick_like_and_details_has_actions(self):
        at = self._app()
        self.assertFalse(
            any(
                "Like" in button.label or "Dislike" in button.label
                for button in at.button
            )
        )

        posters = [
            button
            for button in at.button
            if button.key and button.key.startswith("trending_open_")
        ]
        self.assertTrue(posters)
        posters[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])

        like_buttons = [
            button
            for button in at.button
            if button.key and button.key.startswith("dialog_like_")
        ]
        dislike_buttons = [
            button
            for button in at.button
            if button.key and button.key.startswith("dialog_dislike_")
        ]
        self.assertEqual(len(like_buttons), 1)
        self.assertEqual(len(dislike_buttons), 1)

        like_buttons[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(len(at.session_state["liked"]), 1)
        self.assertEqual(at.session_state["liked"], at.session_state["watchlist"])
        self.assertEqual(at.session_state["liked"], at.session_state["seen"])
        self.assertFalse(db.DB_PATH.exists())

        posters = [
            button
            for button in at.button
            if button.key and button.key.startswith("trending_open_")
        ]
        posters[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        dislike_buttons = [
            button
            for button in at.button
            if button.key and button.key.startswith("dialog_dislike_")
        ]
        dislike_buttons[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(at.session_state["liked"], [])
        self.assertEqual(len(at.session_state["disliked"]), 1)
        self.assertEqual(at.session_state["watchlist"], [])

    def test_home_rows_and_mood_shortcut(self):
        at = self._app()
        headers = [header.value for header in at.subheader]
        for expected in ("Browse by mood", "Trending now", "Top rated", "You may like"):
            self.assertIn(expected, headers)
        self.assertTrue(any("Starter picks" in caption.value for caption in at.caption))

        sad_button = [button for button in at.button if button.label.endswith("Sad")]
        self.assertTrue(sad_button)
        sad_button[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(at.sidebar.radio[0].value, "Discover")
        mood_radio = [radio for radio in at.radio if radio.label == "How are you feeling?"][0]
        self.assertEqual(mood_radio.value, "Sad")

    def test_search_sorting(self):
        at = self._app()
        at.sidebar.radio[0].set_value("Search").run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(
            at.selectbox[0].options,
            ["Most popular", "Highest rated", "Newest", "Title A–Z"],
        )
        at.selectbox[0].set_value("Highest rated").run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertTrue(
            any("sorted by Highest rated" in block.value for block in at.markdown)
        )

    def test_account_persists_lists_and_login_restores_them(self):
        at = self._app()
        self._sign_up(at)
        self.assertEqual(at.session_state["username"], "Alice")
        self.assertTrue(db.DB_PATH.exists())

        user = db.authenticate_user("Alice", "secret1")
        self.assertIsNotNone(user)

        at.sidebar.radio[0].set_value("Discover").run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        like_buttons = [button for button in at.button if "Like" in button.label]
        self.assertTrue(like_buttons)
        like_buttons[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])

        saved = db.get_user_state(user["id"])
        self.assertEqual(len(saved["liked"]), 1)
        self.assertEqual(saved["liked"], saved["watchlist"])
        self.assertEqual(saved["liked"], saved["seen"])

        at.sidebar.radio[0].set_value("My Movies").run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        captions = [caption.value for caption in at.caption]
        self.assertTrue(any("1 saved movie" in caption for caption in captions))
        self.assertTrue(any("1 liked movie" in caption for caption in captions))
        self.assertTrue(any("1 movie seen" in caption for caption in captions))

        clear_buttons = [button for button in at.button if button.label == "Clear history"]
        self.assertTrue(clear_buttons)
        clear_buttons[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(db.get_user_state(user["id"])["seen"], [])

        logout_buttons = [button for button in at.sidebar.button if button.label == "Log out"]
        self.assertTrue(logout_buttons)
        logout_buttons[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertIsNone(at.session_state["user_id"])
        self.assertEqual(at.session_state["liked"], [])
        self.assertEqual(at.session_state["watchlist"], [])

        login_inputs = {field.label: field for field in at.sidebar.text_input}
        login_inputs["Username"].set_value("Alice")
        login_inputs["Password"].set_value("secret1")
        login_buttons = [button for button in at.sidebar.button if button.label == "Log in"]
        self.assertTrue(login_buttons)
        login_buttons[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(at.session_state["username"], "Alice")
        self.assertEqual(at.session_state["liked"], saved["liked"])
        self.assertEqual(at.session_state["watchlist"], saved["watchlist"])


if __name__ == "__main__":
    unittest.main()
