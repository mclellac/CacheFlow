"""
Unit tests for the error handler module.
"""

import unittest
import dns.exception
import requests.exceptions
from src.ui.error_handler import get_user_friendly_error


class TestErrorHandler(unittest.TestCase):
    """Tests for user-friendly error message mapping."""

    def test_get_user_friendly_error_connection_refused(self):
        """Test mapping of connection refused error."""
        err = requests.exceptions.ConnectionError(
            "Connection refused by localhost"
        )
        title, msg = get_user_friendly_error(err)
        self.assertEqual(title, "Connection Failed")
        self.assertIn("Could not connect", msg)

    def test_get_user_friendly_error_dns(self):
        """Test mapping of DNS error."""
        err = dns.exception.DNSException("The DNS query name does not exist")
        title, msg = get_user_friendly_error(err)
        self.assertEqual(title, "DNS Error")
        self.assertIn("Could not resolve", msg)

    def test_get_user_friendly_error_timeout(self):
        """Test mapping of timeout error."""
        err = requests.exceptions.Timeout("Read timed out")
        title, msg = get_user_friendly_error(err)
        self.assertEqual(title, "Connection Timed Out")
        self.assertIn("timed out", msg)

    def test_get_user_friendly_error_ssl(self):
        """Test mapping of SSL error."""
        err = requests.exceptions.SSLError("certificate verify failed")
        title, msg = get_user_friendly_error(err)
        self.assertEqual(title, "SSL/TLS Error")
        self.assertIn("security error", msg)

    def test_get_user_friendly_error_generic(self):
        """Test fallback for generic error."""
        err = Exception("Something weird happened")
        title, msg = get_user_friendly_error(err)
        self.assertEqual(title, "Unexpected Error")
        self.assertIn("Something weird happened", msg)


if __name__ == "__main__":
    unittest.main()
