"""Command-line interface for SEO/GEO Framework."""
import argparse
import sys
import logging
from typing import List, Optional, Any

logger = logging.getLogger(__name__)


class CLI:
    """Main CLI handler for SEO framework."""
    
    def __init__(self) -> None:
        """Initialize CLI with argument parser."""
        self.parser = argparse.ArgumentParser(
            description='SEO/GEO Framework Command Line Tools',
            formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog="""
Examples:
  seo analyze --url https://example.com
  seo optimize --input data.json --output results.csv
            """
        )
        self.subparsers = self.parser.add_subparsers(
            title='commands',
            dest='command',
            help='Available commands'
        )
        
    def parse_args(self, args: List[str]) -> argparse.Namespace:
        """Parse command line arguments."""
        return self.parser.parse_args(args)
    
    def run(self) -> int:
        """Run the CLI application."""
        args = self.parse_args(sys.argv[1:])
        
        if not hasattr(args, 'command') or args.command is None:
            self.parser.print_help()
            return 1
            
        # Import here to avoid circular imports
        from .commands import CommandRegistry
        
        registry = CommandRegistry()
        return registry.execute(args.command, args)
    
    def setup_logging(self, verbose: bool) -> None:
        """Configure logging based on verbosity level."""
        level = logging.DEBUG if verbose else logging.INFO
        logging.basicConfig(
            level=level,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )


def main() -> None:
    """Entry point for CLI application."""
    cli = CLI()
    exit_code = cli.run()
    sys.exit(exit_code)


if __name__ == '__main__':
    main()
