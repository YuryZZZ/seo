import argparse
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from src.orchestrator import SEOGEOOrchestrator


def parse_args():
    parser = argparse.ArgumentParser(description='Run SEO/GEO pipeline')
    parser.add_argument('--service-name', required=True, help='Service URL or name')
    parser.add_argument('--keywords', nargs='+', required=True, help='Target keywords')
    parser.add_argument('--output', default='', help='Output JSON file path')
    return parser.parse_args()


def main():
    args = parse_args()

    payload = {
        'target_url': args.service_name,
        'target_keywords': args.keywords,
        'geo_locations': []
    }

    orchestrator = SEOGEOOrchestrator()
    asyncio_module = __import__('asyncio')
    results = asyncio_module.run(orchestrator.execute_full_pipeline(payload))

    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    output_dir = os.path.join(project_root, 'output')
    os.makedirs(output_dir, exist_ok=True)

    output_path = args.output or os.path.join(output_dir, 'pipeline_results.json')
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    print('Pipeline completed')
    print(f'Keywords: {len(args.keywords)}')
    print(f'Output: {output_path}')


if __name__ == '__main__':
    main()
