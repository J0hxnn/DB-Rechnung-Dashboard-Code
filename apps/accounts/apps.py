from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "apps.accounts"

    def ready(self):
        from django.contrib.auth.signals import (
            user_logged_in,
            user_logged_out,
            user_login_failed,
        )

        from . import security_log

        def _erfolg(sender, request, user, **kwargs):
            security_log.login_erfolgreich(request, user)

        def _fehler(sender, credentials, request=None, **kwargs):
            # Nur der Benutzername, nie das Passwort.
            security_log.login_fehlgeschlagen(request, credentials.get("username"))

        def _logout(sender, request, user, **kwargs):
            security_log.logout(request, user)

        user_logged_in.connect(_erfolg, dispatch_uid="security_log_login")
        user_login_failed.connect(_fehler, dispatch_uid="security_log_fehler")
        user_logged_out.connect(_logout, dispatch_uid="security_log_logout")
