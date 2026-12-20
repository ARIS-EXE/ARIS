from app_paths import PROFILE_DB_PATH

from licensing.subscription_manager import (
    check_subscription_status,
    TRIAL_ACTIVE,
    PAID_ACTIVE,
    FREE,
    CLOCK_ROLLBACK,
    SUBSCRIPTION_ERROR,
)


# Идентификаторы платных функций
EXTENDED_ANALYTICS = "extended_analytics"
DELIVERY_OPTIONS = "delivery_options"
COMMISSION_FORMULA = "commission_formula"

PREMIUM_FEATURES = frozenset({
    EXTENDED_ANALYTICS,
    DELIVERY_OPTIONS,
    COMMISSION_FORMULA,
})


def check_feature_access(
    feature,
    profile_db_path=PROFILE_DB_PATH,
    *,
    public_key=None,
    now=None,
):
    """
    Проверяет доступность конкретной платной функции.
    """

    if feature not in PREMIUM_FEATURES:
        raise ValueError(
            f"Неизвестная платная функция: {feature}"
        )

    subscription = check_subscription_status(
        profile_db_path,
        public_key=public_key,
        now=now,
    )

    status = subscription["status"]

    allowed = (
        subscription["premium_access"] is True
        and status in (TRIAL_ACTIVE, PAID_ACTIVE)
    )

    if allowed:
        reason = "allowed"

    elif status == FREE:
        reason = "subscription_required"

    elif status == CLOCK_ROLLBACK:
        reason = "clock_rollback"

    else:
        reason = "subscription_error"

    return {
        "feature": feature,
        "allowed": allowed,
        "reason": reason,
        "subscription_status": status,
    }