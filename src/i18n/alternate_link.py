"""
Alternate Link dataclass for hreflang implementation.
Represents a language/region alternative version of a page.
"""

from dataclasses import dataclass, field
from typing import Optional
import re


@dataclass
class AlternateLink:
    """
    Represents an alternate language/region version of a page.
    
    Attributes:
        url: The canonical URL for this locale version
        locale: The locale code (e.g., "en-US", "fr-FR", "x-default")
        title: Optional page title for this locale
    """
    url: str
    locale: str
    title: Optional[str] = None
    
    # ISO 639-1 language codes (2 letters)
    VALID_LANGUAGES: set = field(default_factory=lambda: {
        'aa', 'ab', 'ae', 'af', 'ak', 'am', 'an', 'ar', 'as', 'av', 'ay', 'az',
        'ba', 'be', 'bg', 'bh', 'bi', 'bm', 'bn', 'bo', 'br', 'bs', 'ca', 'ce',
        'ch', 'co', 'cr', 'cs', 'cu', 'cv', 'cy', 'da', 'de', 'dv', 'dz', 'ee',
        'el', 'en', 'eo', 'es', 'et', 'eu', 'fa', 'ff', 'fi', 'fj', 'fo', 'fr',
        'fy', 'ga', 'gd', 'gl', 'gn', 'gu', 'gv', 'ha', 'he', 'hi', 'ho', 'hr',
        'ht', 'hu', 'hy', 'hz', 'ia', 'id', 'ie', 'ig', 'ii', 'ik', 'io', 'is',
        'it', 'iu', 'ja', 'jv', 'ka', 'kg', 'ki', 'kj', 'kk', 'kl', 'km', 'kn',
        'ko', 'kr', 'ks', 'ku', 'kv', 'kw', 'ky', 'la', 'lb', 'lg', 'li', 'ln',
        'lo', 'lt', 'lu', 'lv', 'mg', 'mh', 'mi', 'mk', 'ml', 'mn', 'mr', 'ms',
        'mt', 'my', 'na', 'nb', 'nd', 'ne', 'ng', 'nl', 'nn', 'no', 'nr', 'nv',
        'ny', 'oc', 'oj', 'om', 'or', 'os', 'pa', 'pi', 'pl', 'ps', 'pt', 'qu',
        'rm', 'rn', 'ro', 'ru', 'rw', 'sa', 'sc', 'sd', 'se', 'sg', 'si', 'sk',
        'sl', 'sm', 'sn', 'so', 'sq', 'sr', 'ss', 'st', 'su', 'sv', 'sw', 'ta',
        'te', 'tg', 'th', 'ti', 'tk', 'tl', 'tn', 'to', 'tr', 'ts', 'tt', 'tw',
        'ty', 'ug', 'uk', 'ur', 'uz', 've', 'vi', 'vo', 'wa', 'wo', 'xh', 'yi',
        'yo', 'za', 'zh', 'zu'
    })
    
    # ISO 3166-1 alpha-2 country codes (2 letters)
    VALID_COUNTRIES: set = field(default_factory=lambda: {
        'AD', 'AE', 'AF', 'AG', 'AI', 'AL', 'AM', 'AO', 'AQ', 'AR', 'AS', 'AT',
        'AU', 'AW', 'AX', 'AZ', 'BA', 'BB', 'BD', 'BE', 'BF', 'BG', 'BH', 'BI',
        'BJ', 'BL', 'BM', 'BN', 'BO', 'BQ', 'BR', 'BS', 'BT', 'BV', 'BW', 'BY',
        'BZ', 'CA', 'CC', 'CD', 'CF', 'CG', 'CH', 'CI', 'CK', 'CL', 'CM', 'CN',
        'CO', 'CR', 'CU', 'CV', 'CW', 'CX', 'CY', 'CZ', 'DE', 'DJ', 'DK', 'DM',
        'DO', 'DZ', 'EC', 'EE', 'EG', 'EH', 'ER', 'ES', 'ET', 'FI', 'FJ', 'FK',
        'FM', 'FO', 'FR', 'GA', 'GB', 'GD', 'GE', 'GF', 'GG', 'GH', 'GI', 'GL',
        'GM', 'GN', 'GP', 'GQ', 'GR', 'GS', 'GT', 'GU', 'GW', 'GY', 'HK', 'HM',
        'HN', 'HR', 'HT', 'HU', 'ID', 'IE', 'IL', 'IM', 'IN', 'IO', 'IQ', 'IR',
        'IS', 'IT', 'JE', 'JM', 'JO', 'JP', 'KE', 'KG', 'KH', 'KI', 'KM', 'KN',
        'KP', 'KR', 'KW', 'KY', 'KZ', 'LA', 'LB', 'LC', 'LI', 'LK', 'LR', 'LS',
        'LT', 'LU', 'LV', 'LY', 'MA', 'MC', 'MD', 'ME', 'MF', 'MG', 'MH', 'MK',
        'ML', 'MM', 'MN', 'MO', 'MP', 'MQ', 'MR', 'MS', 'MT', 'MU', 'MV', 'MW',
        'MX', 'MY', 'MZ', 'NA', 'NC', 'NE', 'NF', 'NG', 'NI', 'NL', 'NO', 'NP',
        'NR', 'NU', 'NZ', 'OM', 'PA', 'PE', 'PF', 'PG', 'PH', 'PK', 'PL', 'PM',
        'PN', 'PR', 'PS', 'PT', 'PW', 'PY', 'QA', 'RE', 'RO', 'RS', 'RU', 'RW',
        'SA', 'SB', 'SC', 'SD', 'SE', 'SG', 'SH', 'SI', 'SJ', 'SK', 'SL', 'SM',
        'SN', 'SO', 'SR', 'SS', 'ST', 'SV', 'SX', 'SY', 'SZ', 'TC', 'TD', 'TF',
        'TG', 'TH', 'TJ', 'TK', 'TL', 'TM', 'TN', 'TO', 'TR', 'TT', 'TV', 'TW',
        'TZ', 'UA', 'UG', 'UM', 'US', 'UY', 'UZ', 'VA', 'VC', 'VE', 'VG', 'VI',
        'VN', 'VU', 'WF', 'WS', 'XK', 'YE', 'YT', 'ZA', 'ZM', 'ZW'
    })
    
    HREFLANG_PATTERN: re.Pattern = field(default_factory=lambda: re.compile(
        r'^(?:[a-zA-Z]{2}(?:-[a-zA-Z]{2})?|x-default)$'
    ))
    
    @property
    def hreflang(self) -> str:
        """
        Returns the normalized hreflang attribute value.
        Format: language (ISO 639-1) + optional country (ISO 3166-1)
        Examples: "en-US", "fr-FR", "x-default"
        """
        if not self.locale:
            return "x-default"
        
        normalized = self.locale.strip().lower()
        
        # Handle x-default specially
        if normalized == "x-default":
            return "x-default"
        
        # Parse language and optional country
        parts = normalized.replace('_', '-').split('-')
        lang = parts[0]
        
        if len(parts) > 1:
            country = parts[1].upper()
            return f"{lang}-{country}"
        
        return lang
    
    @property
    def language(self) -> str:
        """Extract the language code part from the locale."""
        if self.locale and self.locale.lower() != "x-default":
            return self.hreflang.split('-')[0]
        return ""
    
    @property
    def country(self) -> Optional[str]:
        """Extract the country code part from the locale if present."""
        if self.locale and self.locale.lower() != "x-default":
            parts = self.hreflang.split('-')
            if len(parts) > 1:
                return parts[1]
        return None
    
    def is_valid(self) -> bool:
        """
        Validate if the locale follows hreflang standards.
        """
        if not self.locale:
            return False
        
        normalized = self.locale.strip().lower()
        
        if normalized == "x-default":
            return True
        
        parts = normalized.replace('_', '-').split('-')
        lang = parts[0]
        
        # Check if language is valid ISO 639-1
        if lang not in self.VALID_LANGUAGES:
            return False
        
        # If country specified, validate it
        if len(parts) > 1:
            country = parts[1].upper()
            if country not in self.VALID_COUNTRIES:
                return False
        
        return True
    
    def __hash__(self) -> int:
        return hash((self.url, self.hreflang))
    
    def __eq__(self, other) -> bool:
        if not isinstance(other, AlternateLink):
            return False
        return self.url == other.url and self.hreflang == other.hreflang
