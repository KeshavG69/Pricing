# PriceIQ Cryptography Inventory

Last reviewed: 2026-12-08

This lists the places PriceIQ relies on cryptography, found by searching the backend and frontend source for cryptographic libraries and calls, and how each one stands against NSA's **CNSA 2.0** suite and the quantum threat. It is the inventory step of NSA's December 2, 2026 advisory on moving to post-quantum cryptography.

**Status labels**
- **Meets CNSA 2.0**: uses an algorithm at the strength CNSA 2.0 lists.
- **Quantum-safe, not CNSA 2.0**: resists known quantum attacks but uses a weaker parameter than the suite names.
- **Gap**: quantum-vulnerable or below the suite, and fixable by us.
- **Vendor-dependent**: a third party decides. We offer the strongest option and record what it accepts.

Nothing here claims PriceIQ as a whole is CNSA 2.0 compliant. It is not, and the gaps are listed below.

## Reference: what CNSA 2.0 lists

Source: NSA, *CNSA 2.0 FAQ* (CSI, September 2022), algorithm table.

| Purpose | CNSA 2.0 algorithm |
|---|---|
| Symmetric encryption | AES-256 |
| Hashing | SHA-384 or SHA-512 |
| Key establishment | ML-KEM-1024 (FIPS 203) |
| Digital signatures | ML-DSA-87 (FIPS 204); LMS / XMSS for firmware |

Quantum computers mainly break **public-key** cryptography: RSA, elliptic curves and Diffie-Hellman. Grover's algorithm only halves the effective strength of symmetric keys and hashes, so a 256-bit key still gives about 128 bits of security.

## Inventory

### Code we control

| # | What | Where | Algorithm | Status |
|---|---|---|---|---|
| 1 | Login tokens (access and refresh JWTs) | `backend/auth/jwt_tokens.py` | HMAC-SHA-512 (HS512); key at least 64 bytes, enforced at startup in `backend/app/settings.py` | **Meets CNSA 2.0** (hash). Changed 2026-12-08 from HS256. |
| 2 | Refresh-token lookup hash | `backend/auth/refresh_token.py` | SHA-256 of the JWT | **Gap** (suite lists SHA-384/512). Low practical risk: the input is a signed token, not a guessable value. |
| 3 | Invitation, password-reset and email-verify tokens | `backend/utils/invitations.py`, `password_reset.py`, `email_verification.py` | 48 random bytes (`secrets.token_urlsafe`), stored as SHA-256 | **Gap** (SHA-256). 384 bits of randomness, so it is quantum-safe in practice. Moving to SHA-384 would invalidate outstanding invites and reset links, so do it in a planned window. |
| 4 | Passwords | `backend/auth/utils.py`, `backend/routers/auth.py` | bcrypt | **Quantum-safe, not CNSA 2.0** (CNSA 2.0 does not cover password hashing). Fine for its purpose. |
| 5 | Startup refusal of insecure settings | `backend/app/settings.py` | Rejects the placeholder `SECRET_KEY`, keys under 64 bytes, and `DISABLE_SSL_VERIFY=true` on any deployed server (API and Celery workers) | Control, implemented 2026-12-08 |
| 6a | Admin dashboard login | `backend/app/admin_auth.py` | HTTP Basic, constant-time compare against `ADMIN_PASSWORD` | Not quantum-relevant. **Gap (classical):** the default is `changeme` and is not yet refused at startup. |
| 6b | Stripe webhook signatures | `backend/client/stripe_client.py` | HMAC-SHA-256, Stripe's scheme | Vendor-dependent |
| 6 | Content fingerprints (cache keys, file IDs) | `backend/docgen/`, `backend/utils/document_tool.py`, `backend/utils/e2b_sandbox.py` | SHA-256, truncated | Not a security function. Out of scope. |

### Connections (TLS)

Post-quantum key exchange in TLS today means the **hybrid** group `X25519MLKEM768`: classical X25519 plus ML-KEM-768. It protects against "harvest now, decrypt later", where traffic recorded today is broken by a future quantum computer. It is **quantum-safe, not CNSA 2.0**, because the suite names ML-KEM-1024. On 2026-12-08, OpenAI, Anthropic, Stripe and the Railway edge all refused a handshake offering only ML-KEM-1024 (pure or hybrid with P-384).

