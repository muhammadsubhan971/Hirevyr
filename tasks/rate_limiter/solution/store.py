class Store:
    """Simple in-memory key-value store."""

    def __init__(self):
        self._data = {}

    def get(self, key):
        return list(self._data.get(key, []))

    def set(self, key, value):
        self._data[key] = list(value)
