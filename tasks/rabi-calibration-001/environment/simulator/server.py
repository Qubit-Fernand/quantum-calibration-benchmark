"""One synthetic case per sidecar. Serialize actions and lock the first terminal decision."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "benchmarks"))
import rabi_env as env


class Trial:
    def __init__(self, directory, seed=821000, stratum="partial"):
        self.path = Path(directory) / "record.json"
        # A restart must never silently reset the budget or overwrite a submission.
        self.path.touch(exist_ok=False)
        self.seed, self.stratum = seed, stratum
        self.state, self.truth = env.make_case(seed, stratum)
        self.save("open")

    def save(self, status, **details):
        record = dict(status=status, stratum=self.stratum, seed=self.seed,
                      truth=self.truth, state=self.state, **details)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(env.d.dumps(record), encoding="utf-8")
        tmp.replace(self.path)

    def view(self):
        if self.state["terminated"]:
            return {"closed": True}
        return env.public_view(self.state)

    def act(self, raw):
        if self.state["terminated"]:
            return {"closed": True, "error": "episode_terminated"}
        # If the solver crashes during acquisition, do not grade it as a timeout.
        self.save("processing")
        try:
            if len(raw) > 16384:
                raise env.d.ActionError("action_too_large")
            outcome = env.execute(self.state, self.truth, self.seed, raw.decode())
        except (env.d.ActionError, UnicodeDecodeError) as exc:
            self.state["terminated"] = True
            reason = str(exc).split(":")[0] if isinstance(exc, env.d.ActionError) else "invalid_encoding"
            self.save("invalid", reason=reason)
            return {"closed": True, "error": reason}
        except Exception:
            self.state["terminated"] = True
            raise
        if self.state["terminated"]:
            self.save("finished", outcome=outcome)
        else:
            self.save("open")
        return self.view()


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def reply(self, value):
        body = env.d.dumps(value).encode()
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
    serve(("0.0.0.0", 8000), "/private")
