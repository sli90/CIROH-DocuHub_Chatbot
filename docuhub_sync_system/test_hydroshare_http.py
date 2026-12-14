"""Exercise the real Requests/hsclient integration without external requests."""
import io
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import hydroshare_sync


@unittest.skipIf(hydroshare_sync.requests is None, "requests is optional")
class HydroShareHTTPTests(unittest.TestCase):
    def response(self, body=b"{}", status=200):
        response = hydroshare_sync.requests.Response()
        response.status_code = status
        response._content = body
        return response

    def test_default_and_explicit_timeouts_reach_http_and_https_transports(self):
        with hydroshare_sync._http_session(None) as session:
            for scheme in ("http", "https"):
                for kwargs, expected in (
                    ({}, (10, 60)),
                    ({"timeout": None}, (10, 60)),
                    ({"timeout": (2, 5)}, (2, 5)),
                ):
                    with self.subTest(scheme=scheme, kwargs=kwargs), patch(
                        "requests.adapters.HTTPAdapter.send", return_value=self.response()
                    ) as send:
                        session.get(f"{scheme}://example.test/metadata", **kwargs)
                        self.assertEqual(expected, send.call_args.kwargs["timeout"])

    def test_transient_get_failures_retry_and_redact_sensitive_url_parts(self):
        requests = hydroshare_sync.requests
        output = io.StringIO()
        with hydroshare_sync._http_session(None) as session, patch(
            "requests.adapters.HTTPAdapter.send",
            side_effect=[requests.ReadTimeout(), requests.ConnectionError(), self.response()],
        ) as send, patch("hydroshare_sync.time.sleep") as sleep, redirect_stdout(output):
            response = session.get("https://user:secret@example.test/metadata?token=private")
        self.assertEqual(200, response.status_code)
        self.assertEqual(3, send.call_count)
        self.assertEqual([1, 2], [call.args[0] for call in sleep.call_args_list])
        self.assertIn("retry 2/3", output.getvalue())
        self.assertIn("retry 3/3", output.getvalue())
        for value in ("user", "secret", "private", "token="):
            self.assertNotIn(value, output.getvalue())

    def test_exhausted_timeout_stops_after_three_attempts(self):
        with hydroshare_sync._http_session(None) as session, patch(
            "requests.adapters.HTTPAdapter.send", side_effect=hydroshare_sync.requests.ReadTimeout()
        ) as send, patch("hydroshare_sync.time.sleep") as sleep, redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(hydroshare_sync.requests.ReadTimeout):
                session.get("https://example.test/metadata")
        self.assertEqual(3, send.call_count)
        self.assertEqual(2, sleep.call_count)
        self.assertIn("failed after 3 attempt(s)", output.getvalue())

    def test_body_read_timeout_is_retried(self):
        from urllib3.exceptions import ReadTimeoutError

        class StalledBody:
            def stream(self, *args, **kwargs):
                raise ReadTimeoutError(None, "/metadata", "body stalled")

        stalled = self.response()
        stalled._content = False
        stalled.raw = StalledBody()
        with hydroshare_sync._http_session(None) as session, patch(
            "requests.adapters.HTTPAdapter.send", side_effect=[stalled, self.response(b"ok")]
        ) as send, patch("hydroshare_sync.time.sleep"), redirect_stdout(io.StringIO()):
            response = session.get("https://example.test/metadata")
        self.assertEqual(b"ok", response.content)
        self.assertEqual(2, send.call_count)

    def test_non_get_requests_and_http_status_errors_are_not_retried(self):
        with hydroshare_sync._http_session(None) as session, patch(
            "requests.adapters.HTTPAdapter.send", side_effect=hydroshare_sync.requests.ReadTimeout()
        ) as send, patch("hydroshare_sync.time.sleep") as sleep, redirect_stdout(io.StringIO()):
            with self.assertRaises(hydroshare_sync.requests.ReadTimeout):
                session.post("https://example.test/resource")
            self.assertEqual(1, send.call_count)
            sleep.assert_not_called()
        with hydroshare_sync._http_session(None) as session, patch(
            "requests.adapters.HTTPAdapter.send", return_value=self.response(status=403)
        ) as send:
            self.assertEqual(403, session.get("https://example.test/resource").status_code)
            self.assertEqual(1, send.call_count)

    @unittest.skipIf(hydroshare_sync.HydroShare is None, "hsclient is optional")
    def test_real_hsclient_authentication_and_resource_requests_have_timeouts(self):
        with patch.dict(os.environ, {}, clear=True), patch(
            "requests.adapters.HTTPAdapter.send", return_value=self.response()
        ) as send:
            client = hydroshare_sync.create_hydroshare_client("demo", "dummy")
            session = client._hs_session._session
            try:
                # The constructor validates credentials through this request.
                self.assertIn("/hsapi/userInfo/", send.call_args.args[0].url)
                self.assertEqual((10, 60), send.call_args.kwargs["timeout"])
                self.assertIn("Authorization", send.call_args.args[0].headers)
                self.assertIn("hsclient", session.headers["User-Agent"])
                client._hs_session.retrieve_string("/resource/example/resourcemetadata.xml")
                self.assertEqual((10, 60), send.call_args.kwargs["timeout"])
                self.assertEqual(2, send.call_count)
            finally:
                session.close()


if __name__ == "__main__":
    unittest.main()
