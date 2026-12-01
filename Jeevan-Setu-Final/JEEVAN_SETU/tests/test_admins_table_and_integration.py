"""
Tests A-H for Jeevan Setu `admins` database table creation, schema integrity,
idempotent migration, admin authentication, profile persistence, RBAC security,
and portal compatibility.
"""

import pytest

from app import create_app
from database.db import db
from database.migration_manager import MigrationManager
from models.user_model import User
from services.auth_service import AuthService


@pytest.fixture
def admin_app():
    app = create_app()
    app.config.update(
        TESTING=True,
        DEBUG=False,
        ENV="testing",
        IS_PRODUCTION=False,
        SECRET_KEY="s" * 64,
        JWT_SECRET_KEY="j" * 64,
    )
    return app


def test_a_b_admins_table_exists_with_expected_schema_and_indexes():
    tables = [list(r.values())[0] for r in (db.execute_query("SHOW TABLES LIKE 'admins'", fetch=True) or [])]
    assert "admins" in tables

    cols = {r["Field"]: r for r in (db.execute_query("DESCRIBE admins", fetch=True) or [])}
    for required_col in (
        "admin_id",
        "user_id",
        "username",
        "password_hash",
        "full_name",
        "email",
        "admin_level",
        "department",
        "is_active",
        "last_login_at",
        "created_at",
        "updated_at",
    ):
        assert required_col in cols, f"Missing column {required_col} in admins"

    assert cols["admin_id"]["Key"] == "PRI"
    assert cols["username"]["Key"] == "UNI"
    assert cols["email"]["Key"] == "UNI"

    # Verify existing admin accounts from users are backfilled without duplicates
    users_admins = db.execute_query("SELECT user_id, username FROM users WHERE role = 'admin' OR role_id = 1", fetch=True) or []
    admins_rows = db.execute_query("SELECT admin_id, user_id, username FROM admins", fetch=True) or []
    admin_usernames = {r["username"] for r in admins_rows}
    for u in users_admins:
        assert u["username"] in admin_usernames
    assert len(admins_rows) == len({r["username"] for r in admins_rows})


def test_f_duplicate_migration_run_is_idempotent():
    mm = MigrationManager()
    assert mm.is_migration_applied("015_create_admins_table") is True
    before_cnt = db.execute_query("SELECT COUNT(*) AS cnt FROM admins", fetch="one")["cnt"]
    applied = mm.run_migrations()
    assert applied == 0
    after_cnt = db.execute_query("SELECT COUNT(*) AS cnt FROM admins", fetch="one")["cnt"]
    assert after_cnt == before_cnt


def test_c_d_e_g_admin_auth_persistence_and_rbac_security(admin_app):
    client = admin_app.test_client()
    uid = None
    try:
        uid = User.create(
            username="__test_admin_table_probe__",
            password="AdminProbePass#2026!",
            full_name="Probe Admin",
            email="admin.table.probe@jeevansetu.test",
            role="admin",
            department="Administration",
        )

        # Verify admins row created alongside users row
        a_row = db.execute_query(
            "SELECT admin_id, user_id, username, full_name, email, is_active FROM admins WHERE user_id = %s",
            (uid,),
            fetch="one",
        )
        assert a_row is not None
        assert a_row["username"] == "__test_admin_table_probe__"

        # Test C: Admin login via API updates last_login_at and issues JWT
        r_login = client.post(
            "/api/v1/auth/login",
            json={"username": "__test_admin_table_probe__", "password": "AdminProbePass#2026!"},
        )
        assert r_login.status_code == 200
        token = r_login.get_json()["data"]["token"]
        hdrs = {"Authorization": f"Bearer {token}"}

        a_after_login = db.execute_query("SELECT last_login_at FROM admins WHERE user_id = %s", (uid,), fetch="one")
        assert a_after_login["last_login_at"] is not None

        # Test D: /api/v1/auth/me returns admin_details & profile update syncs admins table
        r_me = client.get("/api/v1/auth/me", headers=hdrs)
        assert r_me.status_code == 200
        assert r_me.get_json()["data"]["admin_details"]["admin_id"] == a_row["admin_id"]

        r_upd = client.put(
            "/api/v1/auth/profile",
            json={"full_name": "Updated Probe Admin", "email": "admin.table.updated@jeevansetu.test"},
            headers=hdrs,
        )
        assert r_upd.status_code == 200
        a_updated = db.execute_query("SELECT full_name, email FROM admins WHERE user_id = %s", (uid,), fetch="one")
        assert a_updated["full_name"] == "Updated Probe Admin"
        assert a_updated["email"] == "admin.table.updated@jeevansetu.test"

        # Test E: Unauthorized / non-admin cannot access protected admin endpoints
        assert client.get("/api/v1/users/system-settings").status_code == 401
        doc_user = User.get_by_id(2)
        with admin_app.app_context():
            doc_tok = AuthService.generate_access_token(doc_user)["access_token"]
        assert client.get("/api/v1/users/system-settings", headers={"Authorization": f"Bearer {doc_tok}"}).status_code == 403

        # Admin can access system-settings which includes 'admins' count
        r_health = client.get("/api/v1/users/system-settings", headers=hdrs)
        assert r_health.status_code == 200
        assert r_health.get_json()["data"]["database_and_system"]["table_counts"]["admins"] >= 1
    finally:
        if uid is not None:
            db.execute_query("DELETE FROM audit_logs WHERE user_id = %s", (uid,))
            db.execute_query("DELETE FROM token_blacklist WHERE user_id = %s", (uid,))
            db.execute_query("DELETE FROM admins WHERE user_id = %s", (uid,))
            db.execute_query("DELETE FROM users WHERE user_id = %s", (uid,))
