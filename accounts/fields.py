from django.db import models


class CIEmailField(models.EmailField):
    """Email stored as PostgreSQL citext so uniqueness ignores case.

    Django 5.2 removed django.contrib.postgres.fields.CITextField for new
    models. This field keeps the approved citext column type.
    """

    def db_type(self, connection):
        return "citext"
