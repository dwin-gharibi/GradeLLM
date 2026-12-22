from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SECURITY_MD = REPO_ROOT / "SECURITY.md"
SECURITY_TXT = REPO_ROOT / "frontend" / "public" / ".well-known" / "security.txt"


def test_security_md_documents_private_disclosure_channel():
    text = SECURITY_MD.read_text(encoding="utf-8")
    assert "security@gradellm.example" in text
    assert "security.txt" in text
    assert "GitHub Security Advisories" in text
    assert "Acknowledgement" in text


def test_security_txt_follows_rfc9116_basics():
    assert SECURITY_TXT.is_file()
    text = SECURITY_TXT.read_text(encoding="utf-8")
    assert "Contact: mailto:" in text
    assert "Expires:" in text
    assert "Preferred-Languages:" in text
    assert "Policy:" in text
