"""Audio alerts. Falls back to silence if no audio device is available."""

from __future__ import annotations

import os
import time
from pathlib import Path

from .detector import AlarmLevel
from .settings import ALERT_SOUND, WARNING_SOUND


class Alarm:
    """Loops the alarm sound while drowsy and plays a short chime for warnings."""

    def __init__(
        self,
        enabled: bool = True,
        alarm_sound: Path = ALERT_SOUND,
        warning_sound: Path = WARNING_SOUND,
        warning_cooldown: float = 8.0,
    ) -> None:
        self.enabled = enabled
        self.muted = False
        self.warning_cooldown = warning_cooldown
        self._last_warning = -1e9
        self._alarm_playing = False
        self._alarm = self._warning = None
        if not enabled:
            return
        try:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            import pygame

            pygame.mixer.init()
            self._alarm = pygame.mixer.Sound(str(alarm_sound))
            self._warning = pygame.mixer.Sound(str(warning_sound))
        except Exception as exc:  # no audio device, missing codec, etc.
            print(f"Sound disabled: {exc}")
            self.enabled = False

    def update(self, level: AlarmLevel, now: float | None = None) -> None:
        if not self.enabled:
            return
        now = time.monotonic() if now is None else now
        if level is AlarmLevel.ALARM and not self.muted:
            if not self._alarm_playing:
                self._alarm.play(loops=-1)
                self._alarm_playing = True
            return
        self._stop_alarm()
        if level is AlarmLevel.WARNING and not self.muted and now - self._last_warning >= self.warning_cooldown:
            self._warning.play()
            self._last_warning = now

    def toggle_mute(self) -> bool:
        self.muted = not self.muted
        if self.muted:
            self._stop_alarm()
        return self.muted

    def _stop_alarm(self) -> None:
        if self._alarm_playing:
            self._alarm.stop()
            self._alarm_playing = False

    def close(self) -> None:
        if not self.enabled:
            return
        self._stop_alarm()
        import pygame

        pygame.mixer.quit()
