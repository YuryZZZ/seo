from .exporters import CSVExporter, ExcelExporter, JSONExporter

class ReportGenerator:
    def __init__(self):
        self.exporters = {
            'csv': CSVExporter(),
            'xlsx': ExcelExporter(),
            'json': JSONExporter()
        }
    
    def generate(self, data: list, output_path: str, format: str = 'csv') -> str:
        exporter = self.exporters.get(format.lower())
        if not exporter:
            raise ValueError(f"Unknown format: {format}")
        return exporter.export(data, output_path)
