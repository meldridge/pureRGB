"""Tests for the randomizer, run against a built ROM by tools/test_randomizer.py.

harness holds the CPU interpreter and the helpers the groups share; each other
module is one group, with a run(ctx, check) that tools/test_randomizer.py calls.
"""

GROUPS = ("species", "trainers", "replay", "saves", "items", "shops", "trades", "rosters", "dialogue")
