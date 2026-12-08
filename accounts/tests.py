from django.contrib.auth import get_user
from django.test import TestCase
from django.urls import reverse

from accounts.models import User


class LoginTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="agent@example.com",
            password="test-pass-123",
            full_name="Agent",
            role=User.Role.AGENT,
        )

    def test_login_page_is_public(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sign in")

    def test_login_starts_a_session(self):
        response = self.client.post(
            reverse("login"),
            {"username": "agent@example.com", "password": "test-pass-123"},
        )
        self.assertRedirects(response, reverse("ticket-list"))
        self.assertTrue(get_user(self.client).is_authenticated)

    def test_login_matches_email_case_insensitively(self):
        response = self.client.post(
            reverse("login"),
            {"username": "Agent@Example.com", "password": "test-pass-123"},
        )
        self.assertRedirects(response, reverse("ticket-list"))

    def test_wrong_password_does_not_start_a_session(self):
        response = self.client.post(
            reverse("login"),
            {"username": "agent@example.com", "password": "wrong-password"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(get_user(self.client).is_authenticated)

    def test_unknown_email_does_not_start_a_session(self):
        response = self.client.post(
            reverse("login"),
            {"username": "unknown@example.com", "password": "test-pass-123"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(get_user(self.client).is_authenticated)

    def test_inactive_user_cannot_sign_in(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        response = self.client.post(
            reverse("login"),
            {"username": "agent@example.com", "password": "test-pass-123"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(get_user(self.client).is_authenticated)

    def test_logout_clears_the_session(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("login"))
        self.assertFalse(get_user(self.client).is_authenticated)

    def test_logout_rejects_get(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("logout"))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(get_user(self.client).is_authenticated)

    def test_anonymous_queue_redirects_to_login(self):
        response = self.client.get(reverse("ticket-list"))
        self.assertRedirects(response, "/login/?next=/tickets/")
