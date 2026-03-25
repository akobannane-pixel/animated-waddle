#!/usr/bin/env python3
"""Simple test to verify that functions are properly defined and callable."""

import asyncio
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

# Just check that imports work
try:
    from vpn_bot.handlers.admin import _process_approve_all_background, _process_reason_all_background
    print("✅ Successfully imported _process_approve_all_background")
    print("✅ Successfully imported _process_reason_all_background")
except ImportError as e:
    print(f"❌ Import error: {e}")
    sys.exit(1)

# Check function signatures
import inspect

sig1 = inspect.signature(_process_approve_all_background)
print(f"\n📋 _process_approve_all_background signature: {sig1}")
params1 = list(sig1.parameters.keys())
expected1 = ['user_id', 'user_payments', 'admin_id', 'services', 'query_bot', 'action_id']
assert params1 == expected1, f"Expected params {expected1}, got {params1}"
print(f"✅ Function parameters match: {params1}")

sig2 = inspect.signature(_process_reason_all_background)
print(f"\n📋 _process_reason_all_background signature: {sig2}")
params2 = list(sig2.parameters.keys())
expected2 = ['user_id', 'user_payments', 'reason', 'admin_id', 'services', 'message_bot', 'message_chat_id', 'message_id', 'action_id']
assert params2 == expected2, f"Expected params {expected2}, got {params2}"
print(f"✅ Function parameters match: {params2}")

# Check that functions are coroutines
assert asyncio.iscoroutinefunction(_process_approve_all_background), "Function should be async"
assert asyncio.iscoroutinefunction(_process_reason_all_background), "Function should be async"
print("\n✅ Both functions are async (coroutines)")

print("\n" + "="*60)
print("✅ ALL TESTS PASSED!")
print("="*60)
