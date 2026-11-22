"""
dev_smtp_sink.py — Zero-dependency Local Development SMTP Sink for Jeevan Setu.

Run locally when testing real SMTP socket delivery without sending external emails:
    python dev_smtp_sink.py

Then set in Jeevan-Setu-Final/.env:
    SMTP_HOST=127.0.0.1
    SMTP_PORT=1025
    SMTP_SENDER_EMAIL=noreply@jeevansetu.local
    SMTP_USE_TLS=false
    SMTP_USE_SSL=false

Captured messages are saved to JEEVAN_SETU/dev_mail_outbox/ without logging reset tokens to stdout.
"""

import asyncio
import email
import json
import os
import secrets
from datetime import datetime
from email.policy import default as default_email_policy

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTBOX_DIR = os.path.join(BASE_DIR, "dev_mail_outbox")


def save_captured_message(rcpt_tos, raw_bytes):
    os.makedirs(OUTBOX_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = f"smtp_{stamp}_{secrets.token_hex(4)}"

    eml_path = os.path.join(OUTBOX_DIR, f"{base_name}.eml")
    with open(eml_path, "wb") as f:
        f.write(raw_bytes)

    parsed = email.message_from_bytes(raw_bytes, policy=default_email_policy)
    html_part = parsed.get_body(preferencelist=("html",))
    text_part = parsed.get_body(preferencelist=("plain",))
    html_content = html_part.get_content() if html_part else ""
    text_content = text_part.get_content() if text_part else ""

    if html_content:
        with open(os.path.join(OUTBOX_DIR, f"{base_name}.html"), "w", encoding="utf-8") as f:
            f.write(html_content)
        with open(os.path.join(OUTBOX_DIR, "latest_reset_preview.html"), "w", encoding="utf-8") as f:
            f.write(html_content)

    meta = {
        "id": base_name,
        "created_at": datetime.now().isoformat(),
        "to": ", ".join(rcpt_tos),
        "subject": str(parsed.get("Subject", "")),
        "text_body": text_content,
        "html_file": f"{base_name}.html" if html_content else None,
        "eml_file": f"{base_name}.eml",
    }
    with open(os.path.join(OUTBOX_DIR, "latest_reset_preview.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    print(f"[DEV SMTP SINK] Captured email -> dev_mail_outbox/{base_name}.eml (subject={meta['subject']!r})")


async def handle_smtp_client(reader, writer):
    writer.write(b"220 localhost JeevanSetu Dev SMTP Sink\r\n")
    await writer.drain()

    rcpt_tos = []
    in_data = False
    data_lines = []

    try:
        while True:
            line = await reader.readline()
            if not line:
                break

            if in_data:
                if line in (b".\r\n", b".\n"):
                    in_data = False
                    raw_msg = b"".join(
                        l[1:] if l.startswith(b"..") else l
                        for l in data_lines
                    )
                    save_captured_message(rcpt_tos, raw_msg)
                    data_lines.clear()
                    rcpt_tos.clear()
                    writer.write(b"250 OK message stored in local dev_mail_outbox\r\n")
                    await writer.drain()
                else:
                    data_lines.append(line)
                continue

            text = line.decode("utf-8", errors="replace").strip()
            upper = text.upper()

            if upper.startswith("EHLO") or upper.startswith("HELO"):
                writer.write(b"250-localhost Hello\r\n250 SIZE 10485760\r\n")
            elif upper.startswith("MAIL FROM:"):
                rcpt_tos = []
                writer.write(b"250 OK\r\n")
            elif upper.startswith("RCPT TO:"):
                addr = text.split(":", 1)[1].strip().strip("<>")
                rcpt_tos.append(addr)
                writer.write(b"250 OK\r\n")
            elif upper == "DATA":
                in_data = True
                data_lines = []
                writer.write(b"354 End data with <CR><LF>.<CR><LF>\r\n")
            elif upper == "RSET":
                rcpt_tos.clear()
                data_lines.clear()
                writer.write(b"250 OK\r\n")
            elif upper == "NOOP":
                writer.write(b"250 OK\r\n")
            elif upper == "QUIT":
                writer.write(b"221 Bye\r\n")
                await writer.drain()
                break
            else:
                writer.write(b"502 Command not implemented\r\n")
            await writer.drain()
    finally:
        writer.close()
        await writer.wait_closed()


async def main():
    host = os.getenv("DEV_SMTP_SINK_HOST", "127.0.0.1")
    port = int(os.getenv("DEV_SMTP_SINK_PORT", 1025))
    server = await asyncio.start_server(handle_smtp_client, host, port)
    print(f"[DEV SMTP SINK] Listening on {host}:{port} -> saving emails to {OUTBOX_DIR}")
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
