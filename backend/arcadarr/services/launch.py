"""Launch-command resolution.

Arcadarr does **not** execute the operator's emulator. It returns a
resolved command string that the operator copies / pipes / wires
into a desktop launcher of their choosing. The browser can't run
processes, the server shouldn't (it's a NAS / Docker container, not
the operator's desk machine), and even if it could, "what counts as
the right emulator" is a host-specific question.

So this module is purely *templating*. It takes a string with
``{token}`` placeholders and a context dict, returns the substituted
string. Unknown tokens are left as ``{unknown}`` rather than raising,
so a partial template still renders something the operator can fix.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from ..models import Edition, Game, Platform


def supported_tokens() -> tuple[str, ...]:
    """The token names ``render_for_edition`` will substitute. Documented
    in the UI's launch-command editor and in `docs/recommendations.md`.
    """
    return (
        "file",
        "filename",
        "file_dir",
        "file_quoted",
        "title",
        "platform_slug",
        "platform_folder",
    )


def render_template(template: str, context: dict[str, str]) -> str:
    """Substitute every ``{name}`` in ``template`` with
    ``context[name]``. Unknown tokens stay literal (so missing data
    surfaces visibly to the operator instead of silently disappearing).
    """
    if not template:
        return ""

    pattern = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")

    def replace(match: re.Match) -> str:
        name = match.group(1)
        value = context.get(name)
        return str(value) if value is not None else match.group(0)

    return pattern.sub(replace, template)


def context_for(edition: Edition, game: Game, platform: Platform) -> dict[str, str]:
    file_path = Path(edition.file_path or "")
    return {
        "file": str(file_path),
        "filename": file_path.name,
        "file_dir": str(file_path.parent) if file_path.parent != Path("") else "",
        "file_quoted": shlex.quote(str(file_path)),
        "title": game.title or "",
        "platform_slug": platform.slug or "",
        "platform_folder": platform.folder_name or "",
    }


def render_for_edition(
    edition: Edition,
    game: Game,
    platform: Platform,
) -> str | None:
    """Returns the resolved command, or None when the platform has no
    template configured."""
    template = platform.launch_command
    if not template:
        return None
    return render_template(template, context_for(edition, game, platform))