**Client side.** Python's `ssl` module, and so pymongo, httpx, requests, stripe and the OpenAI and Anthropic SDKs, offers `X25519MLKEM768` by default when linked to OpenSSL 3.5 or newer. No code change is needed. Python 3.13 cannot pin TLS groups or report which one was negotiated, so the check below reads the OpenSSL version.

**Server side.** Measured 2026-12-08 from a development machine with `backend/scripts/check_pq_tls.py`, offering only `X25519MLKEM768`:

| # | Peer | Used for | Post-quantum key exchange | Status |
|---|---|---|---|---|
| 7 | Railway edge (`*.up.railway.app`) | Browser to PriceIQ, inbound | Yes (measured on the QA frontend host) | Quantum-safe, not CNSA 2.0 |
| 8 | api.openai.com, openrouter.ai, api.anthropic.com | LLM calls (carry contract documents) | Yes | Quantum-safe, not CNSA 2.0 |
| 9 | api.cloud.llamaindex.ai | Document extraction (carries contract documents) | Yes | Quantum-safe, not CNSA 2.0 |
| 10 | api.pinecone.io, api.exa.ai, api.e2b.dev, api.resend.com | Vector search, web search, sandbox, email | Yes | Quantum-safe, not CNSA 2.0 |
| 11 | oauth2.googleapis.com, api.usaspending.gov | Google sign-in, award data | Yes | Quantum-safe, not CNSA 2.0 |
| 12 | **api.stripe.com** | Billing | **No**: refuses the hybrid group; with default settings it negotiates plain X25519 | **Vendor-dependent** |
| 13 | api.sam.gov | RFP Radar | Unknown (timed out from dev machine) | Re-measure from production |
| 14 | MongoDB (Atlas) | All application data | Not measured from dev (local DB) | **Re-measure from production**: the script resolves the `mongodb+srv` host itself |
| 15 | Redis (Celery broker), iDrive e2 (S3), SMTP fallback | Jobs, file storage, email | Not measured | Re-measure from production. Confirm Redis uses `rediss://` if it crosses a public network. |

**Certificates** (signatures on every connection above) are RSA or ECDSA everywhere. The public Web PKI has no post-quantum certificates yet. This is an industry-wide **vendor-dependent gap**, not something PriceIQ can fix alone.

### Third parties

| # | What | Algorithm | Status |
|---|---|---|---|
| 16 | Google ID tokens (`backend/auth/google_auth.py`) | RS256 (Google's keys) | Vendor-dependent: Google must move to post-quantum signatures |
| 17 | Data at rest (MongoDB Atlas, iDrive e2, Railway volumes) | Encrypted at rest by each vendor; algorithm not yet confirmed | Vendor-dependent. Confirm AES-256 in each vendor's security documentation. |
| 18 | Card data | Handled entirely by Stripe Elements; PriceIQ never sees card numbers | Vendor-dependent |
| 19 | Frontend (Next.js) | No cryptography of its own: it does not sign or verify tokens, and depends on TLS (#7) | — |

## Migration plan

| When | Action | Covers |
|---|---|---|
| Implemented 2026-12-08, **not yet deployed** | JWTs to HS512, 64-byte key enforced, insecure-settings startup check, TLS verification can no longer be disabled when deployed | #1, #5 |
| **Same deploy (required)** | Set a new random `SECRET_KEY` of at least 64 bytes on every service that loads settings (API, Celery workers, QA) *before* the code ships; otherwise they refuse to start. Everyone signs in once more. | #1 |
| Next | Refuse the `changeme` default for `ADMIN_PASSWORD` at startup | #6a |
| Next deploy | Run `uv run python scripts/check_pq_tls.py` inside the production container. Record MongoDB, Redis and SAM.gov results here. | #13–15 |
| Planned window | Token-storage hashes to SHA-384 (expire or reissue open invites and reset links first) | #2, #3 |
| Ongoing, quarterly | Re-run the probe. Move to ML-KEM-1024 and post-quantum certificates as vendors and Python's `ssl` module support them. | #7–16 |
| Ask vendor | Stripe: timeline for post-quantum TLS | #12 |

## How to re-check

```bash
cd backend
uv run python scripts/check_pq_tls.py          # needs openssl CLI 3.5+, or OPENSSL=/path/to/openssl
```

Run it in the deployed container as well as locally. The container's own OpenSSL decides what production actually offers.
