"""The answering model: any OpenAI-compatible service, or a fake one for tests.

A failure is a result of its own: nothing is retried here.
"""

import http.client
import json
import time
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from assistant.settings import Settings

Messages = Sequence[Mapping[str, str]]


class ModelUnavailable(Exception):
    """The service could not be reached or could not serve the request."""


class ModelError(Exception):
    """The service refused the request or sent something unusable."""


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    seconds: float
    prompt_tokens: int | None
    completion_tokens: int | None
    finish_reason: str | None


class Model(Protocol):
    name: str

    def complete(self, messages: Messages, schema: dict) -> Completion: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Following a redirect would send the Authorization header to another address."""

    def redirect_request(self, *args, **kwargs):
        return None


class HttpModel:
    def __init__(
        self, settings: Settings, timeout: float = 120, max_tokens: int = 1500, seed: int = 42
    ) -> None:
        self.name = settings.llm_model
        self._url = settings.llm_base_url.rstrip("/") + "/chat/completions"
        self._api_key = settings.llm_api_key
        self._timeout = timeout
        self._max_tokens = max_tokens
        self._seed = seed
        self._opener = urllib.request.build_opener(_NoRedirect)

    def complete(self, messages: Messages, schema: dict) -> Completion:
        body = {
            "model": self.name,
            "messages": [dict(message) for message in messages],
            "temperature": 0,
            "max_tokens": self._max_tokens,
            "seed": self._seed,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "reply", "strict": True, "schema": schema},
            },
        }
        start = time.monotonic()
        raw = self._post(json.dumps(body).encode("utf-8"))
        return self._read(raw, time.monotonic() - start)

    def _post(self, data: bytes) -> bytes:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        # Every error is raised "from None": the original one may quote the headers.
        try:
            request = urllib.request.Request(self._url, data, headers, method="POST")
            with self._opener.open(request, timeout=self._timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            error.close()
            kind = ModelUnavailable if error.code >= 500 or error.code == 429 else ModelError
            raise kind(f"HTTP {error.code} from the model service") from None
        except TimeoutError:
            raise ModelUnavailable("the model service timed out") from None
        except urllib.error.URLError as error:
            if isinstance(error.reason, TimeoutError):
                raise ModelUnavailable("the model service timed out") from None
            raise ModelUnavailable("cannot connect to the model service") from None
        except (OSError, http.client.HTTPException):
            raise ModelUnavailable("the connection to the model service failed") from None
        except ValueError:
            raise ModelError("the request to the model service could not be built") from None

    def _read(self, raw: bytes, seconds: float) -> Completion:
        try:
            envelope = json.loads(raw)
            choice = envelope["choices"][0]
            finish_reason = choice.get("finish_reason")
            # Checked first: a reply cut by the length limit may have no content at all.
            if finish_reason == "length":
                raise ModelError("the reply was cut by the length limit")
            text = choice["message"]["content"]
            usage = envelope.get("usage") or {}
            prompt_tokens = usage.get("prompt_tokens")
            completion_tokens = usage.get("completion_tokens")
            model = envelope.get("model") or self.name
        except (ValueError, LookupError, TypeError, AttributeError, RecursionError):
            raise ModelError("malformed reply from the model service") from None
        if not isinstance(text, str):
            raise ModelError("malformed reply from the model service")
        return Completion(text, model, seconds, prompt_tokens, completion_tokens, finish_reason)


class FakeModel:
    """Give fixed texts, or raise the given errors, in order. For tests."""

    name = "fake"

    def __init__(self, replies: Sequence[str | Exception]) -> None:
        self._replies = list(replies)
        self.received: list[list[dict[str, str]]] = []

    def complete(self, messages: Messages, schema: dict) -> Completion:
        self.received.append([dict(message) for message in messages])
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return Completion(reply, self.name, 0.0, None, None, "stop")
