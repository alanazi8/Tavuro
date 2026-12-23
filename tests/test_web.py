import base64
import os
import ssl
import sys
import tempfile
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tavuro import imdb, recorder, sources, web

# Made for these tests; their keys were thrown away. ROOT signed OLD (expired in 2021) and NEW (valid until 2120),
# which have the same name and key, like the two copies of ISRG Root X2.
ROOT = base64.b64decode(
    "MIIBizCCATCgAwIBAgIUPeO+aa0j67XLJvFIRizaRQCPx3kwCgYIKoZIzj0EAwIwIjEgMB4GA1UEAwwXU3RyZWFtUGlsb3QgVGVzdCBSb290"
    "IDEwIBcNMjAwMTAxMDAwMDAwWhgPMjEyMDAxMDEwMDAwMDBaMCIxIDAeBgNVBAMMF1N0cmVhbVBpbG90IFRlc3QgUm9vdCAxMFkwEwYHKoZI"
    "zj0CAQYIKoZIzj0DAQcDQgAEXQHq+lwRKqPmEZ6OgVLe+tUJ+soDVKb2k0zcK+QItdcWrSIPU1jSmnxYEMWhVzzKdQL9vWUB7xQ2HF10ZTu0"
    "iqNCMEAwDwYDVR0TAQH/BAUwAwEB/zAOBgNVHQ8BAf8EBAMCAQYwHQYDVR0OBBYEFC6AMLa3OFgSfSWJKtZQKgD44XLsMAoGCCqGSM49BAMC"
    "A0kAMEYCIQDDoJgozogHjMPqHMgAC4CLHA0wwHZwYvI1Sp65tsGDrwIhAP4dhVhZtzycEz9ZzumiokX1S287ESiJBMYU0HSJf4Fn")
OLD = base64.b64decode(
    "MIIBljCCATygAwIBAgIBAjAKBggqhkjOPQQDAjAiMSAwHgYDVQQDDBdTdHJlYW1QaWxvdCBUZXN0IFJvb3QgMTAeFw0yMDAxMDEwMDAwMDBa"
    "Fw0yMTAxMDEwMDAwMDBaMCIxIDAeBgNVBAMMF1N0cmVhbVBpbG90IFRlc3QgUm9vdCAyMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEkrW7"
    "AQrSmo3odB3Q8SwJ8ig9D6fhcIdu5a4GGJTjW2sj0mSMb8bFvHNa30ESeOid0S2Z6iNdAP9jmgPp2WypcaNjMGEwDwYDVR0TAQH/BAUwAwEB"
    "/zAOBgNVHQ8BAf8EBAMCAQYwHQYDVR0OBBYEFCMiK6XARbhOeSCWEcc7ZF6WAA85MB8GA1UdIwQYMBaAFC6AMLa3OFgSfSWJKtZQKgD44XLs"
    "MAoGCCqGSM49BAMCA0gAMEUCIGpLtukc65Op374XcVYQ71kL+JkQn5y3QxwDzOBFzeStAiEAtnt7WiCQO8wVc0qMVLFQ8X4IDTOFiHJhChD7"
    "gaWCOLs=")
NEW = base64.b64decode(
    "MIIBmDCCAT6gAwIBAgIBAzAKBggqhkjOPQQDAjAiMSAwHgYDVQQDDBdTdHJlYW1QaWxvdCBUZXN0IFJvb3QgMTAgFw0yMDAxMDEwMDAwMDBa"
    "GA8yMTIwMDEwMTAwMDAwMFowIjEgMB4GA1UEAwwXU3RyZWFtUGlsb3QgVGVzdCBSb290IDIwWTATBgcqhkjOPQIBBggqhkjOPQMBBwNCAASS"
    "tbsBCtKajeh0HdDxLAnyKD0Pp+Fwh27lrgYYlONbayPSZIxvxsW8c1rfQRJ46J3RLZnqI10A/2OaA+nZbKlxo2MwYTAPBgNVHRMBAf8EBTAD"
    "AQH/MA4GA1UdDwEB/wQEAwIBBjAdBgNVHQ4EFgQUIyIrpcBFuE55IJYRxztkXpYADzkwHwYDVR0jBBgwFoAULoAwtrc4WBJ9JYkq1lAqAPjh"
    "cuwwCgYIKoZIzj0EAwIDSAAwRQIgaSbTC5QOitzNdVUaQnhTY5Fy0okRQkWHOkG1CpWP3XECIQDYYpsncuwDeJTpXzFSXOOKeujYnCO4IZX8"
    "fN74vUxjag==")
SERVER_AUTH = ssl.Purpose.SERVER_AUTH.oid


