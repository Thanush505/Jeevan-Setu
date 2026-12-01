"""
Tests for Dr. Setu AI 'New Chat' button and backend conversation thread isolation
in both Patient Chat and General Chat modes.
"""

from pathlib import Path
from unittest.mock import patch

import pytest

from app import create_app
from database.db import db
from models.user_model import User
from services.auth_service import AuthService


ROOT_DIR = Path(__file__).resolve().parents[2]
DOCTOR_CHAT_HTML = ROOT_DIR / "Jeevan_setu_frontend" / "Doctor" / "Doctor_patient_summary_ai" / "Doctor_patient_summary_ai.html"
NURSE_CHAT_HTML = ROOT_DIR / "Jeevan_setu_frontend" / "Nurse" / "Nurse_patient_summary_ai" / "Nurse_patient_summary_ai.html"
CHATBOT_JS = ROOT_DIR / "Jeevan_setu_frontend" / "static" / "js" / "jeevan_setu_rag_chatbot.js"


@pytest.fixture
def chat_app():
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


def test_new_chat_button_present_in_doctor_and_nurse_headers_and_js():
    for html_path in (DOCTOR_CHAT_HTML, NURSE_CHAT_HTML):
        html = html_path.read_text(encoding="utf-8")
        assert 'id="new-chat-btn"' in html
        assert 'onclick="startNewChat()"' in html
        assert "New Chat" in html

    js = CHATBOT_JS.read_text(encoding="utf-8")
    for token in (
        "async function startNewChat()",
        "if (isStartingNewChat || isSending) return;",
        "clientConversationHistory[scopeKey] = [];",
        "activeChatImageContext = null;",
        "/chatbot/new-chat",
        "window.startNewChat = startNewChat;",
        "conversation_id: activeConversationId",
    ):
        assert token in js, f"Missing expected JS token: {token}"


def test_new_chat_endpoint_patient_and_general_modes_preserve_db_and_isolate_context(chat_app):
    client = chat_app.test_client()

    # Unauthenticated rejected
    assert client.post("/chatbot/new-chat", json={"mode": "general", "require_auth": True}).status_code == 401

    doc_user = User.get_by_id(2)
    with chat_app.app_context():
        doc_tok = AuthService.generate_access_token(doc_user)["access_token"]
    hdrs = {"Authorization": f"Bearer {doc_tok}"}

    before_count = db.execute_query("SELECT COUNT(*) AS cnt FROM chatbot_conversations", fetch="one")["cnt"]

    # 1. Patient Chat mode: generates fresh conversation_id, preserves patient_id, clears image context
    with patch("routes.chatbot_routes.verify_user_patient_access", return_value=(True, None)), \
         patch("routes.chatbot_routes.clear_active_image_context") as mock_clear:
        r_pat = client.post("/chatbot/new-chat", json={"mode": "patient", "patient_id": 1}, headers=hdrs)
        assert r_pat.status_code == 200
        d_pat = r_pat.get_json()
        assert d_pat["success"] is True
        assert d_pat["mode"] == "patient"
        assert d_pat["patient_id"] == 1
        assert d_pat["conversation_id"].startswith("conv-")
        mock_clear.assert_called_once_with(doc_user.id, 1, "patient")

    # 2. Unauthorized patient rejected (403)
    with patch("routes.chatbot_routes.verify_user_patient_access", return_value=(False, "Unauthorized patient")):
        r_forbid = client.post("/chatbot/new-chat", json={"mode": "patient", "patient_id": 999}, headers=hdrs)
        assert r_forbid.status_code == 403

    # 3. General Chat mode: strictly strips patient_id to None and issues distinct conversation_id
    with patch("routes.chatbot_routes.clear_active_image_context") as mock_clear_gen:
        r_gen = client.post("/api/v1/chatbot/new-chat", json={"mode": "general", "patient_id": 1}, headers=hdrs)
        assert r_gen.status_code == 200
        d_gen = r_gen.get_json()
        assert d_gen["success"] is True
        assert d_gen["mode"] == "general"
        assert d_gen["patient_id"] is None
        assert d_gen["conversation_id"].startswith("conv-")
        assert d_gen["conversation_id"] != d_pat["conversation_id"]
        mock_clear_gen.assert_called_once_with(doc_user.id, None, "general")

    # Saved conversations in DB are untouched
    after_count = db.execute_query("SELECT COUNT(*) AS cnt FROM chatbot_conversations", fetch="one")["cnt"]
    assert after_count == before_count
