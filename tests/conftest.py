import importlib.util
import os
from collections.abc import Iterator

import pytest

HAS_DJANGO = importlib.util.find_spec("django") is not None

if HAS_DJANGO:
    import django
    from django.apps import apps
    from django.core.management import call_command

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.django_settings")
    django.setup()

    @pytest.fixture(scope="session", autouse=True)
    def _setup_django_db() -> None:
        call_command("migrate", run_syncdb=True, verbosity=0)

    @pytest.fixture(autouse=True)
    def _clean_django_db() -> Iterator[None]:
        yield
        for model in reversed(list(apps.get_app_config("django_app").get_models())):
            if not model._meta.proxy and not model._meta.abstract:
                model._base_manager.all().delete()
