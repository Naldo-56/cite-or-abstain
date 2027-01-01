import json
import socket
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from assistant.model import (
    Completion,
    FakeModel,
    HttpModel,
    ModelError,
    ModelUnavailable,
)
from assistant.settings import Settings

KEY = "sk-very-secret-0123"
MESSAGES = [{"role": "system", "content": "Règle."}, {"role": "user", "content": "Été ?"}]
SCHEMA = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}


def envelope(content="{}", finish_reason="stop", **extra):
    choice = {"message": {"role": "assistant", "content": content}, "finish_reason": finish_reason}
    return json.dumps({"choices": [choice], **extra})


class Service(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.status = 200
        self.body = envelope()
        self.headers = {}
        self.delay = threading.Event()
        self.delay.set()
        self.requests = []

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}/v1"


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.requests.append((self.path, self.headers, body))
        self.server.delay.wait(10)
        self.send_response(self.server.status)
        for name, value in self.server.headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(self.server.body.encode("utf-8"))

    def log_message(self, *args):
        pass


@pytest.fixture(autouse=True)
def no_proxy(monkeypatch):
    monkeypatch.setenv("no_proxy", "127.0.0.1")


@pytest.fixture
def service():
    server = Service()
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    yield server
    server.delay.set()
    server.shutdown()
    server.server_close()


def model(url, key=KEY, **options):
    return HttpModel(Settings("db", url, "some-model", key), **options)


def failure(client, kind):
    with pytest.raises(kind) as caught:
        client.complete(MESSAGES, SCHEMA)
    assert KEY not in "".join(traceback.format_exception(caught.value))
    assert KEY not in repr(caught.value)
    return str(caught.value)


def test_exact_request(service):
    model(service.url + "/", seed=7, max_tokens=99).complete(MESSAGES, SCHEMA)

    [(path, headers, body)] = service.requests
    assert path == "/v1/chat/completions"
    assert headers["Content-Type"] == "application/json"
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert json.loads(body) == {
        "model": "some-model",
        "messages": MESSAGES,
        "temperature": 0,
        "max_tokens": 99,
        "seed": 7,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "reply", "strict": True, "schema": SCHEMA},
        },
    }


def test_default_limits_and_no_header_without_a_key(service):
    model(service.url, key="").complete(MESSAGES, SCHEMA)

    [(_, headers, body)] = service.requests
    assert headers["Authorization"] is None
    assert (json.loads(body)["max_tokens"], json.loads(body)["seed"]) == (1500, 42)


def test_completion(service):
    usage = {"prompt_tokens": 12, "completion_tokens": 3}
    service.body = envelope("Réponse", model="served-model", usage=usage)

    completion = model(service.url).complete(MESSAGES, SCHEMA)

    assert completion.seconds >= 0
    assert completion == Completion("Réponse", "served-model", completion.seconds, 12, 3, "stop")


def test_completion_without_usage_or_model_name(service):
    completion = model(service.url).complete(MESSAGES, SCHEMA)

    assert completion.model == "some-model"
    assert (completion.prompt_tokens, completion.completion_tokens) == (None, None)


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (500, ModelUnavailable),
        (503, ModelUnavailable),
        (429, ModelUnavailable),
        (400, ModelError),
        (401, ModelError),
        (404, ModelError),
    ],
)
def test_http_errors_are_not_retried(service, status, kind):
    service.status = status
    service.body = f"refused: Bearer {KEY}"

    assert failure(model(service.url), kind) == f"HTTP {status} from the model service"
    assert len(service.requests) == 1


def test_redirect_is_not_followed(service):
    service.status = 302
    service.headers = {"Location": service.url + "/elsewhere"}

    assert failure(model(service.url), ModelError) == "HTTP 302 from the model service"
    assert len(service.requests) == 1


def test_timeout(service):
    service.delay.clear()

    message = failure(model(service.url, timeout=0.2), ModelUnavailable)

    assert message == "the model service timed out"
    assert len(service.requests) == 1


def test_connection_refused():
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
        failure(model(f"http://127.0.0.1:{port}/v1"), ModelUnavailable)


def test_incomplete_response(service):
    service.headers = {"Content-Length": "10000"}

    failure(model(service.url), ModelUnavailable)


@pytest.mark.parametrize(
    "body",
    [
        "<html>",
        "[]",
        "{}",
        '{"choices": []}',
        '{"choices": [null]}',
        '{"choices": [{"message": {}}]}',
        envelope(content=None),
    ],
)
def test_bad_envelope(service, body):
    service.body = body

    assert failure(model(service.url), ModelError) == "malformed reply from the model service"


@pytest.mark.parametrize("content", ['{"result": ', None])
def test_cut_reply(service, content):
    service.body = envelope(content, finish_reason="length")

    assert failure(model(service.url), ModelError) == "the reply was cut by the length limit"


@pytest.mark.parametrize(
    ("url", "key"),
    [("not a url", KEY), (None, KEY + "\nX: y"), (None, KEY + "€")],
)
def test_unusable_settings_do_not_show_the_key(service, url, key):
    failure(model(url or service.url, key=key), ModelError)
    assert service.requests == []


def test_repr_hides_the_key():
    assert KEY not in repr(model("http://127.0.0.1/v1"))


def test_fake_model_replies_in_order_and_keeps_the_messages():
    fake = FakeModel(["un", ModelUnavailable("down"), "deux"])
    messages = [{"role": "user", "content": "Bonjour"}]

    assert fake.complete(messages, SCHEMA).text == "un"
    messages[0]["content"] = "changed afterwards"
    with pytest.raises(ModelUnavailable):
        fake.complete(messages, SCHEMA)
    assert fake.complete(MESSAGES, SCHEMA).text == "deux"

    assert fake.received[0] == [{"role": "user", "content": "Bonjour"}]
    assert fake.received[2] == MESSAGES
