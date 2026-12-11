"""Unit tests for SQLite profile, baseline, and session history persistence."""

import time
import unittest

from hugo.db import ProfileStore, SessionRecord
from hugo.identity import IdentityService, extract_name_from_speech


class TestProfileStoreAndIdentity(unittest.TestCase):
    def setUp(self) -> None:
        self.store = ProfileStore(":memory:")
        self.identity = IdentityService(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def test_create_and_lookup_user(self) -> None:
        user = self.store.create_user("Hiro", face_embedding=[0.9, 0.1, 0.0])
        self.assertEqual(user.name, "Hiro")
        fetched = self.store.get_user_by_name("hiro")
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.person_id, user.person_id)

        match = self.identity.identify(face_embedding=[0.89, 0.12, 0.0])
        self.assertTrue(match.matched)
        self.assertEqual(match.method, "face")
        self.assertEqual(match.profile.person_id, user.person_id)

    def test_onboarding_name_extraction_and_save(self) -> None:
        self.assertEqual(extract_name_from_speech("My name is Tadashi"), "Tadashi")
        self.assertEqual(extract_name_from_speech("I'm Honey Lemon"), "Honey")
        self.assertEqual(extract_name_from_speech("Hi Hugo, it is Aarav"), "Aarav")
        profile = self.identity.complete_onboarding("My name is GoGo")
        self.assertIsNotNone(profile)
        self.assertEqual(profile.name, "Gogo")
        self.assertEqual(len(self.store.list_users()), 1)

        # Common greetings must not be saved as a user's name
        self.assertIsNone(self.identity.complete_onboarding("Hello"))
        self.assertIsNone(self.identity.complete_onboarding("hi"))

    def test_save_and_fetch_session_history(self) -> None:
        user = self.store.create_user("Hiro")
        rec = SessionRecord(
            session_id="sess_001",
            person_id=user.person_id,
            started_at=time.time() - 60,
            ended_at=time.time(),
            pain_rating=4,
            satisfaction_rating=5,
            offered_lollipop=True,
            satisfaction_confirmed=True,
            summary="Offered lollipop after check-in.",
        )
        self.store.save_session(rec)
        sessions = self.store.get_user_sessions(user.person_id)
        self.assertEqual(len(sessions), 1)
        self.assertTrue(sessions[0].offered_lollipop)
        self.assertTrue(sessions[0].satisfaction_confirmed)


if __name__ == "__main__":
    unittest.main()
