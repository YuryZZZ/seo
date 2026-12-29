"""Tests for Field Automators 151 to 155.

Covers:
- Field151Automator (ip_address: string)
- Field152Automator (server_location: string)
- Field153Automator (cdn_provider: string)
- Field154Automator (cms_platform: string)
- Field155Automator (theme_framework: string)
"""

import pytest

from src.automation.field_automators.field_151_automator import Field151Automator
from src.automation.field_automators.field_152_automator import Field152Automator
from src.automation.field_automators.field_153_automator import Field153Automator
from src.automation.field_automators.field_154_automator import Field154Automator
from src.automation.field_automators.field_155_automator import Field155Automator


# ---------------------------------------------------------------------------
# Field 151: ip_address (string)
# ---------------------------------------------------------------------------


def test_field_151_standard_contract_and_provided():
    automator = Field151Automator()
    assert automator.field_id == 151
    assert automator.name == "Field 151 Automator"
    assert automator.field_name == "field_151"
    assert automator._key == "ip_address"
    assert automator._kind == "string"

    # Direct value provided
    assert automator.automate({"ip_address": "203.0.113.195"}) == "203.0.113.195"
    assert automator.automate({"ip_address": " 198.51.100.4 "}) == "198.51.100.4"
    assert automator.automate({"ip_address": "127.0.0.1"}) == "127.0.0.1"


def test_field_151_context_fallbacks_and_defaults():
    automator = Field151Automator()

    # Context fallbacks
    assert automator.automate({"server_ip": "10.0.0.1"}) == "10.0.0.1"
    assert automator.automate({"host_ip": "172.16.0.1"}) == "172.16.0.1"
    assert automator.automate({"dns_ip": "1.1.1.1"}) == "1.1.1.1"

    # Priority order check
    assert (
        automator.automate(
            {"server_ip": "10.0.0.1", "host_ip": "172.16.0.1", "dns_ip": "1.1.1.1"}
        )
        == "10.0.0.1"
    )

    # Default fallback: 192.0.2.1
    assert automator.automate({}) == "192.0.2.1"
    assert automator.automate({"ip_address": None}) == "192.0.2.1"
    assert automator.automate({"ip_address": ""}) == "192.0.2.1"


