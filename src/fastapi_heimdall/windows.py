from enum import Enum


class Window(Enum):
    MINUTE = 60
    HOUR = 3600
    DAY = 86400

    @property
    def seconds(self) -> int:
        return self.value

    @property
    def key_name(self) -> str:
        return self.name.lower()
