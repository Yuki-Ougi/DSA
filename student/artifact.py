"""TODO: implement initial artifact data; introductory gameplay has no artifacts."""
from src.api import ArtifactDefinition, Position


class Artifact:
    """Expose read-only canonical identity, position, and nonnegative value."""

    def __init__(self, artifact_id: str, position: Position, value: int) -> None:
        if not isinstance(artifact_id, str) or not artifact_id.strip():
            raise ValueError("artifact_id must be a non-empty string")
        if not isinstance(position, Position):
            raise TypeError("position must be a position")
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("value must be an integer")
        if value < 0:
            raise ValueError("value can't be negative")
        
        self._artifact_id = artifact_id
        self._position = position
        self._value = value

    @property
    def artifact_id(self) -> str:
        return self._artifact_id

    @property
    def position(self) -> Position:
        return self._position

    @property
    def value(self) -> int:
        return self._value