def windows_store(**stores):
    return mock.patch.object(ssl, "enum_certificates", side_effect=lambda name: stores.get(name, []), create=True)


class WindowsCertificates(unittest.TestCase):
    def setUp(self):
        web.ssl_context.cache_clear()
        self.addCleanup(web.ssl_context.cache_clear)
        platform = mock.patch.object(sys, "platform", "win32")
        platform.start()
        self.addCleanup(platform.stop)

    def test_an_expired_certificate_is_skipped_and_valid_ones_stay(self):
        with windows_store(CA=[(OLD, "x509_asn", True), (NEW, "x509_asn", True)], ROOT=[(ROOT, "x509_asn", True)]):
            self.assertEqual(web._windows_certificates(), NEW + ROOT)
            loaded = web.ssl_context().get_ca_certs(binary_form=True)
        self.assertIn(NEW, loaded)
        self.assertIn(ROOT, loaded)
        self.assertNotIn(OLD, loaded)

    def test_an_expired_root_is_skipped_too(self):
        with windows_store(ROOT=[(OLD, "x509_asn", True), (ROOT, "x509_asn", True)]):
            self.assertEqual(web._windows_certificates(), ROOT)

    def test_only_certificates_trusted_for_servers_are_used(self):
        code_signing = {"1.3.6.1.5.5.7.3.3"}
        with windows_store(CA=[(NEW, "x509_asn", code_signing), (NEW, "pkcs_7_asn", True)],
                           ROOT=[(ROOT, "x509_asn", {SERVER_AUTH})]):
            self.assertEqual(web._windows_certificates(), ROOT)

    def test_a_broken_certificate_does_not_stop_the_rest(self):
        with windows_store(CA=[(b"broken", "x509_asn", True)], ROOT=[(ROOT, "x509_asn", True)]):
            self.assertEqual(web._windows_certificates(), ROOT)

    def test_an_unreadable_store_does_not_stop_the_other(self):
        def entries(name):
            if name == "CA":
                raise PermissionError
            return [(ROOT, "x509_asn", True)]
        with mock.patch.object(ssl, "enum_certificates", side_effect=entries, create=True):
            self.assertEqual(web._windows_certificates(), ROOT)

    def test_verification_stays_on(self):
        with windows_store(CA=[(OLD, "x509_asn", True)], ROOT=[(ROOT, "x509_asn", True)]):
            context = web.ssl_context()
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_flags, ssl.create_default_context(cadata=ROOT).verify_flags)


class OtherSystems(unittest.TestCase):
    def test_mac_and_linux_keep_urllibs_own_context(self):
        self.addCleanup(web.ssl_context.cache_clear)
        for name in ("darwin", "linux"):
            web.ssl_context.cache_clear()
            with mock.patch.object(sys, "platform", name):
                self.assertIsNone(web.ssl_context(), name)


class PackagedMacApp(unittest.TestCase):
    def test_uses_the_certificates_of_macos(self):
        self.addCleanup(web.ssl_context.cache_clear)
        web.ssl_context.cache_clear()
        with tempfile.TemporaryDirectory() as folder:
            roots = os.path.join(folder, "cert.pem")
            with open(roots, "w", encoding="ascii") as f:
                f.write(ssl.DER_cert_to_PEM_cert(ROOT))
            with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(web, "MAC_CERTIFICATES", roots):
                context = web.ssl_context()
        self.assertIn(ROOT, context.get_ca_certs(binary_form=True))
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)


class EveryRequestUsesIt(unittest.TestCase):
    def setUp(self):
        self.context = ssl.create_default_context(cadata=ROOT)

    def asked_with(self, module, call):
        with mock.patch.object(module, "ssl_context", return_value=self.context), \
                mock.patch.object(urllib.request, "urlopen", side_effect=OSError("not sent")) as urlopen:
            with self.assertRaises((OSError, sources.SourceError)):
                call()
        return urlopen.call_args.kwargs["context"]

    def test_playlists_accounts_and_imdb(self):
        account = sources.Xtream({"url": "https://h", "username": "u", "password": "p", "user_agent": ""})
        for module, call in (
                (sources, lambda: sources.download("https://h/x.m3u", "", lambda _m: None, "x")),
                (sources, account.login),
                (imdb, lambda: next(imdb.Updater()._lines("x.gz")))):
            self.assertIs(self.asked_with(module, call), self.context)

    def test_recordings(self):
        with mock.patch.object(recorder, "ssl_context", return_value=self.context):
            opener = recorder._web_opener()
        handler = next(h for h in opener.handlers if isinstance(h, urllib.request.HTTPSHandler))
        self.assertIs(handler._context, self.context)


if __name__ == "__main__":
    unittest.main()
