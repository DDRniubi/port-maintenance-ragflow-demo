"""Authenticated local OpenAI-compatible E5 endpoint for the local RAGFlow stack.

RAGFlow's OpenAI driver does not send input_type, so both ingestion and query
use the same passage prefix. This is a documented symmetric demo configuration,
not a claim of benchmark-optimal E5 retrieval.
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
from dynamic_kb_demo.local_models import LocalModels, tokenizer
from .client import PRIVATE

MODEL = 'multilingual-e5-small-local'
SECRET = PRIVATE / 'local-embedding.json'


def settings():
    PRIVATE.mkdir(exist_ok=True)
    if not SECRET.exists():
        SECRET.write_text(json.dumps({'key': secrets.token_urlsafe(32)}), encoding='utf-8')
    return json.loads(SECRET.read_text(encoding='utf-8'))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def respond(self, status, value):
        raw = json.dumps(value, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def authorized(self):
        return secrets.compare_digest(self.headers.get('Authorization', ''), 'Bearer ' + self.server.key)

    def do_GET(self):
        if self.path == '/health':
            self.respond(200, {'status': 'ok', 'model': MODEL, 'dimensions': 384})
            return
        if not self.authorized():
            self.respond(401, {'error': 'Unauthorized'})
            return
        if self.path == '/v1/models':
            self.respond(200, {'object': 'list', 'data': [{'id': MODEL, 'object': 'model', 'owned_by': 'local-demo'}]})
        else:
            self.respond(404, {'error': 'Not found'})

    def do_POST(self):
        if not self.authorized():
            self.respond(401, {'error': 'Unauthorized'})
            return
        if self.path != '/v1/embeddings':
            self.respond(404, {'error': 'Not found'})
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 2_000_000:
                raise ValueError('Request size invalid')
            body = json.loads(self.rfile.read(size))
            texts = body.get('input')
            if isinstance(texts, str):
                texts = [texts]
            if not isinstance(texts, list) or not 0 < len(texts) <= 128 or any(not isinstance(t, str) or len(t) > 100_000 for t in texts):
                raise ValueError('input must be a list of 1-128 strings')
            if body.get('model') != MODEL or body.get('dimensions', 384) != 384:
                raise ValueError('Only the local 384-dimensional model is available')
            if body.get('encoding_format', 'float') != 'float':
                raise ValueError('Only float embeddings are supported')
            vectors = self.server.models.embeddings(texts, role='passage').tolist()
            tokens = sum(len(x.ids) for x in tokenizer('e5', 512).encode_batch(['passage: ' + t for t in texts]))
            self.respond(200, {'object': 'list', 'model': MODEL,
                'data': [{'object': 'embedding', 'index': i, 'embedding': v} for i, v in enumerate(vectors)],
                'usage': {'prompt_tokens': tokens, 'total_tokens': tokens}})
        except (ValueError, TypeError) as exc:
            self.respond(400, {'error': str(exc)})
        except Exception:
            self.respond(500, {'error': 'Local embedding inference failed; check the local process log'})
            raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=8772)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.key = settings()['key']
    server.models = LocalModels()
    print(f'Local E5 embeddings ready on port {args.port}; authenticated requests only', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
