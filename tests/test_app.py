"""Streamlit UI regression tests for the main MoodFlix flows."""

import unittest
from pathlib import Path
from unittest import mock

import streamlit as st
from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


class AppUITests(unittest.TestCase):
    def _app(self):
        at = AppTest.from_file(str(APP_PATH), default_timeout=90)
        at.run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        return at

    def test_guest_mode_works_without_supabase(self):
        with mock.patch("src.store.is_configured", return_value=False):
            at = self._app()
        captions = [caption.value for caption in at.caption]
        self.assertTrue(any("Guest mode" in value for value in captions))
        self.assertTrue(
            any("Supabase is not configured" in value for value in captions)
        )
        self.assertFalse(
            [button for button in at.sidebar.button if button.label == "Sign in"]
        )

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
        watch_buttons = [
            button
            for button in at.button
            if button.key and button.key.startswith("dialog_add_")
        ]
        self.assertEqual(len(like_buttons), 1)
        self.assertEqual(len(dislike_buttons), 1)
        self.assertEqual(len(watch_buttons), 1)
        self.assertFalse(like_buttons[0].disabled)
        self.assertFalse(dislike_buttons[0].disabled)
        self.assertFalse(watch_buttons[0].disabled)
        self.assertFalse(at.session_state["auth_prompt"])

        like_buttons[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(at.session_state["liked"], [])
        self.assertEqual(at.session_state["disliked"], [])
        self.assertEqual(at.session_state["watchlist"], [])
        self.assertTrue(at.session_state["auth_prompt"])
        warnings = [warning.value for warning in at.sidebar.warning]
        self.assertTrue(
            any("Sign in or create an account" in value for value in warnings),
            warnings,
        )
        main_warnings = [warning.value for warning in at.warning]
        self.assertTrue(
            any(
                "Sign in or create an account in the sidebar to like" in value
                for value in main_warnings
            ),
            main_warnings,
        )
        self.assertTrue(at.sidebar.expander)

    def test_signed_in_dialog_keeps_like_and_watchlist_separate(self):
        at = AppTest.from_file(str(APP_PATH), default_timeout=90)
        at.session_state["user"] = {"id": "user-1", "email": "a@example.com"}
        with (
            mock.patch("src.store.save_action"),
            mock.patch("src.store.delete_action"),
            mock.patch("src.store.load_progress", return_value={"likes": [], "passes": [], "watchlist": [], "seen": []}),
        ):
            at.run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            posters = [
                button
                for button in at.button
                if button.key and button.key.startswith("trending_open_")
            ]
            posters[0].click().run()
            self.assertFalse(at.exception, [e.value for e in at.exception])

            like_buttons = [
                button
                for button in at.button
                if button.key and button.key.startswith("dialog_like_")
            ]
            self.assertEqual(len(like_buttons), 1)
            self.assertFalse(like_buttons[0].disabled)
            like_buttons[0].click().run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            self.assertEqual(len(at.session_state["liked"]), 1)
            self.assertEqual(at.session_state["watchlist"], [])
            self.assertEqual(at.session_state["liked"], at.session_state["seen"])

            watch_buttons = [
                button
                for button in at.button
                if button.key and button.key.startswith("dialog_add_")
            ]
            watch_buttons[0].click().run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            self.assertEqual(
                at.session_state["watchlist"], at.session_state["liked"]
            )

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
            self.assertEqual(len(at.session_state["watchlist"]), 1)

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

    def test_signed_in_actions_and_history_save_to_supabase(self):
        progress = {"likes": [], "passes": [], "watchlist": [], "seen": []}
        saved = []

        def fake_sign_up(email, password):
            st.session_state.user = {"id": "user-1", "email": email}
            return True

        def fake_save_action(user_id, movie_id, action):
            saved.append((user_id, int(movie_id), action))

        with (
            mock.patch("src.store.is_configured", return_value=True),
            mock.patch("src.store.sign_up", side_effect=fake_sign_up),
            mock.patch("src.store.sign_out") as sign_out,
            mock.patch("src.store.load_progress", return_value=progress),
            mock.patch("src.store.save_action", side_effect=fake_save_action),
            mock.patch("src.store.save_actions"),
            mock.patch("src.store.delete_action"),
            mock.patch("src.store.clear_action") as clear_action,
        ):
            at = self._app()
            inputs = {field.label: field for field in at.sidebar.text_input}
            inputs["Email"].set_value("alice@example.com")
            inputs["Password"].set_value("secret1")
            create = [b for b in at.sidebar.button if b.label == "Create"][0]
            create.click().run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            self.assertEqual(at.session_state["username"], "alice@example.com")
            captions = [caption.value for caption in at.caption]
            self.assertTrue(
                any("Signed in as" in value for value in captions), captions
            )

            at.sidebar.radio[0].set_value("Discover").run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            like_buttons = [button for button in at.button if "Like" in button.label]
            self.assertTrue(like_buttons)
            like_buttons[0].click().run()
            self.assertFalse(at.exception, [e.value for e in at.exception])

            movie_id = int(at.session_state["liked"][0])
            actions = {(user, movie, action) for user, movie, action in saved}
            self.assertIn(("user-1", movie_id, "like"), actions)
            self.assertNotIn(("user-1", movie_id, "watchlist"), actions)
            self.assertIn(("user-1", movie_id, "seen"), actions)

            at.sidebar.radio[0].set_value("My Movies").run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            captions = [caption.value for caption in at.caption]
            self.assertTrue(any("1 liked movie" in value for value in captions))
            self.assertTrue(any("1 movie seen" in value for value in captions))
            clear_buttons = [
                button for button in at.button if button.label == "Clear history"
            ]
            self.assertTrue(clear_buttons)
            clear_buttons[0].click().run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            clear_action.assert_called_with("user-1", "seen")

            sign_out_buttons = [
                button for button in at.sidebar.button if button.label == "Sign out"
            ]
            self.assertTrue(sign_out_buttons)
            sign_out_buttons[0].click().run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            sign_out.assert_called()
            self.assertIsNone(at.session_state["user"])
            self.assertEqual(at.session_state["liked"], [])
            self.assertEqual(at.session_state["watchlist"], [])

            at.sidebar.radio[0].set_value("Discover").run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            like_buttons = [
                button for button in at.button if button.label == "👍 Like"
            ]
            self.assertTrue(like_buttons)
            self.assertFalse(like_buttons[0].disabled)
            like_buttons[0].click().run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            self.assertEqual(at.session_state["liked"], [])
            self.assertTrue(at.session_state["auth_prompt"])
            self.assertTrue(
                any(
                    "Sign in or create an account in the sidebar to like"
                    in warning.value
                    for warning in at.warning
                )
            )


if __name__ == "__main__":
    unittest.main()
