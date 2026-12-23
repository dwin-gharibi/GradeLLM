from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SECURITY_MD = REPO_ROOT / "SECURITY.md"
SECURITY_TXT = REPO_ROOT / "frontend" / "public" / ".well-known" / "security.txt"


def test_security_md_documents_private_disclosure_channel():
    text = SECURITY_MD.read_text(encoding="utf-8")
    assert "security/advisories/new" in text
    assert ".example" not in text
    assert "security.txt" in text
    assert "Acknowledgement" in text


def test_security_txt_follows_rfc9116_basics():
    assert SECURITY_TXT.is_file()
    text = SECURITY_TXT.read_text(encoding="utf-8")
    assert "Contact: https://" in text
    assert ".example" not in text
    assert "Expires:" in text
    assert "Preferred-Languages:" in text
    assert "Policy: https://" in text
    assert "Canonical: https://" in text
