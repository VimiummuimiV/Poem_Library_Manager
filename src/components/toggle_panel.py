"""One show-or-hide behavior for every panel: its button and its hotkey open it when hidden and close it when shown."""


class TogglePanel:
    """Mixin for a widget with open_panel(*arguments) and close_panel(); toggle_panel is the one entry for buttons and hotkeys."""

    def toggle_panel(self, *arguments) -> None:
        """Close the panel when it is open for these arguments, open it otherwise."""
        if self.is_open_for(*arguments):
            self.close_panel()
        else:
            self.open_panel(*arguments)

    def is_open_for(self, *arguments) -> bool:
        """True when the panel is shown; a panel that works on something overrides it to compare."""
        return self.isVisible()
