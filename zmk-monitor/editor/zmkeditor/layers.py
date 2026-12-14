"""Layer list rules: names, moves and the selected tab after a change. Pure: no Qt.

The daemon takes layer indexes for AddLayer, RemoveLayer and MoveLayer, and layer IDs for
RenameLayer and SetBinding. The helpers below keep the selected tab on the same layer.
"""


def name_error(name: str, max_length: int) -> str | None:
    """Why a layer name is not allowed, or None."""
    text = name.strip()
    if not text:
        return "A layer name cannot be empty."
    if len(text) > max_length:
        return f"A layer name can have at most {max_length} characters."
    return None


def move_target(index: int, count: int, step: int) -> int | None:
    """The index that a layer moves to with one step, or None at the edge."""
    target = index + step
    if 0 <= target < count:
        return target
    return None


def index_after_move(selected: int, start: int, dest: int) -> int:
    """The selected index after the layer at start moved to dest. The other layers shift by one."""
    if selected == start:
        return dest
    if start < dest and start < selected <= dest:
        return selected - 1
    if dest < start and dest <= selected < start:
        return selected + 1
    return selected


def index_after_remove(selected: int, removed: int, remaining: int) -> int:
    """The selected index after the layer at removed is gone. remaining is the count after the removal."""
    if remaining <= 0:
        return 0
    if selected > removed:
        return selected - 1
    return min(selected, remaining - 1)
