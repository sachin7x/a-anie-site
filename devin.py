#!/usr/bin/env python3

import argparse
from rich.console import Console

console = Console()

def print_help():
    console.print('Help Menu:', style='bold blue')
    console.print('- setup: Set up the environment', style='green')
    console.print('- run: Start the application', style='green')
    console.print('- test: Run tests', style='green')

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Voice Dictation Startup CLI')
    parser.add_argument('command', help='Command to execute')
    args = parser.parse_args()

    if args.command == 'setup':
        console.print('Setting up the environment...', style='yellow')
    elif args.command == 'run':
        console.print('Starting the application...', style='yellow')
    elif args.command == 'test':
        console.print('Running tests...', style='yellow')
    elif args.command == 'help':
        print_help()
    else:
        console.print(f'Unknown command: {args.command}', style='red')
        console.print('Try `devin help` for a list of commands.', style='yellow')
        print_help()
