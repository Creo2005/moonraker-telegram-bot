import asyncio
from concurrent.futures import ThreadPoolExecutor
import gc
import logging
from pathlib import Path
import shutil
from typing import Awaitable, Callable, Optional, Tuple

from apscheduler.schedulers.base import BaseScheduler  # type: ignore
from telegram import Bot, Message
from telegram.constants import ChatAction
from telegram.error import BadRequest

from camera import Camera
from configuration import ConfigWrapper
from klippy import Klippy

logger = logging.getLogger(__name__)


def logging_callback(future):
    exc = future.exception()

    if exc is None:
        return

    logger.error(exc, exc_info=(type(exc), exc, exc.__traceback__))


class Timelapse:
    def __init__(
        self,
        config: ConfigWrapper,
        klippy: Klippy,
        camera: Camera,
        scheduler: BaseScheduler,
        bot: Bot,
        logging_handler: logging.Handler,
    ):
        self._enabled: bool = config.timelapse.enabled and camera.enabled
        self._mode_manual: bool = config.timelapse.mode_manual
        self._height: float = config.timelapse.height
        self._interval: int = config.timelapse.interval
        self._target_fps: int = config.timelapse.target_fps
        self._limit_fps: bool = config.timelapse.limit_fps
        self._min_lapse_duration: int = config.timelapse.min_lapse_duration
        self._max_lapse_duration: int = config.timelapse.max_lapse_duration
        self._max_upload_file_size: int = config.bot_config.max_upload_file_size
        self._last_frame_duration: int = config.timelapse.last_frame_duration

        self._after_lapse_gcode: str = config.timelapse.after_lapse_gcode
        self._send_finished_lapse: bool = config.timelapse.send_finished_lapse
        self._oversized_dir: str = config.timelapse.oversized_dir
        self._after_photo_gcode: str = config.timelapse.after_photo_gcode
        self._final_frame: bool = config.timelapse.final_frame
        self._final_frame_position: Tuple[float, float] = config.timelapse.final_frame_position or ()  # type: ignore
        self._final_frame_taken: bool = False
        self._gcode_name: str = ""  # file of the running time-lapse, kept if end-gcode clears it
        self._final_watch_task: Optional[asyncio.Task] = None
        # called after the video is sent to the chat (set in main.py)
        self.on_lapse_sent: Optional[Callable[[], Awaitable[None]]] = None

        self._silent_progress: bool = config.telegram_ui.silent_progress

        self._klippy: Klippy = klippy
        self._camera: Camera = camera

        # push params to cameras instances
        self._camera.target_fps = self._target_fps
        self._camera.limit_fps = self._limit_fps
        self._camera.min_lapse_duration = self._min_lapse_duration
        self._camera.max_lapse_duration = self._max_lapse_duration
        self._camera.last_frame_duration = self._last_frame_duration

        self._sched: BaseScheduler = scheduler
        self._chat_id: int = config.secrets.chat_id
        self._bot: Bot = bot

        self._running: bool = False
        self._paused: bool = False
        self._last_height: float = 0.0

        self._executors_pool: ThreadPoolExecutor = ThreadPoolExecutor(2, thread_name_prefix="timelapse_pool")

        if logging_handler:
            logger.addHandler(logging_handler)
        if config.bot_config.debug:
            logger.setLevel(logging.DEBUG)

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, new_value: bool):
        self._enabled = new_value

    @property
    def manual_mode(self) -> bool:
        return self._mode_manual

    @manual_mode.setter
    def manual_mode(self, new_value: bool):
        self._mode_manual = new_value

    @property
    def interval(self) -> int:
        return self._interval

    @interval.setter
    def interval(self, new_value: int):
        if new_value == 0:
            self._interval = new_value
            self._remove_timelapse_timer()
        elif new_value > 0:
            self._interval = new_value
            self._reschedule_timelapse_timer()

    @property
    def height(self) -> float:
        return self._height

    @height.setter
    def height(self, new_value: float):
        if new_value >= 0:
            self._height = new_value

    @property
    def target_fps(self) -> int:
        return self._target_fps

    @target_fps.setter
    def target_fps(self, new_value: int):
        if new_value >= 1:
            self._target_fps = new_value
            self._camera.target_fps = new_value

    @property
    def min_lapse_duration(self) -> int:
        return self._min_lapse_duration

    @min_lapse_duration.setter
    def min_lapse_duration(self, new_value: int):
        if new_value >= 0:
            if new_value <= self._max_lapse_duration and new_value != 0:
                logger.warning("Min lapse duration %s is lower than max lapse duration %s", new_value, self._max_lapse_duration)
            self._min_lapse_duration = new_value
            self._camera.min_lapse_duration = new_value

    @property
    def max_lapse_duration(self) -> int:
        return self._max_lapse_duration

    @max_lapse_duration.setter
    def max_lapse_duration(self, new_value: int):
        if new_value >= 0:
            if new_value <= self._min_lapse_duration and new_value != 0:
                logger.warning("Max lapse duration %s is lower than min lapse duration %s", new_value, self._min_lapse_duration)
            self._max_lapse_duration = new_value
            self._camera.max_lapse_duration = new_value

    @property
    def last_frame_duration(self) -> int:
        return self._last_frame_duration

    @last_frame_duration.setter
    def last_frame_duration(self, new_value: int):
        if new_value >= 0:
            self._last_frame_duration = new_value
            self._camera.last_frame_duration = new_value

    @property
    def is_running(self) -> bool:
        return self._running

    @is_running.setter
    def is_running(self, new_val: bool) -> None:
        self._running = new_val
        self._paused = False
        if new_val:
            self._camera.reset_lapse_name()
            self._gcode_name = self._klippy.printing_filename
            self._add_timelapse_timer()
            self._camera.lapse_missed_frames = 0
            self._final_frame_taken = False
            self._stop_final_watch()
        else:
            self._remove_timelapse_timer()

    @property
    def paused(self) -> bool:
        return self._paused

    @paused.setter
    def paused(self, new_val: bool):
        self._paused = new_val
        if new_val:
            self._remove_timelapse_timer()
        elif self._running:
            self._add_timelapse_timer()

    def take_lapse_photo(self, position_z: float = -1001, manually: bool = False, gcode: bool = False) -> None:
        if not self._enabled:
            logger.debug("lapse is disabled")
            return
        elif not self._klippy.printing_filename:
            logger.debug("lapse is inactive for file undefined")
            return
        elif not self._running:
            logger.debug("lapse is not running at the moment")
            return
        elif self._paused and not manually:
            logger.debug("lapse is paused at the moment")
            return
        elif not self._mode_manual and self._klippy.printing_duration <= 0.0:
            logger.debug("lapse must not run with auto mode and zero print duration")
            return
        elif self._final_frame_taken:
            logger.debug("final frame already taken, no more frames for this print")
            return

        self._gcode_name = self._klippy.printing_filename
        gcode_command = self._after_photo_gcode if gcode and self._after_photo_gcode else ""

        if self._height > 0.0 and (position_z >= self._last_height + self._height or 0.0 < position_z < self._last_height - self._height):
            self._executors_pool.submit(self._camera.take_lapse_photo, gcode=gcode_command).add_done_callback(logging_callback)
            self._last_height = position_z
        elif position_z < -1000:
            self._executors_pool.submit(self._camera.take_lapse_photo, gcode=gcode_command).add_done_callback(logging_callback)

    def take_test_lapse_photo(self) -> None:
        self._executors_pool.submit(self._camera.take_lapse_photo).add_done_callback(logging_callback)

    def clean(self) -> None:
        self._stop_final_watch()
        self._camera.clean()

    def _add_timelapse_timer(self) -> None:
        if self._interval > 0 and not self._sched.get_job("timelapse_timer"):
            self._sched.add_job(
                self.take_lapse_photo,
                "interval",
                seconds=self._interval,
                id="timelapse_timer",
            )

    def _remove_timelapse_timer(self) -> None:
        if self._sched.get_job("timelapse_timer"):
            self._sched.remove_job("timelapse_timer")

    def _reschedule_timelapse_timer(self) -> None:
        if self._interval > 0 and self._sched.get_job("timelapse_timer"):
            self._sched.add_job(
                self.take_lapse_photo,
                "interval",
                seconds=self._interval,
                id="timelapse_timer",
                replace_existing=True,
            )

    def _copy_oversized(self, video_path: str, lapse_filename: str) -> str:
        target_dir = Path(self._oversized_dir).expanduser()
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{Path(lapse_filename).name}.mp4"
        shutil.copy2(video_path, target)
        return str(target)

    async def _save_oversized(self, video_path: str, lapse_filename: str, info_mess) -> str:
        """Keep the full-size video in [timelapse] save_oversized_dir before it is shrunk for Telegram."""
        if not self._oversized_dir:
            return ""
        await info_mess.edit_text(text=f"Time-lapse is bigger than {self._max_upload_file_size} MB, saving the full-size video")
        try:
            saved = await asyncio.get_running_loop().run_in_executor(None, self._copy_oversized, video_path, lapse_filename)
            logger.info("Full-size time-lapse saved to %s", saved)
            return saved
        except Exception as copy_ex:  # pylint: disable=W0703
            logger.warning("Failed to save the full-size time-lapse to %s: %s", self._oversized_dir, copy_ex)
            return ""

    async def upload_timelapse(self, lapse_filename: str, info_mess, gcode_name_out: str = None) -> None:
        sent = False
        encoded = False
        try:
            (
                video_bytes,
                thumb_bytes,
                width,
                height,
                video_path,
                gcode_name,
            ) = await self._camera.create_timelapse(lapse_filename, lapse_filename if gcode_name_out is None else gcode_name_out, info_mess)
            encoded = True

            if self._send_finished_lapse:
                max_bytes = self._max_upload_file_size * 1024 * 1024
                saved_full = ""
                if len(video_bytes) > max_bytes:
                    saved_full = await self._save_oversized(video_path, lapse_filename, info_mess)
                    try:
                        video_bytes = await self._camera.fit_video_to_size(video_path, max_bytes, info_mess)
                    except Exception as fit_ex:
                        logger.warning("Failed to fit time-lapse into %s MB: %s", self._max_upload_file_size, fit_ex)

                await info_mess.edit_text(text="Uploading time-lapse")

                if len(video_bytes) > max_bytes:
                    await info_mess.edit_text(
                        text=f"Telegram bots have a {self._max_upload_file_size}mb filesize restriction, please retrieve the timelapse from the configured folder\n{saved_full or video_path}"
                    )
                else:
                    lapse_caption = f"time-lapse of {gcode_name}"
                    if self._camera.lapse_missed_frames > 0:
                        lapse_caption += f"\n{self._camera.lapse_missed_frames} frames missed"
                    if saved_full:
                        lapse_caption += f"\nFull-size video: {saved_full}"
                    await self._bot.send_video(
                        self._chat_id,
                        video=video_bytes,
                        thumbnail=thumb_bytes,
                        width=width,
                        height=height,
                        caption=lapse_caption,
                        write_timeout=600,
                        disable_notification=self._silent_progress,
                    )
                    try:
                        await self._bot.delete_message(self._chat_id, message_id=info_mess.message_id)
                    except BadRequest as badreq:
                        logger.warning("Failed deleting message \n%s", badreq)
                    sent = True
                    if self.on_lapse_sent is not None:
                        try:
                            await self.on_lapse_sent()
                        except Exception as del_ex:  # pylint: disable=W0703
                            logger.warning("Failed after sending the time-lapse: %s", del_ex)
            else:
                await info_mess.edit_text(text="Time-lapse creation finished")

            video_bio_nbytes = len(video_bytes)

            thumb_bytes = None  # type: ignore
            video_bytes = None  # type: ignore
            del video_bytes, thumb_bytes

            gc.collect()

            if self._after_lapse_gcode and gcode_name_out is not None:
                # Todo: add exception handling
                await self._klippy.save_data_to_marco(video_bio_nbytes, video_path, f"{gcode_name}.mp4")
                await self._klippy.execute_gcode_script(self._after_lapse_gcode.strip())

            # keep the video only if it exists nowhere else (not sent, not copied) or a macro still needs it
            keep_video = bool(self._after_lapse_gcode) or (not sent and not self._camera.copies_to_ready_dir)
            self._camera.finish_lapse(lapse_filename, keep_video=keep_video)
            try:
                await asyncio.get_running_loop().run_in_executor(None, self._camera.prune_saved_videos)
            except Exception as prune_ex:  # pylint: disable=W0703
                logger.warning("Failed to remove old saved time-lapses: %s", prune_ex)
        except Exception as ex:
            logger.warning("Failed to send time-lapse to telegram bot: %s", ex)
            text = f"Failed to send time-lapse to telegram bot: {str(ex)}"
            if encoded:
                try:
                    self._camera.finish_lapse(lapse_filename, keep_video=False)
                except Exception as clean_ex:
                    logger.warning("Failed to clean time-lapse files: %s", clean_ex)
            else:
                # Building the video failed: keep the frames, the bot offers to build the time-lapse again on its next start.
                text += "\nThe frames are kept for 24 hours: restart the bot (e.g. after updating it) and it will offer to build this time-lapse again."
            await info_mess.edit_text(text=text)

    async def _wait_motion_finished(self, timeout: int = 180) -> None:
        """Klipper reports "complete" when the file is read, while end-gcode moves (parking, bed lowering) may still be running."""
        deadline = asyncio.get_running_loop().time() + timeout
        still = 0
        while asyncio.get_running_loop().time() < deadline:
            try:
                res = await self._klippy.make_request("GET", "/printer/objects/query?idle_timeout=state&motion_report=live_velocity")
                status = res.json()["result"]["status"]
                busy = status.get("idle_timeout", {}).get("state") == "Printing"
                moving = abs(float(status.get("motion_report", {}).get("live_velocity", 0.0))) > 0.01
                still = 0 if busy or moving else still + 1
                if still >= 2:
                    break
            except Exception as ex:
                logger.warning("Failed to query printer motion state: %s", ex)
                break
            await asyncio.sleep(0.5)
        await asyncio.sleep(0.5)  # let the camera settle

    async def _wait_head_at(self, x: float, y: float, timeout: int = 60, tolerance: float = 2.0) -> bool:
        """Wait until the head reaches the park position (live position, not the planned one)."""
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            try:
                res = await self._klippy.make_request("GET", "/printer/objects/query?motion_report=live_position")
                pos = res.json()["result"]["status"]["motion_report"]["live_position"]
                if abs(pos[0] - x) <= tolerance and abs(pos[1] - y) <= tolerance:
                    return True
            except Exception as ex:
                logger.warning("Failed to query head position: %s", ex)
                return False
            await asyncio.sleep(0.1)
        logger.warning("Head did not reach the final frame position %s,%s in %s s", x, y, timeout)
        return False

    async def _wait_park_or_stop(self, watch_task: asyncio.Task) -> None:
        """Wait until the head reaches final_frame_position or all moves are finished; explain in the log why it was missed."""
        motion_task = asyncio.get_running_loop().create_task(self._wait_motion_finished())
        try:
            await asyncio.wait({watch_task, motion_task}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            motion_task.cancel()
        if self._final_frame_taken:
            return
        try:
            res = await self._klippy.make_request("GET", "/printer/objects/query?motion_report=live_position")
            pos = res.json()["result"]["status"]["motion_report"]["live_position"]
            stopped_at = f"{pos[0]:.1f},{pos[1]:.1f}"
        except Exception as ex:
            logger.debug("Failed to query head position: %s", ex)
            stopped_at = "unknown"
        logger.warning(
            "The head did not reach final_frame_position %s,%s, it stopped at %s. The final frame is taken now, after the end-gcode",
            *self._final_frame_position,
            stopped_at,
        )

    async def _take_final_frame(self) -> None:
        try:
            await self._wait_motion_finished()
            await asyncio.get_running_loop().run_in_executor(self._executors_pool, self._camera.take_lapse_photo)
            logger.info("Final time-lapse frame taken")
        except Exception as ex:
            logger.warning("Failed to take the final time-lapse frame: %s", ex)

    def _stop_final_watch(self) -> None:
        if self._final_watch_task and not self._final_watch_task.done():
            self._final_watch_task.cancel()
        self._final_watch_task = None

    def watch_final_frame(self, progress: float) -> None:
        """With final_frame_position set: once the end-gcode is reached,
        watch the live head position and take the final frame the moment it reaches the park position."""
        if (
            self._enabled
            and self._final_frame
            and self._final_frame_position
            and self._running
            and not self._final_frame_taken
            and self._final_watch_task is None
            and progress >= self._klippy.end_gcode_progress
        ):
            self._final_watch_task = asyncio.get_running_loop().create_task(self._final_frame_watcher())

    async def _final_frame_watcher(self) -> None:
        if await self._wait_head_at(*self._final_frame_position, timeout=600):
            self.take_final_frame_now()

    def take_final_frame_now(self) -> None:
        """Final frame now: the head reached final_frame_position, or a macro sent RESPOND PREFIX=timelapse MSG=final_frame."""
        if not self._enabled or not (self._klippy.printing_filename or self._gcode_name):
            return
        self._final_frame_taken = True
        self._executors_pool.submit(self._camera.take_lapse_photo).add_done_callback(logging_callback)
        logger.info("Final time-lapse frame taken (park position or macro)")

    async def _send_lapse(self, final_frame: bool = False) -> None:
        if not self._enabled or not (self._klippy.printing_filename or self._gcode_name):
            logger.debug("lapse is inactive for enabled %s or file undefined", self.enabled)
            return

        # Take the names now: end-gcode may clear the file name (SDCARD_RESET_FILE) while we wait for the final frame.
        lapse_filename = self._camera.freeze_lapse_name() or self._klippy.printing_filename_with_time
        gcode_name = self._klippy.printing_filename or self._gcode_name

        if final_frame and self._final_frame:
            if self._final_watch_task and not self._final_watch_task.done():
                # the head is still on its way to the park position, or it stops somewhere else
                await self._wait_park_or_stop(self._final_watch_task)
            self._stop_final_watch()
            if not self._final_frame_taken:
                await self._take_final_frame()

        info_mess: Message = await self._bot.send_message(
            chat_id=self._chat_id,
            text=f"Starting time-lapse assembly for {gcode_name}",
            disable_notification=self._silent_progress,
        )

        if self._executors_pool._work_queue.qsize() > 0:  # pylint: disable=protected-access
            await info_mess.edit_text(text="Waiting for the completion of tasks for photographing")

        await asyncio.sleep(5)
        while self._executors_pool._work_queue.qsize() > 0:  # pylint: disable=protected-access
            await asyncio.sleep(1)

        await self._bot.send_chat_action(chat_id=self._chat_id, action=ChatAction.RECORD_VIDEO)

        await self.upload_timelapse(lapse_filename, info_mess, gcode_name)
        info_mess = None  # type: ignore

    def send_timelapse(self, final_frame: bool = False) -> None:
        self._sched.add_job(
            self._send_lapse,
            kwargs={"final_frame": final_frame},
            misfire_grace_time=None,
            coalesce=False,
            max_instances=1,
            replace_existing=False,
        )

    def stop_all(self) -> None:
        self._remove_timelapse_timer()
        self._running = False
        self._paused = False
        self._last_height = 0.0
        self._camera.lapse_missed_frames = 0

    async def parse_timelapse_params(self, message: str) -> None:
        mass_parts = message.split(sep=" ")
        mass_parts.pop(0)
        response = ""
        for part in mass_parts:
            try:
                if part.startswith("enabled="):
                    self.enabled = bool(int(part.split(sep="=").pop()))
                    response += f"enabled={self.enabled} "
                elif part.startswith("manual_mode="):
                    self.manual_mode = bool(int(part.split(sep="=").pop()))
                    response += f"manual_mode={self.manual_mode} "
                elif part.startswith("height="):
                    self.height = float(part.split(sep="=").pop())
                    response += f"height={self.height} "
                elif part.startswith("time="):
                    self.interval = int(part.split(sep="=").pop())
                    response += f"time={self.interval} "
                elif part.startswith("target_fps="):
                    self.target_fps = int(part.split(sep="=").pop())
                    response += f"target_fps={self.target_fps} "
                elif part.startswith("last_frame_duration="):
                    self.last_frame_duration = int(part.split(sep="=").pop())
                    response += f"last_frame_duration={self.last_frame_duration} "
                elif part.startswith("min_lapse_duration="):
                    self.min_lapse_duration = int(part.split(sep="=").pop())
                    response += f"min_lapse_duration={self.min_lapse_duration} "
                elif part.startswith("max_lapse_duration="):
                    self.max_lapse_duration = int(part.split(sep="=").pop())
                    response += f"max_lapse_duration={self.max_lapse_duration} "
                elif part.startswith("after_lapse_gcode="):
                    self._after_lapse_gcode = part.split(sep="=").pop()
                    response += f"after_lapse_gcode={self._after_lapse_gcode} "
                elif part.startswith("send_finished_lapse="):
                    self._send_finished_lapse = bool(int(part.split(sep="=").pop()))
                    response += f"send_finished_lapse={self._send_finished_lapse} "
                elif part.startswith("after_photo_gcode="):
                    self._after_photo_gcode = part.split(sep="=").pop()
                    response += f"after_photo_gcode={self._after_photo_gcode} "
                else:
                    await self._klippy.execute_gcode_script(f'RESPOND PREFIX="Timelapse params error" MSG="unknown param `{part}`"')
            except Exception as ex:
                await self._klippy.execute_gcode_script(f'RESPOND PREFIX="Timelapse params error" MSG="Failed parsing `{part}`. {ex}"')
        if response:
            full_conf = (
                f"enabled={self.enabled} "
                f"manual_mode={self.manual_mode} "
                f"height={self.height} "
                f"time={self.interval} "
                f"target_fps={self.target_fps} "
                f"last_frame_duration={self.last_frame_duration} "
                f"min_lapse_duration={self.min_lapse_duration} "
                f"max_lapse_duration={self.max_lapse_duration} "
                f"after_lapse_gcode={self._after_lapse_gcode} "
                f"send_finished_lapse={self._send_finished_lapse} "
                f"after_photo_gcode={self._after_photo_gcode} "
            )
            await self._klippy.execute_gcode_script(f'RESPOND PREFIX="Timelapse params" MSG="Changed timelapse params: {response}"')
            await self._klippy.execute_gcode_script(f'RESPOND PREFIX="Timelapse params" MSG="Full timelapse config: {full_conf}"')
