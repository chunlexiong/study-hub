from django.conf import settings
from django.db import models


class GoogleConnection(models.Model):
    """One user's encrypted Google OAuth credentials; never expose to templates."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='google_connection',
    )
    encrypted_credentials = models.TextField()
    connected_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Google connection for user {self.user_id}'
