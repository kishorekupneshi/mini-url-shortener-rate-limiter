# Mini URL Shortener & Token Bucket Rate Limiter

A focused system design reference implementation in pure Python demonstrating Base62 key encoding, TTL-based URL resolution with cache hit/miss counters, and a thread-safe Token Bucket rate limiter.

## Architecture Flow

```mermaid
flowchart LR
    Client([Client Request]) --> Limiter[TokenBucketRateLimiter]
    Limiter -->|Exceeds quota| Reject[HTTP 429 Too Many Requests]
    Limiter -->|Allowed| Resolver[UrlShortenerService<br/>Base62 + TTL]
    Resolver -->|Valid entry| Redirect[HTTP 302 Long URL]
    Resolver -->|Missing / expired| NotFound[HTTP 404 Not Found]
