#!/usr/bin/env python3
"""Add the secrets to the PyHSS configuration.

PyHSS reads a single YAML file and cannot take a secret from anywhere else.
This runs in an init container: it reads the configuration without secrets
from the ConfigMap, adds them from the environment, and writes the result to a
volume in memory.

Usage: render-config.py TEMPLATE OUTPUT
"""

import os
import sys
from pathlib import Path
from urllib.parse import quote

import yaml

template, output = (Path(arg) for arg in sys.argv[1:])
config = yaml.safe_load(template.read_text(encoding="utf-8"))

# PyHSS pastes the password into a URL without escaping it.
config["database"]["password"] = quote(os.environ["DATABASE_PASSWORD"], safe="")

if provisioning_key := os.environ.get("PROVISIONING_KEY"):
    config["hss"]["lock_provisioning"] = True
    config["hss"]["provisioning_key"] = provisioning_key

output.touch(mode=0o600)
output.write_text(yaml.safe_dump(config), encoding="utf-8")
