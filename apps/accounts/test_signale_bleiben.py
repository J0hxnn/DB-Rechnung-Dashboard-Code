"""Die Signal-Handler des Sicherheitsprotokolls dürfen nicht vom Garbage-Collector verschwinden."""

import gc
import logging
import weakref

from django.contrib.auth import authenticate
from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.test import RequestFactory, TestCase


class SignaleBleibenTest(TestCase):
    def test_handler_ueberleben_garbage_collection(self) -> None:
        gc.collect()
        for signal, uid in (
            (user_logged_in, "security_log_login"),
            (user_login_failed, "security_log_fehler"),
            (user_logged_out, "security_log_logout"),
        ):
            with self.subTest(uid=uid):
                gc.collect()
                lebend = [
                    key
                    for key, ref, *_ in signal.receivers
                    if key[0] == uid and not isinstance(ref, weakref.ref)
                ]
                self.assertEqual(
                    len(lebend),
                    1,
                    f"Handler {uid} nur schwach gehalten (weak=False fehlt)",
                )

    def test_fehlgeschlagener_login_wird_nach_gc_protokolliert(self) -> None:
        gc.collect()
        with self.assertLogs("security", level=logging.INFO) as log:
            authenticate(RequestFactory().post("/login/"), username="a", password="b")
        self.assertTrue(any("ereignis=login_fehlgeschlagen" in z for z in log.output))
