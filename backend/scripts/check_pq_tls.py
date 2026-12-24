"""
Check which TLS connections of PriceIQ use post-quantum key exchange.

Post-quantum here means the hybrid group X25519MLKEM768 (classical X25519
combined with ML-KEM-768, FIPS 203). Traffic recorded today under a classical
key exchange could be decrypted later by a quantum computer ("harvest now,
decrypt later"); a hybrid exchange closes that gap.

Two checks:

1. Client: does this Python's OpenSSL offer X25519MLKEM768 by default?
   OpenSSL 3.5+ does, and then every library built on the ssl module
   (pymongo, httpx, requests, stripe, openai) offers it with no code change.
   Python 3.13 cannot pin TLS groups or report the negotiated one, so this is
   read from the OpenSSL version.

2. Servers: for each host PriceIQ talks to, does it accept X25519MLKEM768?
   Runs `openssl s_client -groups X25519MLKEM768`: offering only that group,
   the handshake succeeds only if the server supports it. Needs an openssl
   CLI of 3.5 or newer on PATH (or OPENSSL=/path/to/openssl).

Run inside the deployed container too, to check the image's own OpenSSL:
    uv run python scripts/check_pq_tls.py
Prints host names only, never credentials. Exit code 1 if the client lacks it.
"""

import os
import re
import shutil
import ssl
import subprocess
import sys
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PQ_GROUP = "X25519MLKEM768"

# Third-party APIs the backend calls (see client/ and the LLM settings).
FIXED_HOSTS = [
    ("api.openai.com", 443),
    ("openrouter.ai", 443),
    ("api.anthropic.com", 443),
    ("api.cloud.llamaindex.ai", 443),
    ("api.stripe.com", 443),
    ("api.pinecone.io", 443),
    ("api.resend.com", 443),
    ("api.exa.ai", 443),
    ("api.e2b.dev", 443),
    ("api.sam.gov", 443),
    ("api.usaspending.gov", 443),
    ("oauth2.googleapis.com", 443),
]


def configured_hosts():
    """Hosts that come from this deployment's settings: frontend and MongoDB."""
    hosts = []
    try:
        from app.settings import settings
    except Exception as e:  # settings refuse to load, e.g. a missing key
        print(f"  (settings not loaded, skipping configured hosts: {type(e).__name__})")
        return hosts

    front = urlparse(settings.FRONTEND_URL)
    if front.scheme == "https" and front.hostname:
        hosts.append((front.hostname, front.port or 443))

    mongo = urlparse(settings.MONGODB_URL)
    if mongo.scheme == "mongodb+srv" and mongo.hostname:
        try:
            import dns.resolver
            answers = dns.resolver.resolve(f"_mongodb._tcp.{mongo.hostname}", "SRV")
            for a in list(answers)[:1]:  # one replica is enough
                hosts.append((str(a.target).rstrip("."), a.port))
        except Exception as e:
            print(f"  (could not resolve MongoDB SRV record: {type(e).__name__})")
    elif mongo.scheme == "mongodb" and mongo.hostname and "tls=true" in (mongo.query or "").lower():
        hosts.append((mongo.hostname, mongo.port or 27017))
    return hosts


def client_check() -> bool:
    major, minor = ssl.OPENSSL_VERSION_INFO[:2]
    ok = (major, minor) >= (3, 5) and not ssl.OPENSSL_VERSION.startswith("LibreSSL")
    mark = "yes" if ok else "NO"
    print(f"Client: {ssl.OPENSSL_VERSION} -> offers {PQ_GROUP} by default: {mark}")
    return ok


def find_openssl():
    exe = os.environ.get("OPENSSL") or shutil.which("openssl")
    if not exe:
        return None
    out = subprocess.run([exe, "version"], capture_output=True, text=True).stdout
    m = re.match(r"OpenSSL (\d+)\.(\d+)", out)
    if not m or (int(m.group(1)), int(m.group(2))) < (3, 5):
        return None
    return exe


def server_supports(exe, host, port):
    """True/False, or None when the host could not be reached at all."""
    try:
        proc = subprocess.run(
            [exe, "s_client", "-connect", f"{host}:{port}", "-servername", host,
             "-groups", PQ_GROUP, "-tls1_3"],
            input="", capture_output=True, text=True, timeout=20,
        )
    except subprocess.TimeoutExpired:
        return None
    text = proc.stdout + proc.stderr
    m = re.search(r"Negotiated TLS1\.3 group: (\S+)", text)
    if m:
        return m.group(1) == PQ_GROUP
    # Reached the server but no handshake: it does not accept the only group offered.
    if "CONNECTED(" in text or "CONNECTION ESTABLISHED" in text:
        return False
    return None


def main():
    client_ok = client_check()

    exe = find_openssl()
    if not exe:
        print("\nServers: skipped (needs an openssl CLI 3.5+; set OPENSSL=/path/to/openssl)")
        sys.exit(0 if client_ok else 1)

    print(f"\nServers (offering only {PQ_GROUP}):")
    for host, port in configured_hosts() + FIXED_HOSTS:
        res = server_supports(exe, host, port)
        label = {True: "yes", False: "no (classical key exchange only)", None: "unreachable"}[res]
        print(f"  {host}:{port:<6} {label}")

    sys.exit(0 if client_ok else 1)


if __name__ == "__main__":
    main()
