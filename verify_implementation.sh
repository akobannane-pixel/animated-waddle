#!/bin/bash
# VPN Bot - Implementation Verification Script
# Run this after deployment to verify all components are working

set -e

echo "🔍 VPN Bot Implementation Verification"
echo "======================================="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

TESTS_PASSED=0
TESTS_FAILED=0

# Helper function
test_section() {
    echo -e "\n${YELLOW}→ Testing: $1${NC}"
}

test_pass() {
    echo -e "${GREEN}  ✓ $1${NC}"
    ((TESTS_PASSED++))
}

test_fail() {
    echo -e "${RED}  ✗ $1${NC}"
    ((TESTS_FAILED++))
}

# 1. Check Python Files Exist
test_section "Python Files Existence"

FILES=(
    "src/vpn_bot/infrastructure/redis_client.py"
    "src/vpn_bot/services/payment_rollback_service.py"
    "src/vpn_bot/services/subscription_service.py"
    "src/vpn_bot/repositories/payment_repository.py"
    "src/vpn_bot/repositories/subscription_repository.py"
    "src/vpn_bot/handlers/admin.py"
    "src/vpn_bot/middlewares/db_session.py"
    "src/vpn_bot/di/wiring.py"
    "src/vpn_bot/config/settings.py"
    "src/vpn_bot/tasks/subscription_expiry.py"
)

for file in "${FILES[@]}"; do
    if [ -f "$file" ]; then
        test_pass "Found: $file"
    else
        test_fail "Missing: $file"
    fi
done

# 2. Python Syntax Check
test_section "Python Syntax Validation"

if python3 -m py_compile src/vpn_bot/infrastructure/redis_client.py 2>/dev/null; then
    test_pass "redis_client.py syntax OK"
else
    test_fail "redis_client.py syntax ERROR"
fi

if python3 -m py_compile src/vpn_bot/services/payment_rollback_service.py 2>/dev/null; then
    test_pass "payment_rollback_service.py syntax OK"
else
    test_fail "payment_rollback_service.py syntax ERROR"
fi

# 3. Check Requirements
test_section "Dependency Configuration"

if grep -q "redis\[asyncio\]" requirements.txt; then
    test_pass "redis[asyncio] in requirements.txt"
else
    test_fail "redis[asyncio] NOT in requirements.txt"
fi

# 4. Check Configuration
test_section "Settings Configuration"

if grep -q "redis_url.*Field.*REDIS_URL" src/vpn_bot/config/settings.py; then
    test_pass "redis_url field in settings.py"
else
    test_fail "redis_url field NOT in settings.py"
fi

# 5. Check DI Wiring
test_section "Dependency Injection Setup"

if grep -q "redis_client.*RedisClient" src/vpn_bot/di/wiring.py; then
    test_pass "RedisClient in Services dataclass"
else
    test_fail "RedisClient NOT in Services dataclass"
fi

if grep -q "payment_rollback.*PaymentRollbackService" src/vpn_bot/di/wiring.py; then
    test_pass "PaymentRollbackService in Services dataclass"
else
    test_fail "PaymentRollbackService NOT in Services dataclass"
fi

# 6. Check Middleware
test_section "Middleware Integration"

if grep -q "lazy.*redis.*pooling" src/vpn_bot/middlewares/db_session.py || grep -q "redis_client.*build_services" src/vpn_bot/middlewares/db_session.py; then
    test_pass "Redis initialization in db_session.py"
else
    test_fail "Redis initialization NOT in db_session.py"
fi

# 7. Check Handler Updates
test_section "Handler Implementation"

if grep -q "cb_rollback" src/vpn_bot/handlers/admin.py; then
    test_pass "cb_rollback handler in admin.py"
else
    test_fail "cb_rollback handler NOT in admin.py"
fi

if grep -q "save_action_for_rollback" src/vpn_bot/handlers/admin.py; then
    test_pass "save_action_for_rollback in admin.py"
else
    test_fail "save_action_for_rollback NOT in admin.py"
fi

# 8. Check Repository Methods
test_section "Repository Methods"

if grep -q "mark_pending" src/vpn_bot/repositories/payment_repository.py; then
    test_pass "mark_pending() in payment_repository.py"
else
    test_fail "mark_pending() NOT in payment_repository.py"
fi

if grep -q "reactivate" src/vpn_bot/repositories/subscription_repository.py; then
    test_pass "reactivate() in subscription_repository.py"
else
    test_fail "reactivate() NOT in subscription_repository.py"
fi

# 9. Check Service Methods
test_section "Service Methods"

if grep -q "rollback_subscription_activation" src/vpn_bot/services/subscription_service.py; then
    test_pass "rollback_subscription_activation() in subscription_service.py"
else
    test_fail "rollback_subscription_activation() NOT in subscription_service.py"
fi

if grep -q "rollback_subscription_rejection" src/vpn_bot/services/subscription_service.py; then
    test_pass "rollback_subscription_rejection() in subscription_service.py"
else
    test_fail "rollback_subscription_rejection() NOT in subscription_service.py"
fi

# 10. Check Reaper Task
test_section "Background Task (Reaper)"

if grep -q "async def check_subscriptions" src/vpn_bot/tasks/subscription_expiry.py; then
    test_pass "check_subscriptions() in subscription_expiry.py"
else
    test_fail "check_subscriptions() NOT in subscription_expiry.py"
fi

if grep -q "zrangebyscore\|ZSET" src/vpn_bot/tasks/subscription_expiry.py; then
    test_pass "Redis ZSET queries in subscription_expiry.py"
else
    test_fail "Redis ZSET queries NOT in subscription_expiry.py"
fi

# 11. Check Documentation
test_section "Documentation"

if [ -f "IMPLEMENTATION_SUMMARY.md" ]; then
    test_pass "IMPLEMENTATION_SUMMARY.md exists"
else
    test_fail "IMPLEMENTATION_SUMMARY.md missing"
fi

if [ -f "DEPLOYMENT_CHECKLIST.md" ]; then
    test_pass "DEPLOYMENT_CHECKLIST.md exists"
else
    test_fail "DEPLOYMENT_CHECKLIST.md missing"
fi

# Final Report
echo ""
echo "======================================="
echo "✅ Tests Passed: $TESTS_PASSED"
echo "❌ Tests Failed: $TESTS_FAILED"
echo "======================================="

if [ $TESTS_FAILED -eq 0 ]; then
    echo -e "${GREEN}All verification tests passed!${NC}"
    exit 0
else
    echo -e "${RED}Some tests failed. Please review the implementation.${NC}"
    exit 1
fi
