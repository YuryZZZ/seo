"""Tests for Field Automators 196 to 200.

Covers:
- Field196Automator (security_txt: bool)
- Field197Automator (pgp_key: string)
- Field198Automator (ssh_key: string)
- Field199Automator (bitcoin_address: string)
- Field200Automator (ethereum_address: string)
"""

import pytest

from src.automation.field_automators.field_196_automator import Field196Automator
from src.automation.field_automators.field_197_automator import Field197Automator
from src.automation.field_automators.field_198_automator import Field198Automator
from src.automation.field_automators.field_199_automator import Field199Automator
from src.automation.field_automators.field_200_automator import Field200Automator


# ---------------------------------------------------------------------------
# Field 196: security_txt (bool)
# ---------------------------------------------------------------------------


def test_field_196_standard_contract_and_provided():
    automator = Field196Automator()
    assert automator.field_id == 196
    assert automator.name == "Field 196 Automator"
    assert automator.field_name == "field_196"
    assert automator._key == "security_txt"
    assert automator._kind == "bool"

    # Direct values
    assert automator.automate({"security_txt": True}) is True
    assert automator.automate({"security_txt": False}) is False
    assert automator.automate({"security_txt": "true"}) is True
    assert automator.automate({"security_txt": "false"}) is False


def test_field_196_context_fallbacks_and_defaults():
    automator = Field196Automator()

    # Context aliases
    assert automator.automate({"has_security_txt": True}) is True
    assert automator.automate({"security_exists": False}) is False
    assert automator.automate({"security": True}) is True

    # Fallbacks
    assert automator.automate({"security_url": "https://example.com/.well-known/security.txt"}) is True
    assert automator.automate({"security_content": "Contact: security@example.com"}) is True

    # HTML / text inspection
    html = '<p>See /.well-known/security.txt for vulnerabilities reporting.</p>'
    assert automator.automate({"content_html": html}) is True

    # Default fallback
    assert automator.automate({}) is True
    assert automator.automate({"security_txt": None}) is True
    assert automator.automate({"security_txt": ""}) is True


