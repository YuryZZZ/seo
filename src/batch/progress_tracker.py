from dataclasses import dataclass, field
from typing import Dict, List
from datetime import datetime, timezone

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
        self.start_time = datetime.now(timezone.utc)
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
        if self.start_time:
            start_utc = (
                self.start_time.astimezone(timezone.utc)
                if self.start_time.tzinfo is not None
                else self.start_time.replace(tzinfo=timezone.utc)
            )
            elapsed = (datetime.now(timezone.utc) - start_utc).total_seconds()
        else:
            elapsed = 0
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
