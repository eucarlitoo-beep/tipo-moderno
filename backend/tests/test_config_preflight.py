from check_config import validate_production_env


def test_production_preflight_requires_live_keys_and_https_origin():
    errors, _warnings = validate_production_env({
        "MONGO_URL": "mongodb+srv://mongo.example/nexus",
        "DB_NAME": "nexus",
        "CLERK_PUBLISHABLE_KEY": "pk_test_example",
        "CLERK_SECRET_KEY": "sk_test_example",
        "ADMIN_USER_IDS": "user_admin",
        "CORS_ORIGINS": "http://localhost:3000",
    })

    assert any("pk_live_" in error for error in errors)
    assert any("sk_live_" in error for error in errors)
    assert any("HTTPS" in error for error in errors)


def test_production_preflight_accepts_required_settings_without_exposing_secrets():
    errors, warnings = validate_production_env({
        "MONGO_URL": "mongodb+srv://mongo.example/nexus",
        "DB_NAME": "nexus",
        "CLERK_PUBLISHABLE_KEY": "pk_live_example",
        "CLERK_SECRET_KEY": "sk_live_example",
        "ADMIN_USER_IDS": "user_admin",
        "CORS_ORIGINS": "https://app.example.com",
    })

    assert errors == []
    assert warnings
