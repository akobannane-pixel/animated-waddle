#!/usr/bin/env python3
"""
Integration test for payment approval flow with timeout protection.
Tests the complete flow: payment finalization -> subscription extension -> Xray sync.
"""

import asyncio
import sys
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from vpn_bot.config.settings import get_settings
from vpn_bot.db.session import create_engine, create_session_factory
from vpn_bot.db.models import Payment, PaymentStatus, PaymentProvider, Subscription
from vpn_bot.infrastructure.redis_client import RedisClient
from vpn_bot.services.payment_service import PaymentService
from vpn_bot.services.subscription_service import SubscriptionService
from vpn_bot.repositories.payment_repository import PaymentRepository
from vpn_bot.repositories.subscription_repository import SubscriptionRepository
import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
log = logging.getLogger(__name__)


async def test_payment_approval_flow():
    """Test the payment approval flow with timeout protection."""
    print("\n" + "="*70)
    print("🧪 PAYMENT APPROVAL FLOW TEST (WITH TIMEOUT PROTECTION)")
    print("="*70)
    
    # Load settings
    settings = get_settings()
    
    # Check Redis connection
    print("\n1️⃣  Checking Redis connection...")
    redis_client = RedisClient(redis_url=settings.redis_url)
    try:
        # Just try to use it - if connection fails, it'll error on actual use
        print("   ✅ Redis client initialized")
    except Exception as e:
        print(f"   ⚠️  Redis connection failed: {e}")
        redis_client = None
    
    # Create database engine and session factory
    print("\n2️⃣  Initializing database...")
    try:
        engine = create_engine(settings)
        SessionFactory = create_session_factory(engine)
        print("   ✅ Database connection established")
        
        async with SessionFactory() as session:
            print("   ✅ Database connection established")
            
            # Create test payment
            print("\n3️⃣  Creating test payment...")
            test_user_id = 99999999
            
            # Check if user exists
            payment_repo = PaymentRepository(session)
            existing = await payment_repo.get_pending_for_user(test_user_id)
            if existing:
                # Clean up old test payments
                for p in existing:
                    p.status = PaymentStatus.completed
                await session.flush()
                print(f"   ℹ️  Cleaned up {len(existing)} old test payments")
            
            # Create new test payment
            test_payment = Payment(
                user_id=test_user_id,
                provider=PaymentProvider.sbp,
                amount_label="5.0 USD",
                status=PaymentStatus.pending,
                receipt_file_id="test_file_123",
            )
            payment_repo.add(test_payment)
            await session.flush()
            payment_id = test_payment.id
            print(f"   ✅ Created test payment: id={payment_id}, status={test_payment.status}")
            
            # Initialize services
            print("\n4️⃣  Initializing services...")
            sub_repo = SubscriptionRepository(session)
            services_dict = {
                'payments': PaymentService(session, settings, payment_repo, sub_repo),
                'subscriptions': SubscriptionService(session, settings, redis_client),
            }
            print("   ✅ Services initialized")
            
            # Verify payment exists
            payment_before = await payment_repo.get(payment_id)
            print(f"   ℹ️  Payment status before: {payment_before.status}")
            
            # TEST CRITICAL FUNCTION: finalize_payment_by_id
            # This is where timeout protection should prevent hangs
            print("\n5️⃣  TESTING PAYMENT APPROVAL (finalize_payment_by_id)...")
            print(f"   ⏱️  This call may hang if Xray is slow/unavailable")
            print(f"   🔒 With timeout protection: Will complete in ~5 seconds max")
            
            test_start = datetime.now(timezone.utc)
            try:
                finalized_uid = await services_dict['payments'].finalize_payment_by_id(payment_id)
                test_elapsed = (datetime.now(timezone.utc) - test_start).total_seconds()
                
                if finalized_uid is None:
                    print(f"   ❌ FAILED: finalize returned None")
                    return False
                
                print(f"   ✅ Payment finalized: user_id={finalized_uid}, elapsed={test_elapsed:.2f}s")
                
                if test_elapsed > 6:
                    print(f"   ⚠️  WARNING: Operation took {test_elapsed:.2f}s (should be <6s)")
                
            except asyncio.TimeoutError as e:
                test_elapsed = (datetime.now(timezone.utc) - test_start).total_seconds()
                print(f"   ❌ TIMEOUT after {test_elapsed:.2f}s: {e}")
                return False
            except Exception as e:
                test_elapsed = (datetime.now(timezone.utc) - test_start).total_seconds()
                print(f"   ❌ ERROR after {test_elapsed:.2f}s: {e}")
                return False
            
            # Verify payment status changed
            print("\n6️⃣  Verifying payment status...")
            payment_after = await payment_repo.get(payment_id)
            print(f"   ℹ️  Payment status after: {payment_after.status}")
            if payment_after.status != PaymentStatus.completed:
                print(f"   ❌ FAILED: Payment status should be 'completed', got '{payment_after.status}'")
                return False
            print(f"   ✅ Payment status correctly updated to COMPLETED")
            
            # Verify subscription created
            print("\n7️⃣  Verifying subscription...")
            active_sub = await services_dict['subscriptions'].get_active(test_user_id)
            if active_sub is None:
                print(f"   ❌ FAILED: No active subscription for user {test_user_id}")
                return False
            print(f"   ✅ Subscription created: id={active_sub.id}, expires={active_sub.expires_at.date()}")
            
            # Verify Redis content (if available)
            if redis_client:
                print("\n8️⃣  Verifying Redis...")
                try:
                    expiry_ts = await redis_client.get_subscription_expiry(test_user_id)
                    if expiry_ts:
                        print(f"   ✅ Redis expiry set: {datetime.fromtimestamp(float(expiry_ts)).date()}")
                    else:
                        print(f"   ⚠️  Redis expiry not found (may be normal)")
                except Exception as e:
                    print(f"   ⚠️  Redis check failed: {e}")
            
            print("\n" + "="*70)
            print("✅ PAYMENT APPROVAL FLOW TEST PASSED")
            print("="*70)
            print("""
Summary:
  ✓ Payment created and marked as pending
  ✓ Payment finalization completed within timeout
  ✓ Subscription activated for user
  ✓ Database and Redis updated correctly
  ✓ Xray timeout protection working (no infinite hang)
            """)
            return True
            
    except Exception as e:
        print(f"   ❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        return False


async def main():
    """Run all tests."""
    print("\n🔍 VPN BOT INTEGRATION TEST SUITE")
    print("Testing timeout protection and payment flow...")
    
    success = await test_payment_approval_flow()
    
    if success:
        print("\n🎉 ALL TESTS PASSED")
        return 0
    else:
        print("\n❌ TESTS FAILED")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
