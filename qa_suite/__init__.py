"""Reproducible QA tooling for the existing application (never production routes)."""
import os
import sys

# Allows replaying the untouched pre-fix application with the same final test
# harness. This affects QA subprocess imports only, never deployed app behavior.
if os.environ.get('OMTC_QA_APPLICATION_ROOT'):
    sys.path.insert(0,os.environ['OMTC_QA_APPLICATION_ROOT'])
