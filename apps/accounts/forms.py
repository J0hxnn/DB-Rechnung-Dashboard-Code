from django.contrib.auth.forms import AuthenticationForm


class LoginForm(AuthenticationForm):
    """Login ohne Paste-Sperre; Passwortmanager erkennen die Felder (T-029)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs["autocomplete"] = "username"
        self.fields["password"].widget.attrs["autocomplete"] = "current-password"
