"""One synthetic case per sandbox. Serialize actions and lock the first terminal decision."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "benchmarks"))
import rabi_env as env


class Trial:
    def __init__(self, directory):
        self.path = Path(directory) / "record.json"
        # A restart must never silently reset the budget or overwrite a submission.
        self.path.touch(exist_ok=False)
        case = json.loads(Path(__file__).with_name("case.json").read_text())
        self.seed = case["seed"]
        self.state, self.truth = env.make_case(**case)
        self.actions = []
        self.save("open")

    def save(self, status, **details):
        record = dict(status=status, actions=self.actions, **details)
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
            text = raw.decode()
            action, _, _ = env.validate(text, self.state)
            if action["action"] == "scan":
                env.execute(self.state, self.truth, self.seed, text)
            else:
                # Lock immediately. Only the independent verifier acquires validation blocks.
                self.state["terminated"] = True
            self.actions.append(action)
        except (env.d.ActionError, UnicodeDecodeError) as exc:
            self.state["terminated"] = True
            reason = str(exc).split(":")[0] if isinstance(exc, env.d.ActionError) else "invalid_encoding"
            self.save("invalid", reason=reason)
            return {"closed": True, "error": reason}
        except Exception:
            self.state["terminated"] = True
            raise
        self.save("finished" if self.state["terminated"] else "open")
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
    serve(("127.0.0.1", 8000), "/private")
