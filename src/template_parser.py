"""
CSV template parser utilities for SEO/GEO row payloads.
"""

import csv
import json
from pathlib import Path
import re
from typing import Any, Dict, Iterator, List, Optional

from .row_payload import RowPayload, RowPayloadTemplate


class TemplateParser:
    """Parse template CSV rows into RowPayload objects."""

    _INT_FIELDS = {"post_id", "word_count", "word_count_target", "reading_time"}
    _BOOL_FIELDS = {"is_cornerstone"}
    _LIST_FIELDS = {
        "target_cities",
        "secondary_keywords",
        "content_gaps",
        "competitor_missing_gaps",
        "paa_extraction",
    }

    def __init__(self, csv_path: Optional[str] = None, mapping: Optional[Dict[str, str]] = None):
        self.csv_path: Optional[Path] = Path(csv_path) if csv_path else None
        self.mapping: Dict[str, str] = mapping or {}
        self.normalized_mapping: Dict[str, str] = {
            self._normalize_field_name(k): v for k, v in self.mapping.items()
        }
        self.placeholder_pattern = re.compile(r"\{\{(.*?)\}\}")
        self.field_names: List[str] = []

        if self.csv_path:
            if not self.csv_path.exists():
                raise FileNotFoundError(f"Template CSV not found: {self.csv_path}")
            with self.csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                self.field_names = list(reader.fieldnames or [])

    def parse_csv(self, csv_path: Optional[str] = None) -> List[RowPayload]:
        return list(self.parse_stream(csv_path=csv_path))

    def parse_stream(self, csv_path: Optional[str] = None) -> Iterator[RowPayload]:
        path = self._resolve_path(csv_path)
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for raw_row in reader:
                payload_data: Dict[str, Any] = {}
                extra_data: Dict[str, Any] = {}
                for raw_key, raw_value in raw_row.items():
                    if raw_key is None:
                        continue
                    key = self._map_field_name(raw_key)
                    value = self._convert_value(key, raw_value)
                    if key in RowPayloadTemplate.__dataclass_fields__:
                        payload_data[key] = value
                    elif value not in (None, "", [], {}):
                        extra_data[key] = value
                payload = RowPayload.from_dict(payload_data)
                if extra_data:
                    payload.extra_data.update(extra_data)
                yield payload

    def get_stats(self) -> Dict[str, Any]:
        total_rows = 0
        has_geo_data = False
        has_schema = False
        for payload in self.parse_stream():
            total_rows += 1
            if payload.target_cities or payload.geo_relevance_score is not None:
                has_geo_data = True
            if payload.schema_markup or payload.schema_type:
                has_schema = True
        return {
            "total_rows": total_rows,
            "has_geo_data": has_geo_data,
            "has_schema": has_schema,
        }

    def parse_payload(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Backward-compatible content processing path for in-memory payload dicts.
        """
        processed_data = payload.copy()

        if "post_content" in processed_data:
            processed_data["post_content"] = self._process_content(
                processed_data["post_content"], processed_data
            )

        if "schema_markup" in processed_data:
            processed_data["schema_markup"] = self._inject_entities_to_schema(
                processed_data["schema_markup"], processed_data.get("entities_kg", {})
            )

        return processed_data

    def _resolve_path(self, csv_path: Optional[str]) -> Path:
        path = Path(csv_path) if csv_path else self.csv_path
        if path is None:
            raise ValueError("CSV path was not provided.")
        if not path.exists():
            raise FileNotFoundError(f"Template CSV not found: {path}")
        return path

    def _map_field_name(self, field_name: str) -> str:
        if field_name in self.mapping:
            return self.mapping[field_name]
        normalized = self._normalize_field_name(field_name)
        if normalized in self.normalized_mapping:
            return self.normalized_mapping[normalized]
        return normalized

    def _normalize_field_name(self, field_name: str) -> str:
        normalized = re.sub(r"[^a-zA-Z0-9]+", "_", field_name.strip()).strip("_")
        return normalized.lower()

    def _convert_value(self, field_name: str, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            value = value.strip()
        if value == "":
            return None

        if field_name in self._INT_FIELDS:
            try:
                return int(float(str(value)))
            except (TypeError, ValueError):
                return None

        if field_name in self._BOOL_FIELDS:
            lowered = str(value).strip().lower()
            if lowered in {"1", "true", "yes", "y"}:
                return True
            if lowered in {"0", "false", "no", "n"}:
                return False
            return None

        if field_name in self._LIST_FIELDS:
            return self._parse_list_value(value)

        return value

    def _parse_list_value(self, value: Any) -> List[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        text = str(value).strip()
        if not text:
            return []

        if text.startswith("[") and text.endswith("]"):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            except json.JSONDecodeError:
                pass

        parts = re.split(r"[;,|]", text)
        return [part.strip() for part in parts if part.strip()]

    def _is_valid_slug(self, slug: str) -> bool:
        return bool(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug or ""))

    def _process_content(self, content: str, context: Dict[str, Any]) -> str:
        def replacer(match: re.Match[str]) -> str:
            key = match.group(1).strip()
            return str(context.get(key, match.group(0)))

        content = self.placeholder_pattern.sub(replacer, content)

        if "citable_blocks" in context:
            content = self._inject_citable_blocks(content, context["citable_blocks"])

        return content

    def _inject_citable_blocks(self, content: str, blocks: List[Dict[str, Any]]) -> str:
        for block in blocks:
            block_type = block.get("type")
            anchor = block.get("anchor_h2")
            data = block.get("data", [])

            formatted_block = ""
            if block_type == "table":
                formatted_block = self._format_table(data)
            elif block_type == "list":
                formatted_block = self._format_list(data)

            if anchor and anchor in content:
                content = content.replace(anchor, f"{anchor}\n\n{formatted_block}")
            else:
                content += f"\n\n{formatted_block}"
        return content

    def _format_table(self, data: List[Dict[str, Any]]) -> str:
        if not data:
            return ""
        headers = list(data[0].keys())
        header_row = "| " + " | ".join(headers) + " |"
        sep_row = "| " + " | ".join(["---"] * len(headers)) + " |"
        rows = []
        for item in data:
            rows.append("| " + " | ".join(str(item.get(h, "")) for h in headers) + " |")
        return "\n".join([header_row, sep_row] + rows)

    def _format_list(self, data: List[Any]) -> str:
        return "\n".join([f"* {item}" for item in data])

    def _inject_entities_to_schema(self, schema_json: Any, entities: Dict[str, Any]) -> str:
        try:
            schema = json.loads(schema_json) if isinstance(schema_json, str) else schema_json
            if "about" in schema and "primary_entity_mid" in entities:
                if isinstance(schema["about"], dict):
                    schema["about"]["identifier"] = entities["primary_entity_mid"]
            return json.dumps(schema, indent=2)
        except Exception:
            return str(schema_json)


def parse_template(csv_path: str) -> List[RowPayload]:
    parser = TemplateParser(csv_path)
    return parser.parse_csv()


def validate_template(csv_path: str) -> Dict[str, Any]:
    parser = TemplateParser(csv_path)
    errors: List[str] = []
    warnings: List[str] = []
    total_rows = 0

    try:
        for idx, payload in enumerate(parser.parse_stream(), start=1):
            total_rows += 1
            for error in payload.validate():
                errors.append(f"Row {idx}: {error}")
            if payload.url_slug and not parser._is_valid_slug(payload.url_slug):
                warnings.append(f"Row {idx}: invalid url_slug format '{payload.url_slug}'")
    except Exception as exc:
        errors.append(str(exc))

    return {
        "valid": len(errors) == 0 and total_rows > 0,
        "total_rows": total_rows,
        "errors": errors,
        "warnings": warnings,
    }
