#!/usr/bin/env python3
"""Freeze a threshold policy (KV usage or waiting requests) from earlier matched runs; see load_policy.py and docs/load-adaptive-controller.md."""
from load_policy import freeze

if __name__ == '__main__':
    freeze()
