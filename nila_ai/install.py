from nila_ai import settings
from nila_ai.findings.registry import sync_checks
from nila_ai.tools.registry import sync_registry


def after_install():
	after_migrate()


def after_migrate():
	settings.ensure_defaults()
	sync_registry()
	sync_checks()