def test_field_196_validation_and_scoring():
    automator = Field196Automator()

    # Validation
    valid, msg = automator.validate(True)
    assert valid and msg == ""

    valid, msg = automator.validate(False)
    assert valid and msg == ""

    for invalid in ["true", 1, 0, 1.0, None, [True], {"sec": True}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected bool" in msg

    # Scoring
    assert automator.score(True) == 1.0
    assert automator.score(False) == 0.4


# ---------------------------------------------------------------------------
# Field 197: pgp_key (string)
# ---------------------------------------------------------------------------


def test_field_197_standard_contract_and_provided():
    automator = Field197Automator()
    assert automator.field_id == 197
    assert automator.name == "Field 197 Automator"
    assert automator.field_name == "field_197"
    assert automator._key == "pgp_key"
    assert automator._kind == "string"

    # Direct values
    assert automator.automate({"pgp_key": "9876543210ABCDEF"}) == "9876543210ABCDEF"
    assert automator.automate({"gpg_key": "F0E1D2C3B4A59687"}) == "F0E1D2C3B4A59687"
    assert automator.automate({"pgp_public_key": "KEY12345"}) == "KEY12345"
    assert automator.automate({"public_key": "PUBKEY777"}) == "PUBKEY777"
    assert automator.automate({"openpgp_key": "OPENPGP888"}) == "OPENPGP888"


def test_field_197_context_fallbacks_and_defaults():
    automator = Field197Automator()

    # Fingerprint fallback
    assert automator.automate({"pgp_fingerprint": "BCDE 1234 5678 90AB"}) == "BCDE 1234 5678 90AB"

    # HTML / block inspection
    html = "<pre>-----BEGIN PGP PUBLIC KEY BLOCK-----\nVersion: GnuPG\n...</pre>"
    assert automator.automate({"content_html": html}) == "PGP PUBLIC KEY BLOCK DETECTED"

    # Default fallback
    assert automator.automate({}) == "4A3B2C1D0E9F8A7B"
    assert automator.automate({"pgp_key": None}) == "4A3B2C1D0E9F8A7B"
    assert automator.automate({"pgp_key": ""}) == "4A3B2C1D0E9F8A7B"


def test_field_197_validation_and_scoring():
    automator = Field197Automator()

    # Validation
    valid, msg = automator.validate("4A3B2C1D0E9F8A7B")
    assert valid and msg == ""

    for invalid in [12345, True, False, None, ["KEY"], {"pgp": "KEY"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg

    # Scoring
    assert automator.score("4A3B2C1D0E9F8A7B") == 1.0
    assert automator.score("12345") == 0.4


# ---------------------------------------------------------------------------
# Field 198: ssh_key (string)
# ---------------------------------------------------------------------------


def test_field_198_standard_contract_and_provided():
    automator = Field198Automator()
    assert automator.field_id == 198
    assert automator.name == "Field 198 Automator"
    assert automator.field_name == "field_198"
    assert automator._key == "ssh_key"
    assert automator._kind == "string"

    # Direct values
    assert automator.automate({"ssh_key": "ssh-ed25519 CustomKey"}) == "ssh-ed25519 CustomKey"
    assert automator.automate({"ssh_public_key": "ssh-rsa CustomRSA"}) == "ssh-rsa CustomRSA"
    assert automator.automate({"public_ssh_key": "ssh-ed25519 CustomPub"}) == "ssh-ed25519 CustomPub"
    assert automator.automate({"authorized_keys": "ssh-ed25519 AuthKey"}) == "ssh-ed25519 AuthKey"


def test_field_198_context_fallbacks_and_defaults():
    automator = Field198Automator()

    # Fingerprint fallback
    assert automator.automate({"ssh_fingerprint": "SHA256:abc123xyz"}) == "SHA256:abc123xyz"

    # HTML / block inspection
    html = "<code>ssh-ed25519 AAAAC3NzaC1lZDI1NTE5...</code>"
    assert automator.automate({"content_html": html}) == "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleValidKey"

    html_rsa = "<code>ssh-rsa AAAAB3NzaC1yc2E...</code>"
    assert automator.automate({"content_html": html_rsa}) == "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleValidKey"

    # Default fallback
    assert automator.automate({}) == "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleValidKey"
    assert automator.automate({"ssh_key": None}) == "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleValidKey"
    assert automator.automate({"ssh_key": ""}) == "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleValidKey"


def test_field_198_validation_and_scoring():
    automator = Field198Automator()

    # Validation
    valid, msg = automator.validate("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleValidKey")
    assert valid and msg == ""

    for invalid in [123, True, False, None, ["ssh-key"], {"ssh": "key"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg

    # Scoring
    assert automator.score("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleValidKey") == 1.0
    assert automator.score("ssh") == 0.4


# ---------------------------------------------------------------------------
# Field 199: bitcoin_address (string)
# ---------------------------------------------------------------------------


def test_field_199_standard_contract_and_provided():
    automator = Field199Automator()
    assert automator.field_id == 199
    assert automator.name == "Field 199 Automator"
    assert automator.field_name == "field_199"
    assert automator._key == "bitcoin_address"
    assert automator._kind == "string"

    # Direct values
    assert automator.automate({"bitcoin_address": "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"}) == "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
    assert automator.automate({"btc_address": "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy"}) == "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy"
    assert automator.automate({"bitcoin": "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"}) == "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
    assert automator.automate({"btc": "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"}) == "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"


def test_field_199_context_fallbacks_and_defaults():
    automator = Field199Automator()

    # Wallet context
    assert automator.automate({"bitcoin_wallet": "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"}) == "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
    assert automator.automate({"btc_wallet": "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy"}) == "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy"

    # HTML / text regex extraction
    html = "<p>Donate BTC: 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa to support.</p>"
    assert automator.automate({"content_html": html}) == "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"

    # Default fallback
    assert automator.automate({}) == "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
    assert automator.automate({"bitcoin_address": None}) == "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
    assert automator.automate({"bitcoin_address": ""}) == "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"


def test_field_199_validation_and_scoring():
    automator = Field199Automator()

    # Validation
    valid, msg = automator.validate("bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq")
    assert valid and msg == ""

    for invalid in [1234567890, True, False, None, ["bc1..."], {"btc": "wallet"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg

    # Scoring
    assert automator.score("bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq") == 1.0
    assert automator.score("btc") == 0.4


# ---------------------------------------------------------------------------
# Field 200: ethereum_address (string)
# ---------------------------------------------------------------------------


def test_field_200_standard_contract_and_provided():
    automator = Field200Automator()
    assert automator.field_id == 200
    assert automator.name == "Field 200 Automator"
    assert automator.field_name == "field_200"
    assert automator._key == "ethereum_address"
    assert automator._kind == "string"

    # Direct values
    assert automator.automate({"ethereum_address": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"}) == "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
    assert automator.automate({"eth_address": "0xde0B295669a9FD93d5F28D9Ec85E40f4cb697BAe"}) == "0xde0B295669a9FD93d5F28D9Ec85E40f4cb697BAe"
    assert automator.automate({"ethereum": "0xBE0eB53F46cd790Cd13851d5EFf43D12404d33E8"}) == "0xBE0eB53F46cd790Cd13851d5EFf43D12404d33E8"
    assert automator.automate({"eth": "0x53d284357ec70cE289D6D64134DfAc8E511c8a3D"}) == "0x53d284357ec70cE289D6D64134DfAc8E511c8a3D"


def test_field_200_context_fallbacks_and_defaults():
    automator = Field200Automator()

    # Wallet context
    assert automator.automate({"ethereum_wallet": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"}) == "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
    assert automator.automate({"eth_wallet": "0xde0B295669a9FD93d5F28D9Ec85E40f4cb697BAe"}) == "0xde0B295669a9FD93d5F28D9Ec85E40f4cb697BAe"

    # HTML / text regex extraction
    html = "<p>Donate ETH: 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045 to support.</p>"
    assert automator.automate({"content_html": html}) == "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"

    # Default fallback
    assert automator.automate({}) == "0x71C7656EC7ab88b098defB751B7401B5f6d8976F"
    assert automator.automate({"ethereum_address": None}) == "0x71C7656EC7ab88b098defB751B7401B5f6d8976F"
    assert automator.automate({"ethereum_address": ""}) == "0x71C7656EC7ab88b098defB751B7401B5f6d8976F"


def test_field_200_validation_and_scoring():
    automator = Field200Automator()

    # Validation
    valid, msg = automator.validate("0x71C7656EC7ab88b098defB751B7401B5f6d8976F")
    assert valid and msg == ""

    for invalid in [123456789, True, False, None, ["0x..."], {"eth": "wallet"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg

    # Scoring
    assert automator.score("0x71C7656EC7ab88b098defB751B7401B5f6d8976F") == 1.0
    assert automator.score("0x123") == 0.4
