import asyncio
from batch.engine import BatchEngine
from batch.processor import RowProcessor
from batch.workers import WorkerPool

def test_row_processor():
    processor = RowProcessor()
    result = asyncio.run(processor.process_row({"col1": "val1"}))
    assert result["col1"] == "val1"
    assert result["processed"] is True

def test_worker_pool():
    pool = WorkerPool()
    results = asyncio.run(pool.process_file("in.csv", "out.csv"))
    assert len(results) == 2
    assert results[0]["processed"] is True

def test_batch_engine():
    engine = BatchEngine()
    results = asyncio.run(engine.run("in.csv", "out.csv"))
    assert len(results) == 2
    assert results[1]["processed"] is True
