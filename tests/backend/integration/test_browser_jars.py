"""Local check of the browser-jar helper with a synthetic endpoint. No database needed."""

from browser_jars import Browser
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient


def make_app():
    app = FastAPI()

    @app.post("/set/{name}")
    def set_cookie(name: str, response: Response):
        response.set_cookie("who", name, secure=True, path="/")
        return {}

    @app.get("/who")
    def who(request: Request):
        return {"who": request.cookies.get("who")}

    @app.delete("/who")
    def clear(response: Response):
        response.delete_cookie("who", path="/", secure=True)
        return {}

    return app


def test_two_browsers_keep_independent_cookie_jars_over_one_client():
    with TestClient(make_app(), base_url="https://synapse.example") as client:
        alice, bob = Browser(client), Browser(client)
        assert alice.post("/set/alice").status_code == 200
        assert bob.get("/who").json() == {"who": None}
        assert bob.post("/set/bob").status_code == 200
        assert alice.get("/who").json() == {"who": "alice"}
        assert bob.get("/who").json() == {"who": "bob"}
        assert client.get("/who").json() == {"who": None}  # The shared client stays clean.
        assert alice.delete("/who").status_code == 200
        assert alice.get("/who").json() == {"who": None}
        assert bob.get("/who").json() == {"who": "bob"}


def test_the_jar_type_comes_from_the_installed_client():
    with TestClient(make_app(), base_url="https://synapse.example") as client:
        assert type(Browser(client).jar) is type(client.cookies)