def test_field_151_validation_and_scoring():
    automator = Field151Automator()

    # Valid string
    valid, msg = automator.validate("192.0.2.1")
    assert valid and msg == ""

    valid, msg = automator.validate("203.0.113.195")
    assert valid and msg == ""

    # Invalid types
    for invalid in [123, 3.14, True, False, None, ["192.0.2.1"], {"ip": "192.0.2.1"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg or "string" in msg.lower()

    # Scoring: 1.0 if len >= 6, else 0.4
    assert automator.score("192.0.2.1") == 1.0
    assert automator.score("203.0.113.195") == 1.0
    assert automator.score("1.1.1") == 0.4
    assert automator.score("") == 0.4


# ---------------------------------------------------------------------------
# Field 152: server_location (string)
# ---------------------------------------------------------------------------


def test_field_152_standard_contract_and_provided():
    automator = Field152Automator()
    assert automator.field_id == 152
    assert automator.name == "Field 152 Automator"
    assert automator.field_name == "field_152"
    assert automator._key == "server_location"
    assert automator._kind == "string"

    # Direct value provided
    assert (
        automator.automate({"server_location": "Frankfurt, Germany"})
        == "Frankfurt, Germany"
    )
    assert (
        automator.automate({"server_location": " us-east-1 "})
        == "us-east-1"
    )


def test_field_152_context_fallbacks_and_defaults():
    automator = Field152Automator()

    # Context fallbacks
    assert automator.automate({"server_country": "Germany"}) == "Germany"
    assert automator.automate({"hosting_location": "Singapore"}) == "Singapore"
    assert automator.automate({"target_country": "Canada"}) == "Canada"
    assert automator.automate({"country": "Ireland"}) == "Ireland"

    # Priority order check
    assert (
        automator.automate(
            {"server_country": "Germany", "hosting_location": "Singapore"}
        )
        == "Germany"
    )

    # Default fallback: United States
    assert automator.automate({}) == "United States"
    assert automator.automate({"server_location": None}) == "United States"
    assert automator.automate({"server_location": ""}) == "United States"


def test_field_152_validation_and_scoring():
    automator = Field152Automator()

    # Valid string
    valid, msg = automator.validate("United States")
    assert valid and msg == ""

    valid, msg = automator.validate("Germany")
    assert valid and msg == ""

    # Invalid types
    for invalid in [123, 3.14, True, False, None, ["US"], {"loc": "US"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg or "string" in msg.lower()

    # Scoring: 1.0 if len >= 6, else 0.4
    assert automator.score("United States") == 1.0
    assert automator.score("Germany") == 1.0
    assert automator.score("US") == 0.4
    assert automator.score("") == 0.4


# ---------------------------------------------------------------------------
# Field 153: cdn_provider (string)
# ---------------------------------------------------------------------------


def test_field_153_standard_contract_and_provided():
    automator = Field153Automator()
    assert automator.field_id == 153
    assert automator.name == "Field 153 Automator"
    assert automator.field_name == "field_153"
    assert automator._key == "cdn_provider"
    assert automator._kind == "string"

    # Direct value provided
    assert automator.automate({"cdn_provider": "Fastly"}) == "Fastly"
    assert automator.automate({"cdn_provider": " Akamai "}) == "Akamai"


def test_field_153_context_fallbacks_and_defaults():
    automator = Field153Automator()

    # Context fallbacks
    assert automator.automate({"cdn": "AWS CloudFront"}) == "AWS CloudFront"
    assert automator.automate({"cdn_name": "KeyCDN"}) == "KeyCDN"
    assert automator.automate({"edge_network": "Cloudflare Workers"}) == "Cloudflare Workers"

    # Priority order check
    assert (
        automator.automate({"cdn": "AWS CloudFront", "cdn_name": "KeyCDN"})
        == "AWS CloudFront"
    )

    # Default fallback: Cloudflare
    assert automator.automate({}) == "Cloudflare"
    assert automator.automate({"cdn_provider": None}) == "Cloudflare"
    assert automator.automate({"cdn_provider": ""}) == "Cloudflare"


def test_field_153_validation_and_scoring():
    automator = Field153Automator()

    # Valid string
    valid, msg = automator.validate("Cloudflare")
    assert valid and msg == ""

    valid, msg = automator.validate("Fastly")
    assert valid and msg == ""

    # Invalid types
    for invalid in [123, 3.14, True, False, None, ["Cloudflare"], {"cdn": "Cloudflare"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg or "string" in msg.lower()

    # Scoring: 1.0 if len >= 6, else 0.4
    assert automator.score("Cloudflare") == 1.0
    assert automator.score("Fastly") == 1.0
    assert automator.score("CDN") == 0.4
    assert automator.score("") == 0.4


# ---------------------------------------------------------------------------
# Field 154: cms_platform (string)
# ---------------------------------------------------------------------------


def test_field_154_standard_contract_and_provided():
    automator = Field154Automator()
    assert automator.field_id == 154
    assert automator.name == "Field 154 Automator"
    assert automator.field_name == "field_154"
    assert automator._key == "cms_platform"
    assert automator._kind == "string"

    # Direct value provided
    assert automator.automate({"cms_platform": "Next.js"}) == "Next.js"
    assert automator.automate({"cms_platform": " Shopify "}) == "Shopify"


def test_field_154_context_fallbacks_and_defaults():
    automator = Field154Automator()

    # Context fallbacks
    assert automator.automate({"cms": "Drupal"}) == "Drupal"
    assert automator.automate({"platform": "Ghost"}) == "Ghost"
    assert automator.automate({"framework": "Hugo"}) == "Hugo"

    # Priority order check
    assert (
        automator.automate({"cms": "Drupal", "platform": "Ghost"})
        == "Drupal"
    )

    # Default fallback: WordPress
    assert automator.automate({}) == "WordPress"
    assert automator.automate({"cms_platform": None}) == "WordPress"
    assert automator.automate({"cms_platform": ""}) == "WordPress"


def test_field_154_validation_and_scoring():
    automator = Field154Automator()

    # Valid string
    valid, msg = automator.validate("WordPress")
    assert valid and msg == ""

    valid, msg = automator.validate("Shopify")
    assert valid and msg == ""

    # Invalid types
    for invalid in [123, 3.14, True, False, None, ["WordPress"], {"cms": "WordPress"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg or "string" in msg.lower()

    # Scoring: 1.0 if len >= 6, else 0.4
    assert automator.score("WordPress") == 1.0
    assert automator.score("Shopify") == 1.0
    assert automator.score("Wix") == 0.4
    assert automator.score("") == 0.4


# ---------------------------------------------------------------------------
# Field 155: theme_framework (string)
# ---------------------------------------------------------------------------


def test_field_155_standard_contract_and_provided():
    automator = Field155Automator()
    assert automator.field_id == 155
    assert automator.name == "Field 155 Automator"
    assert automator.field_name == "field_155"
    assert automator._key == "theme_framework"
    assert automator._kind == "string"

    # Direct value provided
    assert (
        automator.automate({"theme_framework": "Bootstrap 5"})
        == "Bootstrap 5"
    )
    assert (
        automator.automate({"theme_framework": " Chakra UI "})
        == "Chakra UI"
    )


def test_field_155_context_fallbacks_and_defaults():
    automator = Field155Automator()

    # Context fallbacks
    assert automator.automate({"theme": "Astra"}) == "Astra"
    assert automator.automate({"theme_name": "Genesis"}) == "Genesis"
    assert automator.automate({"ui_framework": "Material UI"}) == "Material UI"

    # Priority order check
    assert (
        automator.automate({"theme": "Astra", "theme_name": "Genesis"})
        == "Astra"
    )

    # Default fallback: Tailwind CSS
    assert automator.automate({}) == "Tailwind CSS"
    assert automator.automate({"theme_framework": None}) == "Tailwind CSS"
    assert automator.automate({"theme_framework": ""}) == "Tailwind CSS"


def test_field_155_validation_and_scoring():
    automator = Field155Automator()

    # Valid string
    valid, msg = automator.validate("Tailwind CSS")
    assert valid and msg == ""

    valid, msg = automator.validate("Bootstrap 5")
    assert valid and msg == ""

    # Invalid types
    for invalid in [123, 3.14, True, False, None, ["Tailwind CSS"], {"theme": "Tailwind"}]:
        valid, msg = automator.validate(invalid)
        assert not valid
        assert "Expected string" in msg or "string" in msg.lower()

    # Scoring: 1.0 if len >= 6, else 0.4
    assert automator.score("Tailwind CSS") == 1.0
    assert automator.score("Bootstrap 5") == 1.0
    assert automator.score("UI") == 0.4
    assert automator.score("") == 0.4
