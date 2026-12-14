"""Allow ``python -m vault_bootstrap``."""

import sys

from vault_bootstrap.app import main

sys.exit(main())
