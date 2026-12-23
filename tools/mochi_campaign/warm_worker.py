"""Local request transport for an owned Mochi test session."""

import argparse
import json
from pathlib import Path
import secrets
import socket


ENDPOINT = 'worker.json'
MESSAGE_LIMIT = 64 * 1024


def read_message(connection):
    with connection.makefile('rb') as stream:
        line = stream.readline(MESSAGE_LIMIT + 1)
    if not line.endswith(b'\n') or len(line) > MESSAGE_LIMIT:
        raise ValueError('Missing or oversized worker message')
    message = json.loads(line)
    if not isinstance(message, dict):
        raise ValueError('Expected a worker message object')
    return message


def send_message(connection, message):
    connection.sendall(json.dumps(message).encode('utf-8') + b'\n')


def serve(directory, idle_seconds, record, close):
    """Handle one request at a time until a stop request or idle timeout."""
    endpoint = directory / ENDPOINT
    token = secrets.token_hex(32)
    with socket.create_server(('127.0.0.1', 0)) as listener:
        temporary = endpoint.with_suffix('.tmp')
        temporary.write_text(json.dumps({'port': listener.getsockname()[1], 'token': token}), encoding='utf-8')
        temporary.replace(endpoint)
        print(f'Warm worker ready at {directory}', flush=True)
        try:
            listener.settimeout(idle_seconds)
            while True:
                try:
                    connection, _ = listener.accept()
                except TimeoutError:
                    print('Warm worker idle timeout', flush=True)
                    return
                with connection:
                    connection.settimeout(5)
                    stopping = False
                    try:
                        request = read_message(connection)
                        if request.pop('token', None) != token:
                            raise ValueError('Invalid worker endpoint')
                        action = request.pop('action', None)
                        if action == 'stop':
                            stopping = True
                            close()
                            result = {'status': 'stopped'}
                        elif action == 'record':
                            result = record(request['name'], request['cases'], request['repeat'])
                        else:
                            raise ValueError('Unknown worker action')
                    except (KeyError, ValueError, OSError, RuntimeError, TypeError) as error:
                        result = {'status': 'failed', 'reason': str(error)}
                    try:
                        send_message(connection, result)
                    except OSError:
                        # Preserve the batch on disk if the submitting terminal goes away.
                        pass
                    if stopping:
                        return
        finally:
            endpoint.unlink(missing_ok=True)


def client(action, argv):
    cli = argparse.ArgumentParser(prog=f'run.py {action}', description='Send a request to a local Mochi warm worker.')
    cli.add_argument('worker', type=Path)
    if action == 'submit':
        cli.add_argument('name', help='Unique name for the output batch')
        cli.add_argument('--cases', nargs='+')
        cli.add_argument('--repeat', type=int, default=2)
    args = cli.parse_args(argv)
    try:
        endpoint = json.loads((args.worker / ENDPOINT).read_text(encoding='utf-8'))
        request = {'token': endpoint['token'], 'action': 'stop'}
        if action == 'submit':
            request.update(action='record', name=args.name, cases=args.cases, repeat=args.repeat)
        with socket.create_connection(('127.0.0.1', endpoint['port']), timeout=5) as connection:
            connection.settimeout(None)
            send_message(connection, request)
            result = read_message(connection)
    except (KeyError, ValueError, OSError) as error:
        cli.exit(1, f'Warm worker at {args.worker}: {error}\n')
    print(json.dumps(result), flush=True)
    return 1 if result['status'] == 'failed' else 0
