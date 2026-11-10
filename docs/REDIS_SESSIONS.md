# Shared conversation sessions

Set SESSION_BACKEND=redis and REDIS_URL through a secret-backed environment to share sessions across workers. Development defaults to memory for compatibility. Redis failures propagate to the existing controlled 503 boundary; there is no silent memory fallback. Use TLS/ACL credentials for production Redis and restrict network access.

The adapter retains the existing context-manager interface, opaque cookie, 30-minute inactivity TTL and all conversation slots. Payloads are bounded, versioned Pydantic-validated JSON, never pickle. Redis keys hash the cookie token. A per-session distributed lock serializes updates; atomic Lua commit checks lock ownership before saving, preventing an expired worker from overwriting a newer state. Lock lease is 120 seconds with a three-second acquisition wait; exceeding the lease fails the request. Session content is not logged. Redis expiry performs cleanup; configure server memory/eviction and capacity operationally.

Live tests use OMTC_REDIS_TEST_URL and two independent adapter instances, concurrent updates, TTL inspection, invalid JSON/version rejection and outage behavior. These test shared-store semantics, not Redis failover infrastructure. Reference: [redis-py](https://redis.io/docs/latest/develop/clients/redis-py/).
