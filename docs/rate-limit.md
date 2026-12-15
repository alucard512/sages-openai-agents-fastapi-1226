An HTTP 429 error at 10,000 RPM on OpenAI usually means you hit a rate limit dimension other than RPM—like TPM (tokens per minute) or slow_down from sudden traffic spikes—or your organization's actual RPM ceiling for that specific model/tier is lower than 10,000, as detailed in the OpenAI API Rate Limits Guide.

Why You Hit 429 Around 10,000 RPM

• TPM or TPD tripped first: Even if you stay under 10,000 requests per minute, high token volume (including max_tokens / max_completion_tokens reservations) triggers 429 rate_limit_exceeded on tokens.
• Traffic ramped too fast (429 slow_down): Rapid bursts in request or token rate can trigger slow_down even below your nominal limit.
• Tier or model mismatch: While higher tiers (such as the Launch tier) list up to 10,000 RPM on supported configurations, exact limits vary by model, project, and organization.
• Billing or spend cap (insufficient_quota): Hard spend limits or exhausted credits also return 429 and will not clear by retrying.

How to Fix and Mitigate It

• Inspect the error body and headers: Check error.code (rate_limit_exceeded, slow_down, or insufficient_quota) and response headers (Retry-After, x-ratelimit-remaining-requests, x-ratelimit-remaining-tokens).
• Back off with jitter: Honor Retry-After when present, or use exponential backoff with jitter on transient 429 errors—and stop retrying immediately on insufficient_quota. Walk through error-handling patterns in the Microsoft Dev Proxy OpenAI Rate Limit Guide.
• Smooth bursts and cap output tokens: Pace traffic smoothly instead of sending sudden spikes, trim unnecessary context, set explicit max_completion_tokens / max_output_tokens, or move non-urgent workloads to the Batch API. Follow billing and limit checks in the OpenAI Help Center 429 Troubleshooting Guide.
Share a bit more detail so I can give you a targeted fix:
• Exact error message and code from the 429 response
• Model name and API type (standard API, Batch, or Azure OpenAI)
• Concurrency / burst pattern (steady stream vs. sudden spikes)


Here is how linear, quadratic, and exponential backoff with small jitter (±15% perturbation) compare across 8 retry attempts (with a 1-second base delay and a 60-second ceiling):

How Small Jitter Changes the Curve

• Hugs the pure exponential curve: Unlike full jitter (which can drop a wait time close to 0s even on late retries), small jitter (base × 2^(n-1) × (1 ± 0.15)) stays tightly bound around the exponential curve—climbing from 0.96s on attempt 1 to 14.35s on attempt 5 and 52.05s on attempt 7 before hitting the 60s cap.
• Guarantees minimum cooling-off time: Because the delay never drops near zero on later attempts, it reliably relieves pressure on OpenAI's rate-limit window while adding just enough randomness (±15%) to break up exact-millisecond collisions among concurrent workers.
• Trade-off vs. full jitter: Small jitter still clusters retries into narrow time bands (for example, between 27.2s and 36.8s on attempt 6). Under very high concurrency (hundreds of parallel workers hitting 429 simultaneously), full or equal jitter spreads load more evenly than small jitter.
Would you like: