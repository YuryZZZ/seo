"""
Hreflang & International Multi-Regional SEO Architecture Engine (TASK-090).

Implements Google, Yandex, and W3C international SEO standards:
- Strict ISO 639-1 language code and ISO 3166-1 alpha-2 region code validation.
- Recognition of ISO 15924 script codes (e.g. 'Hans', 'Hant') and 'x-default' fallback.
- Detection and automated remediation of common hreflang mistakes (e.g., 'en-UK' -> 'en-GB', 'jp' -> 'ja').
- Cluster-wide bidirectional return link (reciprocity) verification.
- Self-referencing tag enforcement and duplicate locale conflict detection.
- Canonical URL alignment checks and relative URL rejection.
- Multi-format tag generation (HTML <link>, HTTP response headers, XML Sitemap xhtml:link).
- Comprehensive compliance scoring (0-100) and actionable remediation directives.
"""

from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from src.api.schemas import (
    HreflangAuditRequest,
    HreflangAuditResponse,
    HreflangCatalogResponse,
    HreflangClusterItem,
    HreflangGenerateRequest,
    HreflangGenerateResponse,
    HreflangIssue,
    HreflangIssueCategory,
    HreflangIssueSeverity,
    HreflangTag,
)


class HreflangEngine:
    """Enterprise-grade validation and generation engine for International SEO hreflang clusters."""

    # Official ISO 639-1 Two-Letter Language Codes
    ISO_639_1_LANGUAGES: Dict[str, str] = {
        "aa": "Afar", "ab": "Abkhazian", "ae": "Avestan", "af": "Afrikaans", "ak": "Akan",
        "am": "Amharic", "an": "Aragonese", "ar": "Arabic", "as": "Assamese", "av": "Avaric",
        "ay": "Aymara", "az": "Azerbaijani", "ba": "Bashkir", "be": "Belarusian", "bg": "Bulgarian",
        "bh": "Bihari", "bi": "Bislama", "bm": "Bambara", "bn": "Bengali", "bo": "Tibetan",
        "br": "Breton", "bs": "Bosnian", "ca": "Catalan", "ce": "Chechen", "ch": "Chamorro",
        "co": "Corsican", "cr": "Cree", "cs": "Czech", "cu": "Church Slavic", "cv": "Chuvash",
        "cy": "Welsh", "da": "Danish", "de": "German", "dv": "Divehi", "dz": "Dzongkha",
        "ee": "Ewe", "el": "Greek", "en": "English", "eo": "Esperanto", "es": "Spanish",
        "et": "Estonian", "eu": "Basque", "fa": "Persian", "ff": "Fulah", "fi": "Finnish",
        "fj": "Fijian", "fo": "Faroese", "fr": "French", "fy": "Western Frisian", "ga": "Irish",
        "gd": "Gaelic", "gl": "Galician", "gn": "Guarani", "gu": "Gujarati", "gv": "Manx",
        "ha": "Hausa", "he": "Hebrew", "hi": "Hindi", "ho": "Hiri Motu", "hr": "Croatian",
        "ht": "Haitian", "hu": "Hungarian", "hy": "Armenian", "hz": "Herero", "ia": "Interlingua",
        "id": "Indonesian", "ie": "Interlingue", "ig": "Igbo", "ii": "Sichuan Yi", "ik": "Inupiaq",
        "io": "Ido", "is": "Icelandic", "it": "Italian", "iu": "Inuktitut", "ja": "Japanese",
        "jv": "Javanese", "ka": "Georgian", "kg": "Kongo", "ki": "Kikuyu", "kj": "Kuanyama",
        "kk": "Kazakh", "kl": "Kalaallisut", "km": "Khmer", "kn": "Kannada", "ko": "Korean",
        "kr": "Kanuri", "ks": "Kashmiri", "ku": "Kurdish", "kv": "Komi", "kw": "Cornish",
        "ky": "Kirghiz", "la": "Latin", "lb": "Luxembourgish", "lg": "Ganda", "li": "Limburgish",
        "ln": "Lingala", "lo": "Lao", "lt": "Lithuanian", "lu": "Luba-Katanga", "lv": "Latvian",
        "mg": "Malagasy", "mh": "Marshallese", "mi": "Maori", "mk": "Macedonian", "ml": "Malayalam",
        "mn": "Mongolian", "mr": "Marathi", "ms": "Malay", "mt": "Maltese", "my": "Burmese",
        "na": "Nauru", "nb": "Norwegian Bokmål", "nd": "North Ndebele", "ne": "Nepali", "ng": "Ndonga",
        "nl": "Dutch", "nn": "Norwegian Nynorsk", "no": "Norwegian", "nr": "South Ndebele",
        "nv": "Navajo", "ny": "Chichewa", "oc": "Occitan", "oj": "Ojibwa", "om": "Oromo",
        "or": "Oriya", "os": "Ossetian", "pa": "Panjabi", "pi": "Pali", "pl": "Polish",
        "ps": "Pushto", "pt": "Portuguese", "qu": "Quechua", "rm": "Romansh", "rn": "Rundi",
        "ro": "Romanian", "ru": "Russian", "rw": "Kinyarwanda", "sa": "Sanskrit", "sc": "Sardinian",
        "sd": "Sindhi", "se": "Northern Sami", "sg": "Sango", "si": "Sinhala", "sk": "Slovak",
        "sl": "Slovenian", "sm": "Samoan", "sn": "Shona", "so": "Somali", "sq": "Albanian",
        "sr": "Serbian", "ss": "Swati", "st": "Southern Sotho", "su": "Sundanese", "sv": "Swedish",
        "sw": "Swahili", "ta": "Tamil", "te": "Telugu", "tg": "Tajik", "th": "Thai",
        "ti": "Tigrinya", "tk": "Turkmen", "tl": "Tagalog", "tn": "Tswana", "to": "Tonga",
        "tr": "Turkish", "ts": "Tsonga", "tt": "Tatar", "tw": "Twi", "ty": "Tahitian",
        "ug": "Uighur", "uk": "Ukrainian", "ur": "Urdu", "uz": "Uzbek", "ve": "Venda",
        "vi": "Vietnamese", "vo": "Volapük", "wa": "Walloon", "wo": "Wolof", "xh": "Xhosa",
        "yi": "Yiddish", "yo": "Yoruba", "za": "Zhuang", "zh": "Chinese", "zu": "Zulu"
    }

    # Common ISO 3166-1 alpha-2 Region / Country Codes
    ISO_3166_1_REGIONS: Dict[str, str] = {
        "AD": "Andorra", "AE": "United Arab Emirates", "AF": "Afghanistan", "AG": "Antigua and Barbuda",
        "AI": "Anguilla", "AL": "Albania", "AM": "Armenia", "AO": "Angola", "AR": "Argentina",
        "AT": "Austria", "AU": "Australia", "AW": "Aruba", "AZ": "Azerbaijan", "BA": "Bosnia and Herzegovina",
        "BB": "Barbados", "BD": "Bangladesh", "BE": "Belgium", "BF": "Burkina Faso", "BG": "Bulgaria",
        "BH": "Bahrain", "BI": "Burundi", "BJ": "Benin", "BM": "Bermuda", "BN": "Brunei",
        "BO": "Bolivia", "BR": "Brazil", "BS": "Bahamas", "BT": "Bhutan", "BW": "Botswana",
        "BY": "Belarus", "BZ": "Belize", "CA": "Canada", "CH": "Switzerland", "CI": "Ivory Coast",
        "CL": "Chile", "CM": "Cameroon", "CN": "China", "CO": "Colombia", "CR": "Costa Rica",
        "CU": "Cuba", "CV": "Cape Verde", "CY": "Cyprus", "CZ": "Czech Republic", "DE": "Germany",
        "DJ": "Djibouti", "DK": "Denmark", "DM": "Dominica", "DO": "Dominican Republic", "DZ": "Algeria",
        "EC": "Ecuador", "EE": "Estonia", "EG": "Egypt", "ES": "Spain", "ET": "Ethiopia",
        "FI": "Finland", "FJ": "Fiji", "FR": "France", "GA": "Gabon", "GB": "United Kingdom",
        "GD": "Grenada", "GE": "Georgia", "GH": "Ghana", "GI": "Gibraltar", "GL": "Greenland",
        "GM": "Gambia", "GN": "Guinea", "GR": "Greece", "GT": "Guatemala", "HK": "Hong Kong",
        "HN": "Honduras", "HR": "Croatia", "HT": "Haiti", "HU": "Hungary", "ID": "Indonesia",
        "IE": "Ireland", "IL": "Israel", "IN": "India", "IQ": "Iraq", "IR": "Iran",
        "IS": "Iceland", "IT": "Italy", "JM": "Jamaica", "JO": "Jordan", "JP": "Japan",
        "KE": "Kenya", "KG": "Kyrgyzstan", "KH": "Cambodia", "KR": "South Korea", "KW": "Kuwait",
        "KZ": "Kazakhstan", "LA": "Laos", "LB": "Lebanon", "LI": "Liechtenstein", "LK": "Sri Lanka",
        "LT": "Lithuania", "LU": "Luxembourg", "LV": "Latvia", "LY": "Libya", "MA": "Morocco",
        "MC": "Monaco", "MD": "Moldova", "ME": "Montenegro", "MG": "Madagascar", "MK": "North Macedonia",
        "ML": "Mali", "MM": "Myanmar", "MN": "Mongolia", "MO": "Macao", "MT": "Malta",
        "MU": "Mauritius", "MX": "Mexico", "MY": "Malaysia", "MZ": "Mozambique", "NA": "Namibia",
        "NG": "Nigeria", "NI": "Nicaragua", "NL": "Netherlands", "NO": "Norway", "NP": "Nepal",
        "NZ": "New Zealand", "OM": "Oman", "PA": "Panama", "PE": "Peru", "PH": "Philippines",
        "PK": "Pakistan", "PL": "Poland", "PR": "Puerto Rico", "PT": "Portugal", "PY": "Paraguay",
        "QA": "Qatar", "RO": "Romania", "RS": "Serbia", "RU": "Russia", "RW": "Rwanda",
        "SA": "Saudi Arabia", "SE": "Sweden", "SG": "Singapore", "SI": "Slovenia", "SK": "Slovakia",
        "SN": "Senegal", "SV": "El Salvador", "TH": "Thailand", "TN": "Tunisia", "TR": "Turkey",
        "TW": "Taiwan", "UA": "Ukraine", "UG": "Uganda", "US": "United States", "UY": "Uruguay",
        "UZ": "Uzbekistan", "VE": "Venezuela", "VN": "Vietnam", "ZA": "South Africa", "ZW": "Zimbabwe"
    }

    # ISO 15924 Four-Letter Script Codes commonly used in hreflang
    ISO_15924_SCRIPTS: Dict[str, str] = {
        "Hans": "Simplified Chinese",
        "Hant": "Traditional Chinese",
        "Latn": "Latin",
        "Cyrl": "Cyrillic",
        "Arab": "Arabic",
        "Deva": "Devanagari",
    }

    # Dictionary of common mistakes and their standardized canonical replacements
    COMMON_CORRECTIONS: Dict[str, str] = {
        "en-uk": "en-GB",
        "en-eu": "en",
        "es-la": "es",
        "zh-cn": "zh-Hans",
        "zh-tw": "zh-Hant",
        "jp": "ja",
        "jp-jp": "ja-JP",
        "cz": "cs",
        "cz-cz": "cs-CZ",
        "gr": "el",
        "gr-gr": "el-GR",
        "dk": "da",
        "dk-dk": "da-DK",
        "se": "sv",
        "se-se": "sv-SE",
        "ua": "uk-UA",
    }

    @classmethod
    def normalize_locale(cls, raw_code: str) -> str:
        """Standardizes locale casing: language lowercase, region UPPERCASE, script Titlecase."""
        code = (raw_code or "").strip()
        if code.lower() == "x-default":
            return "x-default"
        parts = code.replace("_", "-").split("-")
        if len(parts) == 1:
            return parts[0].lower()
        if len(parts) == 2:
            lang = parts[0].lower()
            sub = parts[1]
            if len(sub) == 4:  # Script code like Hans / Hant
                return f"{lang}-{sub.capitalize()}"
            return f"{lang}-{sub.upper()}"
        if len(parts) == 3:
            # lang-Script-REGION (e.g. zh-Hans-CN)
            return f"{parts[0].lower()}-{parts[1].capitalize()}-{parts[2].upper()}"
        return code

    @classmethod
    def validate_locale(
        cls, raw_code: str
    ) -> Tuple[bool, str, Optional[str], Optional[str]]:
        """
        Validates an hreflang locale code against ISO 639-1, ISO 3166-1, and ISO 15924.
        Returns: (is_valid, normalized_code, suggested_correction, error_message)
        """
        if not raw_code or not isinstance(raw_code, str):
            return False, "", None, "Hreflang language code cannot be empty."

        cleaned = raw_code.strip()
        lowered = cleaned.lower()

        # 1. Check x-default
        if lowered == "x-default":
            return True, "x-default", None, None

        # 2. Check known mistakes
        if lowered in cls.COMMON_CORRECTIONS:
            suggested = cls.COMMON_CORRECTIONS[lowered]
            return (
                False,
                cls.normalize_locale(cleaned),
                suggested,
                f"Invalid or deprecated locale code '{cleaned}'. Recommended replacement: '{suggested}'.",
            )

        parts = cleaned.replace("_", "-").split("-")
        lang = parts[0].lower()

        # Validate language against ISO 639-1
        if lang not in cls.ISO_639_1_LANGUAGES:
            # Suggest possible country-to-language fix if they used region code as language
            suggested_lang = None
            for mistake, fix in cls.COMMON_CORRECTIONS.items():
                if mistake == lang:
                    suggested_lang = fix.split("-")[0]
                    break
            return (
                False,
                cls.normalize_locale(cleaned),
                suggested_lang,
                f"Language '{lang}' is not a recognized ISO 639-1 two-letter code.",
            )

        # Single language code (e.g. 'en', 'es')
        if len(parts) == 1:
            return True, lang, None, None

        # Two-part code (lang-region or lang-script)
        if len(parts) == 2:
            sub = parts[1]
            # Check if 4-letter script (e.g. 'Hans')
            if len(sub) == 4:
                script_norm = sub.capitalize()
                if script_norm in cls.ISO_15924_SCRIPTS:
                    return True, f"{lang}-{script_norm}", None, None
                return (
                    False,
                    cls.normalize_locale(cleaned),
                    None,
                    f"Script code '{sub}' is not a recognized ISO 15924 script code.",
                )
            # Check if 2-letter region (e.g. 'US', 'GB')
            region_norm = sub.upper()
            if region_norm in cls.ISO_3166_1_REGIONS:
                return True, f"{lang}-{region_norm}", None, None
            return (
                False,
                cls.normalize_locale(cleaned),
                None,
                f"Region code '{sub}' is not a recognized ISO 3166-1 alpha-2 country code.",
            )

        # Three-part code (lang-Script-REGION e.g. zh-Hans-CN)
        if len(parts) == 3:
            script_norm = parts[1].capitalize()
            region_norm = parts[2].upper()
            if script_norm not in cls.ISO_15924_SCRIPTS:
                return False, cls.normalize_locale(cleaned), None, f"Invalid script code '{parts[1]}'."
            if region_norm not in cls.ISO_3166_1_REGIONS:
                return False, cls.normalize_locale(cleaned), None, f"Invalid region code '{parts[2]}'."
            return True, f"{lang}-{script_norm}-{region_norm}", None, None

        return False, cls.normalize_locale(cleaned), None, f"Unsupported locale format '{cleaned}'."

    @staticmethod
    def _has_control_chars(value: str) -> bool:
        return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)

    @staticmethod
    def is_absolute_url(url: str) -> bool:
        """Verifies if URL is a valid absolute HTTP or HTTPS URL."""
        if not url or not isinstance(url, str):
            return False
        cleaned = url.strip()
        if not cleaned or HreflangEngine._has_control_chars(cleaned):
            return False
        try:
            parsed = urlparse(cleaned)
            _ = parsed.port
        except ValueError:
            return False
        return parsed.scheme.lower() in ("http", "https") and bool(parsed.hostname)

    @staticmethod
    def normalize_url(raw_url: str) -> str:
        """Normalizes URL for accurate cluster graph comparison."""
        if not raw_url or not isinstance(raw_url, str):
            return ""
        u = raw_url.strip()
        if not u:
            return ""
        # Remove fragment
        u = u.split("#")[0]
        if HreflangEngine._has_control_chars(u):
            return u.lower()
        try:
            parsed = urlparse(u)
            _ = parsed.port
        except ValueError:
            return u.lower()
        scheme = parsed.scheme.lower()
        netloc = parsed.netloc.lower()
        path = parsed.path if parsed.path else "/"
        query = f"?{parsed.query}" if parsed.query else ""
        return f"{scheme}://{netloc}{path}{query}"

    @classmethod
    def audit_cluster(cls, request: HreflangAuditRequest) -> HreflangAuditResponse:
        """
        Performs a full audit of an international hreflang cluster:
        - ISO code validity
        - Absolute URL enforcement
        - Self-referencing tag verification
        - Reciprocal return links (Page A -> Page B requires Page B -> Page A)
        - Duplicate locale conflict detection
        - Canonical URL consistency
        - x-default presence
        """
        issues: List[HreflangIssue] = []
        cluster = request.cluster
        total_urls = len(cluster)

        # Mapping: normalized_url -> HreflangClusterItem
        pages_by_url: Dict[str, HreflangClusterItem] = {}
        cluster_matrix: Dict[str, Dict[str, str]] = {}
        all_locales: Set[str] = set()
        has_x_default: bool = False

        # Phase 1: Ingest & validate individual pages and tags
        for item in cluster:
            source_raw = item.url
            if not cls.is_absolute_url(source_raw):
                issues.append(
                    HreflangIssue(
                        category=HreflangIssueCategory.RELATIVE_URL,
                        severity=HreflangIssueSeverity.CRITICAL,
                        source_url=source_raw,
                        description=f"Source URL '{source_raw}' is not an absolute HTTP/HTTPS URL.",
                        remediation="Ensure all hreflang participating URLs use absolute HTTPS format.",
                    )
                )

            norm_source = cls.normalize_url(source_raw)
            pages_by_url[norm_source] = item
            cluster_matrix[norm_source] = {}

            # Check canonical consistency if specified
            if item.canonical_url:
                norm_canonical = cls.normalize_url(item.canonical_url)
                if norm_canonical != norm_source:
                    issues.append(
                        HreflangIssue(
                            category=HreflangIssueCategory.CANONICAL_MISMATCH,
                            severity=HreflangIssueSeverity.ERROR,
                            source_url=source_raw,
                            target_url=item.canonical_url,
                            description=f"Page declares a canonical URL '{item.canonical_url}' different from its hreflang URL.",
                            remediation="Hreflang tags must point exclusively to canonical URLs.",
                        )
                    )

            # Check tags declared on this page
            declared_locales_on_page: Set[str] = set()
            has_self_ref = False

            for tag in item.tags:
                tag_url = tag.url
                raw_locale = tag.lang_code

                # Validate URL format
                if not cls.is_absolute_url(tag_url):
                    issues.append(
                        HreflangIssue(
                            category=HreflangIssueCategory.RELATIVE_URL,
                            severity=HreflangIssueSeverity.CRITICAL,
                            source_url=source_raw,
                            target_url=tag_url,
                            lang_code=raw_locale,
                            description=f"Alternate URL '{tag_url}' is relative. Search engines require absolute URLs in hreflang tags.",
                            remediation=f"Replace '{tag_url}' with full absolute URL (e.g. 'https://example.com{tag_url}').",
                        )
                    )

                norm_tag_url = cls.normalize_url(tag_url)

                # Validate Locale Syntax
                is_valid_loc, norm_loc, suggestion, err_msg = cls.validate_locale(raw_locale)
                if not is_valid_loc:
                    remed = (
                        f"Replace '{raw_locale}' with '{suggestion}'."
                        if suggestion
                        else "Use a valid ISO 639-1 language code (e.g., 'en', 'es') and ISO 3166-1 region code (e.g., 'US', 'GB')."
                    )
                    issues.append(
                        HreflangIssue(
                            category=HreflangIssueCategory.SYNTAX_ERROR,
                            severity=HreflangIssueSeverity.ERROR,
                            source_url=source_raw,
                            target_url=tag_url,
                            lang_code=raw_locale,
                            description=err_msg or f"Invalid locale code '{raw_locale}'.",
                            remediation=remed,
                        )
                    )

                active_locale = norm_loc or raw_locale
                all_locales.add(active_locale)
                if active_locale == "x-default":
                    has_x_default = True

                # Check for duplicate locale on the same page
                if active_locale in declared_locales_on_page:
                    issues.append(
                        HreflangIssue(
                            category=HreflangIssueCategory.DUPLICATE_LOCALE,
                            severity=HreflangIssueSeverity.ERROR,
                            source_url=source_raw,
                            target_url=tag_url,
                            lang_code=active_locale,
                            description=f"Multiple alternate URLs declared for locale '{active_locale}' on page '{source_raw}'.",
                            remediation=f"Keep only one authoritative alternate URL for '{active_locale}'.",
                        )
                    )
                else:
                    declared_locales_on_page.add(active_locale)
                    cluster_matrix[norm_source][active_locale] = norm_tag_url

                # Check self-reference
                if norm_tag_url == norm_source:
                    has_self_ref = True

            # Flag missing self-reference
            if not has_self_ref:
                issues.append(
                    HreflangIssue(
                        category=HreflangIssueCategory.MISSING_SELF_REFERENCE,
                        severity=HreflangIssueSeverity.ERROR,
                        source_url=source_raw,
                        description=f"Page '{source_raw}' does not declare a self-referential hreflang tag.",
                        remediation="Add an alternate hreflang tag pointing to the page itself with its matching language code.",
                    )
                )

        # Phase 2: Reciprocal Link (Return Tag) Audit across the Cluster
        for norm_source, item in pages_by_url.items():
            source_raw = item.url
            for tag in item.tags:
                target_url_raw = tag.url
                norm_target = cls.normalize_url(target_url_raw)

                # Skip self-references (already checked)
                if norm_target == norm_source:
                    continue

                # Check if target page exists in cluster audit request
                if norm_target not in pages_by_url:
                    issues.append(
                        HreflangIssue(
                            category=HreflangIssueCategory.ASYMMETRIC_CLUSTER,
                            severity=HreflangIssueSeverity.WARNING,
                            source_url=source_raw,
                            target_url=target_url_raw,
                            lang_code=tag.lang_code,
                            description=f"Target page '{target_url_raw}' was referenced as an alternate but not included in the cluster audit.",
                            remediation=f"Include '{target_url_raw}' in cluster analysis to verify reciprocal return links.",
                        )
                    )
                    continue

                # Target page exists in cluster -> verify it has a return link to norm_source
                target_item = pages_by_url[norm_target]
                target_declarations = {cls.normalize_url(t.url) for t in target_item.tags}

                if norm_source not in target_declarations:
                    issues.append(
                        HreflangIssue(
                            category=HreflangIssueCategory.MISSING_RETURN_TAG,
                            severity=HreflangIssueSeverity.ERROR,
                            source_url=source_raw,
                            target_url=target_url_raw,
                            lang_code=tag.lang_code,
                            description=f"Reciprocal link missing: '{source_raw}' references '{target_url_raw}', but '{target_url_raw}' does not return a link back to '{source_raw}'.",
                            remediation=f"Add a matching hreflang tag on '{target_url_raw}' referencing '{source_raw}'.",
                        )
                    )

        # Phase 3: Global x-default audit
        if request.check_x_default and not has_x_default:
            issues.append(
                HreflangIssue(
                    category=HreflangIssueCategory.MISSING_X_DEFAULT,
                    severity=HreflangIssueSeverity.WARNING,
                    source_url=cluster[0].url if cluster else "",
                    description="No 'x-default' hreflang tag declared in cluster.",
                    remediation="Add an 'x-default' alternate tag pointing to a generic global landing page or language selector.",
                )
            )

        # Phase 4: Scoring and Recommendations
        critical_count = sum(1 for i in issues if i.severity == HreflangIssueSeverity.CRITICAL)
        error_count = sum(1 for i in issues if i.severity == HreflangIssueSeverity.ERROR)
        warning_count = sum(1 for i in issues if i.severity == HreflangIssueSeverity.WARNING)
        info_count = sum(1 for i in issues if i.severity == HreflangIssueSeverity.INFO)

        penalty = (critical_count * 25.0) + (error_count * 15.0) + (warning_count * 5.0) + (info_count * 1.0)
        overall_score = max(0.0, min(100.0, round(100.0 - penalty, 1)))
        is_valid = critical_count == 0 and error_count == 0

        recommendations: List[str] = []
        if critical_count > 0:
            recommendations.append(
                f"Fix {critical_count} critical issue(s): ensure all URLs are absolute HTTPS URLs."
            )
        if error_count > 0:
            recommendations.append(
                f"Resolve {error_count} error(s): ensure bidirectional return links, valid ISO syntax, and self-referencing tags."
            )
        if not has_x_default and request.check_x_default:
            recommendations.append(
                "Configure an 'x-default' fallback tag to capture users with unmatched language preferences."
            )
        if is_valid and not recommendations:
            recommendations.append(
                "Cluster passed all international SEO checks. Ready for deployment across HTML, HTTP headers, or XML Sitemaps."
            )

        return HreflangAuditResponse(
            overall_score=overall_score,
            is_valid=is_valid,
            total_urls_audited=total_urls,
            total_locales_detected=len(all_locales),
            issues=issues,
            cluster_matrix=cluster_matrix,
            recommendations=recommendations,
            audited_at=datetime.now(timezone.utc),
        )

    @classmethod
    def generate_tags(cls, request: HreflangGenerateRequest) -> HreflangGenerateResponse:
        """
        Generates production-ready multi-format hreflang markup:
        - HTML <link> tags
        - HTTP Link headers
        - XML Sitemap xhtml:link extensions
        """
        url_map = request.url_map
        default_url = request.default_url

        # Build list of (normalized_locale, url)
        tag_items: List[Tuple[str, str]] = []
        for raw_loc, url in url_map.items():
            if not cls.is_absolute_url(url):
                raise ValueError(f"Invalid hreflang URL '{url}' for locale '{raw_loc}'.")
            norm_loc = cls.normalize_locale(raw_loc)
            tag_items.append((norm_loc, url.strip()))

        if default_url and "x-default" not in [t[0] for t in tag_items]:
            if not cls.is_absolute_url(default_url):
                raise ValueError(f"Invalid x-default hreflang URL '{default_url}'.")
            tag_items.append(("x-default", default_url.strip()))

        # Sort items for deterministic output: x-default first, then alphabetical
        tag_items.sort(key=lambda x: (x[0] != "x-default", x[0]))

        # 1. HTML <link> snippet
        html_lines = [
            f'<link rel="alternate" hreflang="{loc}" href="{u}" />'
            for loc, u in tag_items
        ]
        html_tags = "\n".join(html_lines)

        # 2. HTTP Link header snippet
        http_parts = [
            f'<{u}>; rel="alternate"; hreflang="{loc}"'
            for loc, u in tag_items
        ]
        http_header = ", ".join(http_parts)

        # 3. XML Sitemap snippet
        xml_lines = [
            f'<xhtml:link rel="alternate" hreflang="{loc}" href="{u}"/>'
            for loc, u in tag_items
        ]
        xml_sitemap_snippet = "\n".join(xml_lines)

        return HreflangGenerateResponse(
            html_tags=html_tags,
            http_header=http_header,
            xml_sitemap_snippet=xml_sitemap_snippet,
            total_variants=len(tag_items),
            generated_at=datetime.now(timezone.utc),
        )

    @classmethod
    def get_catalog(cls) -> HreflangCatalogResponse:
        """Returns standard ISO language/region lookup tables and common mistake corrections."""
        return HreflangCatalogResponse(
            supported_languages=dict(cls.ISO_639_1_LANGUAGES),
            supported_regions=dict(cls.ISO_3166_1_REGIONS),
            common_corrections=dict(cls.COMMON_CORRECTIONS),
        )
