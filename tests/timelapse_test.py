import asyncio
import logging
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.klippy import DEFAULT_END_GCODE_PROGRESS, end_gcode_progress  # type: ignore
import bot.timelapse as timelapse_module  # type: ignore
from bot.timelapse import Timelapse  # type: ignore

SIZE = 500_000
PRINT_END_AT = 470_000  # the slicer settings after PRINT_END take 6 % of the file


class FakePrinter:
    """Answers the Moonraker queries of the bot."""

    def __init__(self, position):
        self.position = position
        self.moving = True

    async def make_request(self, _method, url):
        if "live_velocity" in url:
            status = {"idle_timeout": {"state": "Printing" if self.moving else "Ready"}, "motion_report": {"live_velocity": 50.0 if self.moving else 0.0}}
        else:
            status = {"motion_report": {"live_position": [*self.position, 10.0, 0.0]}}
        return MagicMock(json=lambda: {"result": {"status": status}})


def make_timelapse(printer, position):
    config = MagicMock()
    config.timelapse.final_frame = True
    config.timelapse.final_frame_position = position
    config.timelapse.interval = 0
    klippy = MagicMock()
    klippy.make_request = printer.make_request
    klippy.printing_filename = "part.gcode"
    klippy.end_gcode_progress = end_gcode_progress(PRINT_END_AT, SIZE)
    bot = MagicMock()
    bot.send_message = AsyncMock()
    bot.send_chat_action = AsyncMock()
    lapse = Timelapse(config, klippy, MagicMock(), MagicMock(), bot, None)
    lapse.upload_timelapse = AsyncMock()
    lapse.is_running = True
    return lapse


def frames(lapse):
    lapse._executors_pool.shutdown(wait=True)
    return lapse._camera.take_lapse_photo.call_count


def test_end_gcode_progress():
    # PRINT_END is running: Klipper reports the position before its line
    assert 0.92 < end_gcode_progress(PRINT_END_AT, SIZE) <= PRINT_END_AT / SIZE < DEFAULT_END_GCODE_PROGRESS
    # no slicer settings after the end-gcode
    assert end_gcode_progress(100_000_000, 100_000_000) == DEFAULT_END_GCODE_PROGRESS
    # small file: do not start while most of it is still to be printed
    assert end_gcode_progress(10_000, 40_000) > 0.24
    for end_byte, size in ((None, SIZE), (100, None), (0, 0), (200, 100)):
        assert end_gcode_progress(end_byte, size) == DEFAULT_END_GCODE_PROGRESS


def test_frame_is_taken_while_print_end_is_still_running():
    async def scenario():
        printer = FakePrinter([150.0, 150.0])
        lapse = make_timelapse(printer, (10.0, 250.0))
        lapse.watch_final_frame(0.5)
        assert lapse._final_watch_task is None
        lapse.watch_final_frame(PRINT_END_AT / SIZE)
        await asyncio.sleep(0.25)
        assert not lapse._final_frame_taken
        printer.position = [10.0, 250.0]
        await asyncio.sleep(0.25)
        assert printer.moving and lapse._final_frame_taken
        return lapse

    assert frames(asyncio.run(scenario())) == 1


def test_wrong_position_is_explained_and_does_not_delay(monkeypatch, caplog):
    async def scenario():
        printer = FakePrinter([0.0, 300.0])
        lapse = make_timelapse(printer, (0.0, 0.0))
        lapse.watch_final_frame(1.0)
        printer.moving = False
        await asyncio.wait_for(lapse._send_lapse(final_frame=True), timeout=20)
        return lapse

    monkeypatch.setattr(timelapse_module.logger, "propagate", True)
    with caplog.at_level(logging.WARNING):
        lapse = asyncio.run(scenario())
    assert frames(lapse) == 1
    assert "it stopped at 0.0,300.0" in caplog.text


@pytest.mark.parametrize("arrives", [True, False])
def test_print_completes_before_the_head_is_parked(arrives):
    async def scenario():
        printer = FakePrinter([150.0, 150.0])
        lapse = make_timelapse(printer, (10.0, 250.0))
        lapse.watch_final_frame(1.0)
        send = asyncio.create_task(lapse._send_lapse(final_frame=True))
        await asyncio.sleep(0.6)
        assert not lapse._final_frame_taken
        if arrives:
            printer.position = [10.0, 250.0]
            await asyncio.sleep(0.3)
            assert lapse._final_frame_taken
        printer.moving = False
        await asyncio.wait_for(send, timeout=20)
        return lapse

    assert frames(asyncio.run(scenario())) == 1
