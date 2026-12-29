from dataclasses import dataclass, field
from typing import Dict, List
from datetime import datetime

@dataclass
class ProgressTracker:
    total: int = 0
    completed: int = 0
    failed: int = 0
    start_time: datetime = None
    results: List[Dict] = field(default_factory=list)
    
    def start(self, total: int):
        self.total = total
        self.completed = 0
        self.failed = 0
        self.start_time = datetime.utcnow()
        self.results = []
    
    def update(self, result: Dict):
        self.results.append(result)
        if result.get('status') == 'completed':
            self.completed += 1
        else:
            self.failed += 1
    
    def get_progress(self) -> float:
        if self.total == 0:
            return 0.0
        return (self.completed + self.failed) / self.total * 100
    
    def get_estimates(self) -> Dict:
        elapsed = (datetime.utcnow() - self.start_time).total_seconds() if self.start_time else 0
        processed = self.completed + self.failed
        if processed == 0:
            return {'elapsed': elapsed, 'remaining': 0, 'eta': 0}
        
        rate = processed / elapsed if elapsed > 0 else 0
        remaining = self.total - processed
        eta = remaining / rate if rate > 0 else 0
        
        return {
            'elapsed': elapsed,
            'remaining': remaining,
            'eta': eta,
            'rate': rate
        }
