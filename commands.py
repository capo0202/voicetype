import logging
import pyautogui

logger = logging.getLogger(__name__)


class CommandHandler:
    def __init__(self, voice_commands: dict[str, str]) -> None:
        self.commands: dict[str, str] = {
            k.lower().strip(): v for k, v in voice_commands.items()
        }

    def _execute_action(self, action: str) -> None:
        parts = [p.strip() for p in action.split('+')]
        if len(parts) == 1:
            pyautogui.press(parts[0])
        else:
            pyautogui.hotkey(*parts)
        logger.info("Voice command executed: %s", action)

    def handle(self, text: str) -> bool:
        normalized = text.lower().strip()
        if normalized in self.commands:
            self._execute_action(self.commands[normalized])
            return True
        return False

    def reload(self, voice_commands: dict[str, str]) -> None:
        self.commands = {k.lower().strip(): v for k, v in voice_commands.items()}
