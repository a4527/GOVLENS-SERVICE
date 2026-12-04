"""The API Lambda builds its HTTP handler once per execution environment (2026-12-04).

Building it creates ~31 boto3 clients and ~16 resources. On a 128MB Lambda that cost about
three seconds on every request, before the first AWS call (X-Ray), on every route.
"""

import unittest
from unittest import mock

from apps.backend.api import runtime


class ApiHandlerReuseTest(unittest.TestCase):
    def test_warm_requests_reuse_the_handler_built_by_the_first_request(self) -> None:
        handler = mock.Mock()
        handler.handle.return_value = {"statusCode": 200, "body": "{}"}
        event = {"routeKey": "GET /scope", "requestContext": {"requestId": "r"}}
        with (
            mock.patch.object(runtime, "configure_logging"),
            mock.patch.object(runtime, "_HTTP_HANDLER", None),
            mock.patch.object(runtime, "_http_handler", return_value=handler) as build,
        ):
            for _ in range(3):
                runtime.lambda_handler(event, None)

        build.assert_called_once_with()
        self.assertEqual(handler.handle.call_count, 3)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
