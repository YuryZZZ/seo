import pandas as pd
import json
from pathlib import Path

class CSVExporter:
    def export(self, data: list, filepath: str) -> str:
        df = pd.DataFrame(data)
        df.to_csv(filepath, index=False)
        return filepath

class ExcelExporter:
    def export(self, data: list, filepath: str) -> str:
        df = pd.DataFrame(data)
        df.to_excel(filepath, index=False, engine='openpyxl')
        return filepath

class JSONExporter:
    def export(self, data: list, filepath: str) -> str:
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
        return filepath
