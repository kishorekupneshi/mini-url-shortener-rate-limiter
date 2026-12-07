import unittest

from sys_design.service import (
    GatewayHandler,
    TokenBucketRateLimiter,
    UrlShortenerService,
    decode_base62,
    encode_base62,
)


class TestShortenerAndRateLimiter(unittest.TestCase):
    def test_base62_round_trip(self) -> None:
        for num in (1, 61, 62, 1001, 987654321):
            encoded = encode_base62(num)
            self.assertEqual(decode_base62(encoded), num)

    def test_ttl_expiration_and_cache_metrics(self) -> None:
        svc = UrlShortenerService()
        code = svc.shorten("https://example.com/docs/intro", ttl_seconds=10.0, now=100.0)

        self.assertEqual(svc.resolve(code, now=105.0), "https://example.com/docs/intro")
        self.assertEqual(svc.cache_hits, 1)

        self.assertIsNone(svc.resolve(code, now=110.0))
        self.assertEqual(svc.cache_misses, 1)

    def test_token_bucket_burst_refill_and_429(self) -> None:
        svc = UrlShortenerService()
        limiter = TokenBucketRateLimiter(capacity=2.0, refill_per_sec=1.0)
        gateway = GatewayHandler(svc, limiter)
        code = svc.shorten("https://example.com/target", now=10.0)

        status1, _ = gateway.handle_redirect("client-a", code, now=10.0)
        status2, _ = gateway.handle_redirect("client-a", code, now=10.0)
        status3, _ = gateway.handle_redirect("client-a", code, now=10.0)

        self.assertEqual(status1, 302)
        self.assertEqual(status2, 302)
        self.assertEqual(status3, 429)

        status4, target4 = gateway.handle_redirect("client-a", code, now=11.0)
        self.assertEqual(status4, 302)
        self.assertEqual(target4, "https://example.com/target")


if __name__ == "__main__":
    unittest.main()
