"""Independent browser cookie jars over one running Starlette ``TestClient``."""


class Browser:
    """One cookie jar per user over the one application and its one event loop.

    The jar type comes from the installed TestClient (httpx2 here), never from a named library.
    """

    def __init__(self, client):
        self.client = client
        self._new = type(client.cookies)
        self.jar = self._new()

    def request(self, method, *args, **kwargs):
        self.client.cookies = self.jar  # The setter copies the jar into the client.
        try:
            return getattr(self.client, method)(*args, **kwargs)
        finally:
            self.jar = self.client.cookies
            self.client.cookies = self._new()

    def get(self, *args, **kwargs):
        return self.request("get", *args, **kwargs)

    def post(self, *args, **kwargs):
        return self.request("post", *args, **kwargs)

    def put(self, *args, **kwargs):
        return self.request("put", *args, **kwargs)

    def patch(self, *args, **kwargs):
        return self.request("patch", *args, **kwargs)

    def delete(self, *args, **kwargs):
        return self.request("delete", *args, **kwargs)

    @property
    def app(self):
        return self.client.app
