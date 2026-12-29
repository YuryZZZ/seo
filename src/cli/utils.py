import click

def print_success(message: str):
    click.echo(click.style(message, fg='green'))

def print_error(message: str):
    click.echo(click.style(message, fg='red', bold=True))

def print_info(message: str):
    click.echo(click.style(message, fg='blue'))
