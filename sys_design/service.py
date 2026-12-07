import threading
import time
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
BASE = len(ALPHABET)


# Encode a positive integer ID into a compact Base62 slug for URL-safe short links
def encode_base62(num: int) -> str:
    if num <= 0:
        raise ValueError("ID must be a positive integer.")

    chars = []
    current = num
    while current > 0:
        current, remainder = divmod(current, BASE)
        chars.append(ALPHABET[remainder])
    return "".join(reversed(chars))


# Decode a Base62 slug back into its integer ID
def decode_base62(code: str) -> int:
    if not code:
        raise ValueError("Code cannot be empty.")

    total = 0
    for ch in code:
        idx = ALPHABET.find(ch)
        if idx == -1:
            raise ValueError(f"Invalid Base62 character: '{ch}'")
        total = total * BASE + idx
    return total


# Thread-safe token bucket allowing burst traffic up to capacity and refilling at a steady rate
class TokenBucketRateLimiter:
    def __init__(self, capacity: float, refill_per_sec: float) -> None:
        if capacity <= 0 or refill_per_sec <= 0:
            raise ValueError("Capacity and refill rate must be positive.")
        self.capacity = float(capacity)
        self.refill_per_sec = float(refill_per_sec)
        self._lock = threading.Lock()
        self._buckets: Dict[str, Tuple[float, float]] = {}

    def allow_request(self, client_key: str, tokens: float = 1.0, now: Optional[float] = None) -> bool:
        timestamp = time.monotonic() if now is None else now
        with self._lock:
            current_tokens, last_ts = self._buckets.get(client_key, (self.capacity, timestamp))
            elapsed = max(0.0, timestamp - last_ts)
            refilled = min(self.capacity, current_tokens + elapsed * self.refill_per_sec)

            if refilled >= tokens:
                self._buckets[client_key] = (refilled - tokens, timestamp)
                return True

            self._buckets[client_key] = (refilled, timestamp)
            return False


@dataclass
class UrlEntry:
    long_url: str
    expires_at: Optional[float]


# Shortener store with TTL support and explicit cache hit/miss telemetry
class UrlShortenerService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next_id = 1000
        self._by_code: Dict[str, UrlEntry] = {}
        self._code_by_url: Dict[str, str] = {}
        self.cache_hits = 0
        self.cache_misses = 0

    def shorten(self, long_url: str, ttl_seconds: Optional[float] = None, now: Optional[float] = None) -> str:
        clean_url = long_url.strip()
        if not (clean_url.startswith("http://") or clean_url.startswith("https://")):
            raise ValueError("URL must start with http:// or https://")

        ts = time.monotonic() if now is None else now
        expires_at = (ts + ttl_seconds) if ttl_seconds is not None else None

        with self._lock:
            existing_code = self._code_by_url.get(clean_url)
            if existing_code and existing_code in self._by_code:
                entry = self._by_code[existing_code]
                if entry.expires_at is None or entry.expires_at > ts:
                    return existing_code

            self._next_id += 1
            code = encode_base62(self._next_id)
            self._by_code[code] = UrlEntry(long_url=clean_url, expires_at=expires_at)
            self._code_by_url[clean_url] = code
            return code

    def resolve(self, code: str, now: Optional[float] = None) -> Optional[str]:
        ts = time.monotonic() if now is None else now
        with self._lock:
            entry = self._by_code.get(code)
            if entry is None:
                self.cache_misses += 1
                return None

            if entry.expires_at is not None and entry.expires_at <= ts:
                del self._by_code[code]
                self.cache_misses += 1
                return None

            self.cache_hits += 1
            return entry.long_url


class GatewayHandler:
    def __init__(self, shortener: UrlShortenerService, limiter: TokenBucketRateLimiter) -> None:
        self.shortener = shortener
        self.limiter = limiter

    def handle_redirect(self, client_id: str, code: str, now: Optional[float] = None) -> Tuple[int, str]:
        if not self.limiter.allow_request(client_id, now=now):
            return 429, "Rate limit exceeded"

        target = self.shortener.resolve(code, now=now)
        if target is None:
            return 404, "Short URL not found or expired"

        return 302, target
