class Conflict(Exception):
    """A request is well formed but cannot be honoured in its current state."""


class Deferred(Exception):
    """The operation is accepted but its outcome is not yet fully known."""

    def __init__(self, payload: dict):
        super().__init__('deferred result')
        self.payload = payload
