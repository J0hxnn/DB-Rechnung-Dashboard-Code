from argon2 import extract_parameters
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.test import TestCase


class Argon2idTest(TestCase):
    def test_argon2_ist_erster_hasher(self):
        self.assertEqual(
            settings.PASSWORD_HASHERS[0],
            "django.contrib.auth.hashers.Argon2PasswordHasher",
        )

    def test_hash_format_und_parameter(self):
        gespeichert = make_password("ein-sehr-langes-testpasswort")
        self.assertTrue(gespeichert.startswith("argon2$argon2id$"), gespeichert[:20])
        p = extract_parameters("$" + gespeichert.split("$", 1)[1])
        self.assertGreaterEqual(p.memory_cost, 19456)  # 19 MiB
        self.assertGreaterEqual(p.time_cost, 2)
        self.assertGreaterEqual(p.parallelism, 1)

    def test_nutzer_speichert_argon2id(self):
        nutzer = get_user_model().objects.create_user(
            "t", password="ein-sehr-langes-testpasswort"
        )
        self.assertTrue(nutzer.password.startswith("argon2$argon2id$"))
        self.assertTrue(nutzer.check_password("ein-sehr-langes-testpasswort"))

    def test_kein_klartext_md5_sha_feld(self):
        felder = {f.name for f in get_user_model()._meta.get_fields()}
        self.assertFalse(
            {
                f
                for f in felder
                if "md5" in f or "sha" in f or "plain" in f or "klartext" in f
            }
        )
        self.assertEqual(get_user_model()._meta.get_field("password").max_length, 128)

    def test_nur_argon2_hasher_erlaubt(self):
        self.assertEqual(len(settings.PASSWORD_HASHERS), 1)
