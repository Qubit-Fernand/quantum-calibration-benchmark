"""One synthetic case per sandbox. Serialize actions and lock the first terminal decision."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from episode import Episode, InvalidAction


class Trial:
    def __init__(self, directory):
        self.path = Path(directory) / "record.json"
        # A restart must never silently reset the budget or overwrite a submission.
        self.path.touch(exist_ok=False)
        self.episode = Episode(Path(__file__).resolve().parent)
        self.closed = False
        self.actions = []
        self.save("open")

    def save(self, status, **details):
        record = dict(status=status, actions=self.actions, **self.episode.identity, **details)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, allow_nan=False), encoding="utf-8")
        tmp.replace(self.path)

    def view(self):
        if self.closed:
            return {"closed": True}
        return self.episode.view()

    def act(self, raw):
        if self.closed:
            return {"closed": True, "error": "episode_terminated"}
        # If the solver crashes during acquisition, do not grade it as a timeout.
        self.save("processing")
        try:
            if len(raw) > 16384:
                raise InvalidAction("action_too_large")
            action = self.episode.apply(raw.decode())
            self.actions.append(action)
            self.closed = action["action"] != "scan"
        except (InvalidAction, UnicodeDecodeError) as exc:
            self.closed = True
            reason = str(exc) if isinstance(exc, InvalidAction) else "invalid_encoding"
            self.save("invalid", reason=reason)
            return {"closed": True, "error": reason}
        except Exception:
            self.closed = True
            raise
        self.save("finished" if self.closed else "open")
        return self.view()


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def reply(self, value):
        body = json.dumps(value, allow_nan=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self.reply({"ready": True})
        elif self.path == "/state":
            self.reply(self.server.trial.view())
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/action":
            return self.send_error(404)
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        raw = self.rfile.read(max(0, min(size, 16385)))
        self.reply(self.server.trial.act(raw))


def serve(address, directory):
    with HTTPServer(address, Handler) as server:
        server.trial = Trial(directory)
        print(server.server_port, flush=True)
        server.serve_forever()


if __name__ == "__main__":
    serve(("127.0.0.1", 8000), "/private")
