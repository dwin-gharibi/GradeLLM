from __future__ import annotations

from gradellm.integrations import connectors, lms, platforms, providers
from gradellm.integrations.catalogue import install
from gradellm.integrations.catalogue_dev import install_dev_connectors
from gradellm.integrations.catalogue_extensions import EXTENSION_SPECS
from gradellm.integrations.catalogue_lms import install_lms_connectors
from gradellm.integrations.catalogue_notify import install_notify_connectors
from gradellm.integrations.catalogue_work import install_work_connectors

provider_modules = providers.register_all()

installed = [
    *install_notify_connectors(),
    *install_work_connectors(),
    *install_lms_connectors(),
    *install_dev_connectors(),
    *install(EXTENSION_SPECS),
]

__all__ = [
    "connectors",
    "installed",
    "lms",
    "platforms",
    "provider_modules",
    "providers",
]
