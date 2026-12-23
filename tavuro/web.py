"""The TLS settings for every https address the app opens through urllib."""
import functools
import ssl
import sys
import time

MAC_CERTIFICATES = "/etc/ssl/cert.pem"  # part of macOS


def _expired(info):
    return ssl.cert_time_to_seconds(info["notAfter"]) < time.time()


def _windows_certificates():
    """The certificates Python itself would load from Windows, without the expired ones.

    Windows keeps expired intermediates, and OpenSSL picks one of those over the valid copy a server sends.
    """
    found = []
    for store in ("CA", "ROOT"):
        try:
            entries = ssl.enum_certificates(store)
        except OSError:
            continue
        for der, encoding, trust in entries:
            if encoding != "x509_asn" or not (trust is True or ssl.Purpose.SERVER_AUTH.oid in trust):
                continue
            reader = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            try:
                reader.load_verify_locations(cadata=der)
            except ssl.SSLError:
                continue
            if not any(_expired(info) for info in reader.get_ca_certs()):
                found.append(der)
    return b"".join(found)


@functools.lru_cache(maxsize=1)
def ssl_context():
    """None means urllib's own context, which is right on Linux and for a Python installed on a Mac."""
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        # The packaged app's Python would look in a folder of the Mac it was built on.
        context = ssl.create_default_context(cafile=MAC_CERTIFICATES)
        context.set_alpn_protocols(["http/1.1"])
        return context
    if sys.platform != "win32":
        return None
    context = ssl.create_default_context(cadata=_windows_certificates())
    context.set_default_verify_paths()
    context.set_alpn_protocols(["http/1.1"])  # as urllib does for its own context
    return context
