import asyncio
import contextlib
import functools
from functools import wraps
import glob
from io import BytesIO
import logging
import math
import os
import pathlib
from pathlib import Path
import pickle
import shutil
import subprocess
import threading
import time
from typing import List, Optional, Tuple

from datetime import datetime

from PIL import Image, ImageDraw, ImageFont, _webp  # type: ignore
from assets.ffmpegcv_custom import FFmpegReaderStreamRTCustomInit  # type: ignore
import ffmpegcv  # type: ignore
from ffmpegcv import FFmpegReader
from ffmpegcv.stream_info import get_info  # type: ignore
import httpx
from httpx import HTTPError
import numpy
from numpy import ndarray
from telegram import Message

from configuration import ConfigWrapper
from klippy import Klippy, PowerDevice

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None


logger = logging.getLogger(__name__)


@functools.lru_cache(maxsize=1)
def _ffmpeg_cfr_opts() -> List[str]:
    """Constant frame rate output. -fps_mode appeared in ffmpeg 5.1; older versions (Debian 11 ships 4.3) only know -vsync."""
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-h", "full"], capture_output=True, text=True, timeout=30, check=False).stdout
    except Exception:  # pylint: disable=W0703
        out = ""
    return ["-fps_mode", "cfr"] if "-fps_mode" in out else ["-vsync", "cfr"]


_STAMP_FONTS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf")


def add_timestamp(img: Image.Image) -> Image.Image:
    """Date and time of the shot in the bottom right corner (white text with a black outline)."""
    try:
        text = datetime.now().strftime("%d.%m.%Y %H:%M")
        size = max(12, min(img.height, img.width * 3 // 4) // 28)
        font = None
        for path in _STAMP_FONTS:
            try:
                font = ImageFont.truetype(path, size)
                break
            except OSError:
                continue
        if font is None:
            font = ImageFont.load_default(size=size)
        margin = size // 2
        stroke = max(1, size // 12)
        draw = ImageDraw.Draw(img)
        draw.text((img.width - margin, img.height - margin), text, font=font, anchor="rd", fill="white", stroke_width=stroke, stroke_fill="black")
    except Exception as ex:  # a missing stamp must never break the photo
        logger.warning("Failed to draw timestamp: %s", ex)
    return img


_INVERSE = {Image.Transpose.ROTATE_90: Image.Transpose.ROTATE_270, Image.Transpose.ROTATE_270: Image.Transpose.ROTATE_90}


def stamp_raw_frame(jpeg: bytes, flip_v: bool, flip_h: bool, rotate: "Optional[Image.Transpose]") -> bytes:
    """Put the date and time on a time-lapse frame that is stored as the camera sent it.

    The frame is rotated and flipped only when the video is built, so the stamp is drawn on a transparent layer of the
    final orientation, turned back into the camera orientation and laid over the frame: in the video it ends up in the
    bottom right corner, readable.
    """
    try:
        with Image.open(BytesIO(jpeg)) as src:
            img = src.convert("RGB")
        quarter = rotate in (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_270)
        final_size = (img.height, img.width) if quarter else img.size
        layer = add_timestamp(Image.new("RGBA", final_size, (0, 0, 0, 0)))
        if rotate:
            layer = layer.transpose(_INVERSE.get(rotate, rotate))
        if flip_h:
            layer = layer.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if flip_v:
            layer = layer.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        img.paste(layer, (0, 0), layer)
        out = BytesIO()
        img.save(out, format="JPEG", quality=92)
        return out.getvalue()
    except Exception as ex:  # pylint: disable=W0703
        logger.warning("Failed to stamp time-lapse frame: %s", ex)
        return jpeg


def cam_light_toggle(func):
    @wraps(func)
    def wrapper(self, *args, **kwargs):
        self.use_light()

        if self.light_timeout > 0 and self.light_device and not self.light_device.device_state and not self.light_lock.locked():
            self.light_timer_event.clear()
            self.light_lock.acquire()
            self.light_need_off = True
            self.light_device.switch_device_sync(True)
            time.sleep(self.light_timeout)
            self.light_timer_event.set()

        self.light_timer_event.wait()

        # Todo: maybe add try block?
        result = func(self, *args, **kwargs)

        self.free_light()

        def delayed_light_off():
            if self.light_requests == 0:
                if self.light_lock.locked():
                    self.light_lock.release()
                self.light_need_off = False
                self.light_device.switch_device_sync(False)
            else:
                logger.debug("light requests count: %s", self.light_requests)

        if self.light_need_off and self.light_requests == 0:
            threading.Timer(self.light_timeout, delayed_light_off).start()

        return result

    return wrapper


def os_nice(value: int):
    try:
        os.nice(value)  # type: ignore
    except Exception:
        pass


class Camera:

    def __init__(self, config: ConfigWrapper, klippy: Klippy, logging_handler: logging.Handler):
        self.enabled: bool = bool(config.camera.enabled and config.camera.host)
        self._host = int(config.camera.host) if str.isdigit(config.camera.host) else config.camera.host
        self._threads: int = config.camera.threads
        self._flip_vertically: bool = config.camera.flip_vertically
        self._flip_horizontally: bool = config.camera.flip_horizontally
        self._fourcc: str = config.camera.fourcc
        self._video_duration: int = config.camera.video_duration
        self._video_buffer_size: int = config.camera.video_buffer_size
        self._stream_fps: int = config.camera.stream_fps
        self._klippy: Klippy = klippy

        # Todo: refactor into timelapse class
        self._base_dir: str = config.timelapse.base_dir
        self._lapse_name: str = ""  # fixed for the whole print once the first frame is taken
        self._ready_dir: str = config.timelapse.ready_dir
        self._oversized_dir: str = config.timelapse.oversized_dir
        self._saved_keep_days: int = config.timelapse.saved_videos_keep_days
        self._saved_max_size_mb: int = config.timelapse.saved_videos_max_size
        self._cleanup: bool = config.timelapse.cleanup
        self._lapse_video_width: int = config.timelapse.video_width
        self._vaapi_device: str = "/dev/dri/renderD128"
        self._vaapi_ok: bool = config.timelapse.hardware_encoding == "auto" and os.access(self._vaapi_device, os.R_OK | os.W_OK)
        self._photo_timestamp: bool = config.camera.timestamp
        self._lapse_timestamp: bool = config.timelapse.timestamp

        self._target_fps: int = 15
        self._limit_fps: bool = False
        self._min_lapse_duration: int = 0
        self._max_lapse_duration: int = 0
        self._last_frame_duration: int = 5

        self._light_need_off: bool = False
        self._light_need_off_lock: threading.Lock = threading.Lock()

        self.light_timeout: int = config.camera.light_timeout
        self.light_device: PowerDevice = self._klippy.light_device
        self._camera_lock: threading.Lock = threading.Lock()
        self.light_lock = threading.Lock()
        self.light_timer_event: threading.Event = threading.Event()
        self.light_timer_event.set()

        self._picture_quality = config.camera.picture_quality
        self._img_extension: str
        if config.camera.picture_quality in ["low", "high"]:
            self._img_extension = "jpeg"
        else:
            self._img_extension = config.camera.picture_quality

        self._save_lapse_photos_as_images: bool = config.timelapse.save_lapse_photos_as_images
        self._raw_frame_extension: str = "npz"

        self._light_requests: int = 0
        self._light_request_lock: threading.Lock = threading.Lock()

        self._rotate_code: int
        if config.camera.rotate == "90_cw":
            self._rotate_code = 1
        elif config.camera.rotate == "90_ccw":
            self._rotate_code = 3
        elif config.camera.rotate == "180":
            self._rotate_code = 2
        else:
            self._rotate_code = -10

        self._lapse_missed_frames: int = 0

        if logging_handler:
            logger.addHandler(logging_handler)
        if config.bot_config.debug:
            logger.setLevel(logging.DEBUG)

        # fixme: check init with NO opencv in other cameras!
        # Fixme: deprecated! use T-API https://learnopencv.com/opencv-transparent-api/
        if cv2:
            if config.bot_config.debug:
                logger.debug(cv2.getBuildInformation())
                os.environ["OPENCV_VIDEOIO_DEBUG"] = "1"
            if cv2.ocl.haveOpenCL():
                logger.debug("OpenCL is available")
                cv2.ocl.setUseOpenCL(True)
                logger.debug("OpenCL in OpenCV is enabled: %s", cv2.ocl.useOpenCL())

            # self._cv2_params: List = config.camera.cv2_params
            self._cv2_params: List = []
            cv2.setNumThreads(self._threads)
            self.cam_cam = cv2.VideoCapture()
            self._set_cv2_params()

    @property
    def light_need_off(self) -> bool:
        with self._light_need_off_lock:
            return self._light_need_off

    @light_need_off.setter
    def light_need_off(self, new_value: bool):
        with self._light_need_off_lock:
            self._light_need_off = new_value

    @property
    def lapse_dir(self) -> str:
        return f"{self._base_dir}/{self._lapse_name or self._klippy.printing_filename_with_time}"

    def freeze_lapse_name(self) -> str:
        """Fix the frames folder of the current print.

        The name used to be recomputed for every frame from the file name and its start time in the Moonraker
        metadata. Both can change during a print: end-gcode with SDCARD_RESET_FILE clears the file name before the
        final frame, and right after the start the metadata may still hold the previous print's start time. Frames
        then ended up in different folders and the video was built from the last few only.
        """
        if self._lapse_name or not self._klippy.printing_filename:
            return self._lapse_name
        name = self._klippy.printing_filename_with_time
        folder = Path(self._base_dir) / name
        if folder.is_dir():
            # a folder left by an earlier print of the same file (stale start time in the metadata)
            started = time.time() - max(self._klippy.printing_duration, 0.0) - 900
            if any(item.stat().st_mtime < started for item in folder.iterdir()):
                name = f"{self._klippy.printing_filename}_{datetime.now():%Y-%m-%d_%H-%M}"
        self._lapse_name = name
        return name

    def reset_lapse_name(self) -> None:
        self._lapse_name = ""

    @property
    def light_requests(self) -> int:
        with self._light_request_lock:
            return self._light_requests

    def use_light(self) -> None:
        with self._light_request_lock:
            self._light_requests += 1

    def free_light(self) -> None:
        with self._light_request_lock:
            self._light_requests -= 1

    @property
    def target_fps(self) -> int:
        return self._target_fps

    @target_fps.setter
    def target_fps(self, new_value: int) -> None:
        self._target_fps = new_value

    @property
    def limit_fps(self) -> bool:
        return self._limit_fps

    @limit_fps.setter
    def limit_fps(self, new_value: bool) -> None:
        self._limit_fps = new_value

    @property
    def min_lapse_duration(self) -> int:
        return self._min_lapse_duration

    @min_lapse_duration.setter
    def min_lapse_duration(self, new_value: int):
        if new_value >= 0:
            self._min_lapse_duration = new_value

    @property
    def max_lapse_duration(self) -> int:
        return self._max_lapse_duration

    @max_lapse_duration.setter
    def max_lapse_duration(self, new_value: int) -> None:
        if new_value >= 0:
            self._max_lapse_duration = new_value

    @property
    def last_frame_duration(self) -> int:
        return self._last_frame_duration

    @last_frame_duration.setter
    def last_frame_duration(self, new_value: int) -> None:
        if new_value >= 0:
            self._last_frame_duration = new_value

    @property
    def lapse_missed_frames(self) -> int:
        return self._lapse_missed_frames

    @lapse_missed_frames.setter
    def lapse_missed_frames(self, new_value: int) -> None:
        self._lapse_missed_frames = new_value

    @staticmethod
    def _create_thumb(image) -> BytesIO:
        img = Image.fromarray(image[:, :, [2, 1, 0]])
        bio = BytesIO()
        bio.name = "thumbnail.jpeg"
        img.thumbnail((320, 320))
        img.save(bio, "JPEG", quality=100, optimize=True)
        bio.seek(0)
        img.close()
        img = None  # type: ignore
        del img
        return bio

    @staticmethod
    def _isfloat(value: str) -> bool:
        try:
            float(value)
            return True
        except ValueError:
            return False

    def _set_cv2_params(self):
        self.cam_cam.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        for prop_name, value in self._cv2_params:
            if prop_name.upper() == "CAP_PROP_FOURCC":
                try:
                    prop = getattr(cv2, prop_name.upper())
                    self.cam_cam.set(prop, cv2.VideoWriter_fourcc(*value))
                except AttributeError as err:
                    logger.error(err, err)
            else:
                if value.isnumeric():
                    val = int(value)
                elif self._isfloat(value):
                    val = float(value)
                else:
                    val = value
                try:
                    prop = getattr(cv2, prop_name.upper())
                    self.cam_cam.set(prop, val)
                except AttributeError as err:
                    logger.error(err, err)

    def _init_cam(self):
        self.cam_cam.open(self._host)
        self._set_cv2_params()
        cv2.setNumThreads(self._threads)

    @cam_light_toggle
    def _take_raw_frame(self, rgb: bool = True) -> ndarray:
        with self._camera_lock:
            st_time = time.time()
            self._init_cam()
            success, image = self.cam_cam.read()
            self.cam_cam.release()
            logger.debug("_take_raw_frame cam read execution time: %s millis", (time.time() - st_time) * 1000)

            if not success:
                logger.debug("failed to get camera frame for photo")
                if rgb:
                    img = Image.open("../imgs/nosignal.png")
                    image = numpy.array(img)
                    img.close()
                    del img
                else:
                    # image is None
                    return numpy.empty(0)
            else:
                if self._flip_vertically:
                    image = numpy.flipud(image)
                if self._flip_horizontally:
                    image = numpy.fliplr(image)
                if self._rotate_code > -10:
                    image = numpy.rot90(image, k=self._rotate_code, axes=(1, 0))

            ndaarr = image[:, :, [2, 1, 0]].copy() if rgb else image.copy()
            image = None
            success = None
            del image, success

        return ndaarr

    def take_photo(self, ndarr: ndarray = None) -> BytesIO:
        img = Image.fromarray(ndarr) if ndarr is not None else self._stamp(Image.fromarray(self._take_raw_frame()))

        os_nice(15)
        if img.mode != "RGB":
            logger.warning("img mode is %s", img.mode)
            img = img.convert("RGB")
        bio = BytesIO()
        bio.name = f"status.{self._img_extension}"
        if self._img_extension in ["jpg", "jpeg"] or self._picture_quality == "high":
            img.save(bio, "JPEG", quality=95, subsampling=0, optimize=True)
        elif self._picture_quality == "low":
            img.save(bio, "JPEG", quality=65, subsampling=0)
        # memory leaks!
        elif self._img_extension == "webp":
            # https://github.com/python-pillow/Pillow/issues/4364
            _webp.HAVE_WEBPANIM = False
            img.save(bio, "WebP", quality=0, lossless=True)
        elif self._img_extension == "png":
            img.save(bio, "PNG")
        bio.seek(0)

        img.close()
        os_nice(0)
        del img
        return bio

    @cam_light_toggle
    def take_video(self) -> Tuple[BytesIO, BytesIO, int, int]:
        def process_video_frame(frame_local):
            if self._flip_vertically:
                frame_local = numpy.flipud(frame_local)
            if self._flip_horizontally:
                frame_local = numpy.fliplr(frame_local)
            if self._rotate_code > -10:
                frame_local = numpy.rot90(frame_local, k=self._rotate_code, axes=(1, 0))
            return frame_local

        with self._camera_lock:
            os_nice(15)
            st_time = time.time()
            self._init_cam()
            success, frame = self.cam_cam.read()
            logger.debug("take_video cam read first frame execution time: %s millis", (time.time() - st_time) * 1000)

            if not success:
                logger.debug("failed to get camera frame for video")
                # Todo: get picture from imgs?

            frame = process_video_frame(frame)
            height, width, channels = frame.shape
            thumb_bio = self._create_thumb(frame)
            del frame, channels

            fps_cam = self.cam_cam.get(cv2.CAP_PROP_FPS) if self._stream_fps == 0 else self._stream_fps
            frame_time = 1.0 / fps_cam

            filepath = os.path.join("/tmp/", "video.mp4")
            frame_list = []

            t_end = time.time() + self._video_duration
            time_last_frame = time.time()
            while success and time.time() <= t_end:
                st_time = time.time()
                success, frame_loc = self.cam_cam.read()
                logger.debug("take_video cam read  frame execution time: %s millis", (time.time() - st_time) * 1000)
                if time.time() > time_last_frame + frame_time:
                    time_last_frame = time.time()
                    if success:
                        frame_list.append(pickle.dumps(frame_loc))
                del frame_loc

            self.cam_cam.release()

            res_fps = len(frame_list) / self._video_duration

            logger.debug("res fps - %s", res_fps)

            out = ffmpegcv.VideoWriter(
                filepath,
                codec=self._fourcc,
                fps=res_fps,
            )

            for el in frame_list:
                loc_loc = pickle.loads(el)
                out.write(process_video_frame(loc_loc))
                del loc_loc

            out.release()
            del out
            os_nice(0)

            frame_list.clear()
            del frame_list

        video_bio = BytesIO()
        video_bio.name = "video.mp4"
        with open(filepath, "rb") as video_file:
            video_bio.write(video_file.read())
        os.remove(filepath)
        video_bio.seek(0)
        return video_bio, thumb_bio, width, height

    def take_lapse_photo(self, gcode: str = "") -> None:
        logger.debug("Take_lapse_photo called with gcode `%s`", gcode)
        # Todo: check for space available?
        self.freeze_lapse_name()
        Path(self.lapse_dir).mkdir(parents=True, exist_ok=True)
        # never add self in params there!
        raw_frame = self._take_raw_frame(rgb=False)

        if gcode:
            try:
                self._klippy.execute_gcode_script_sync(gcode.strip())
            except Exception as ex:
                logger.error(ex)

        if raw_frame.size == 0:
            self._lapse_missed_frames += 1
            return

        os_nice(15)

        numpy.savez_compressed(f"{self.lapse_dir}/{time.time()}", raw=raw_frame)

        raw_frame_rgb = raw_frame[:, :, [2, 1, 0]].copy()
        raw_frame = None
        os_nice(0)

        # never add self in params there!
        if self._save_lapse_photos_as_images:
            with self.take_photo(raw_frame_rgb) as photo:
                # Fixme: jpeg_low is bad file extension!
                filename = f"{self.lapse_dir}/{time.time()}.{self._img_extension}"
                with open(filename, "wb") as outfile:
                    outfile.write(photo.getvalue())
                photo.close()

        raw_frame_rgb = None
        del raw_frame, raw_frame_rgb

    async def create_timelapse(self, printing_filename: str, gcode_name: str, info_mess: Message) -> Tuple[bytes, bytes, int, int, str, str]:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, functools.partial(self._create_timelapse, printing_filename, gcode_name, info_mess, loop))

    def _calculate_fps(self, frames_count: int) -> int:
        actual_duration = frames_count / self._target_fps

        # Todo: check _max_lapse_duration > _min_lapse_duration
        if (
            (self._min_lapse_duration == 0 and self._max_lapse_duration == 0)
            or (self._min_lapse_duration <= actual_duration <= self._max_lapse_duration and self._max_lapse_duration > 0)
            or (actual_duration > self._min_lapse_duration and self._max_lapse_duration == 0)
        ):
            return self._target_fps
        elif actual_duration < self._min_lapse_duration and self._min_lapse_duration > 0:
            fps = math.ceil(frames_count / self._min_lapse_duration)
            return fps if fps >= 1 else 1
        elif actual_duration > self._max_lapse_duration > 0:
            return math.ceil(frames_count / self._max_lapse_duration)
        else:
            logger.error("Unknown fps calculation state for durations min:%s and max:%s and actual:%s", self._min_lapse_duration, self._max_lapse_duration, actual_duration)
            return self._target_fps

    def _get_frame(self, path: str):
        return numpy.load(path, allow_pickle=True)["raw"]

    def _create_timelapse(self, printing_filename: str, gcode_name: str, info_mess: Message, loop) -> Tuple[bytes, bytes, int, int, str, str]:
        if not printing_filename:
            raise ValueError("Gcode file name is empty")

        while self.light_need_off:
            time.sleep(1)

        os_nice(15)

        lapse_dir = f"{self._base_dir}/{printing_filename}"

        lock_file = Path(f"{lapse_dir}/lapse.lock")
        if not lock_file.is_file():
            lock_file.touch()

        raw_frames = glob.glob(f"{glob.escape(lapse_dir)}/*.{self._raw_frame_extension}")
        photo_count = len(raw_frames)
        if photo_count == 0:
            raise ValueError(f"Empty photos list for {printing_filename} in lapse path {lapse_dir}")

        raw_frames.sort(key=os.path.getmtime)

        asyncio.run_coroutine_threadsafe(info_mess.edit_text(text="Creating thumbnail"), loop).result()
        last_frame = raw_frames[-1]
        img = self._get_frame(last_frame)

        height, width, layers = img.shape
        thumb_bio = self._create_thumb(img)

        video_filename = Path(printing_filename).name
        video_filepath = f"{lapse_dir}/{video_filename}.mp4"
        if Path(video_filepath).is_file():
            os.remove(video_filepath)

        lapse_fps = self._calculate_fps(photo_count)
        odd_frames = 1
        if self._limit_fps and lapse_fps > self._target_fps:
            odd_frames = math.ceil(lapse_fps / self._target_fps)
            lapse_fps = self._target_fps

        if self._raw_frame_extension in ("jpeg", "jpg"):
            frames_used = raw_frames[::odd_frames] if self._limit_fps and odd_frames > 1 else raw_frames
            asyncio.run_coroutine_threadsafe(info_mess.edit_text(text=f"Encoding {len(frames_used)} frames"), loop).result()
            with self._camera_lock:
                self._encode_jpegs_ffmpeg(frames_used, video_filepath, lapse_fps, info_mess, loop)
        else:
            with self._camera_lock:
                out = ffmpegcv.VideoWriter(
                    video_filepath,
                    codec=self._fourcc,
                    fps=lapse_fps,
                )

                asyncio.run_coroutine_threadsafe(info_mess.edit_text(text="Images recoding"), loop).result()
                last_update_time = time.time()
                frames_skipped = 0
                frames_recorded = 0
                for fnum, filename in enumerate(raw_frames):
                    if time.time() >= last_update_time + 10:
                        if self._limit_fps:
                            asyncio.run_coroutine_threadsafe(info_mess.edit_text(text=f"Images processed: {fnum}/{photo_count}, recorded: {frames_recorded}, skipped: {frames_skipped}"), loop).result()
                        else:
                            asyncio.run_coroutine_threadsafe(info_mess.edit_text(text=f"Images recoded {fnum}/{photo_count}"), loop).result()
                        last_update_time = time.time()

                    if not self._limit_fps or fnum % odd_frames == 0:
                        out.write(self._get_frame(filename))
                        frames_recorded += 1
                    else:
                        frames_skipped += 1

                if self._last_frame_duration > 0:
                    asyncio.run_coroutine_threadsafe(info_mess.edit_text(text=f"Repeating last image for {self._last_frame_duration} seconds"), loop).result()
                    for _ in range(lapse_fps * self._last_frame_duration):
                        out.write(img)

                if self._limit_fps:
                    asyncio.run_coroutine_threadsafe(info_mess.edit_text(text=f"Images recorded: {frames_recorded}, skipped: {frames_skipped}"), loop).result()

                out.release()
                out = None
                del out

        img = None  # type: ignore
        del raw_frames, img, layers, last_frame

        # Todo: some error handling?

        video_bytes: bytes = b""

        with open(video_filepath, "rb") as fh:
            video_bytes = fh.read()
        if self._ready_dir and not os.path.isdir(self._ready_dir):
            logger.warning("copy_finished_timelapse_dir %s does not exist, the time-lapse is not copied", self._ready_dir)
        if self._ready_dir and os.path.isdir(self._ready_dir):
            asyncio.run_coroutine_threadsafe(info_mess.edit_text(text="Copy lapse to target ditectory"), loop).result()
            target_video_file = f"{self._ready_dir}/{printing_filename}.mp4"
            Path(target_video_file).parent.mkdir(parents=True, exist_ok=True)
            with open(target_video_file, "wb") as cpf:
                cpf.write(video_bytes)

        os.remove(f"{lapse_dir}/lapse.lock")

        os_nice(0)

        res_thumb_bytes = thumb_bio.getvalue()

        thumb_bio.close()
        thumb_bio = None  # type: ignore
        del thumb_bio

        return video_bytes, res_thumb_bytes, width, height, video_filepath, gcode_name

    def _stamp(self, img: Image.Image) -> Image.Image:
        return add_timestamp(img) if self._photo_timestamp else img

    def _orientation_filters(self) -> List[str]:
        vf = []
        if self._flip_vertically:
            vf.append("vflip")
        if self._flip_horizontally:
            vf.append("hflip")
        rotate = getattr(self, "_rotate_code_mjpeg", None)
        if rotate == Image.Transpose.ROTATE_270:
            vf.append("transpose=1")
        elif rotate == Image.Transpose.ROTATE_90:
            vf.append("transpose=2")
        elif rotate == Image.Transpose.ROTATE_180:
            vf.append("hflip,vflip")
        return vf

    def _encoder_variants(self) -> List[Tuple[str, List[str], List[str]]]:
        """(name, input options, output options) from the fastest to the most compatible."""
        width = self._lapse_video_width
        orient = self._orientation_filters()
        cpu_scale = [f"scale='min(iw,{width})':-2"] if width > 0 else []
        variants: List[Tuple[str, List[str], List[str]]] = []
        if self._vaapi_ok and self._fourcc != "mpeg4":
            hw_enc = ["-c:v", "h264_vaapi", "-qp", "24"]
            if not orient:
                # JPEG decode, scaling and H.264 encode all on the GPU
                scale = f"scale_vaapi=w='min(iw,{width})':h=-2:format=nv12" if width > 0 else "scale_vaapi=format=nv12"
                variants.append(("vaapi", ["-hwaccel", "vaapi", "-hwaccel_device", self._vaapi_device, "-hwaccel_output_format", "vaapi"], ["-vf", scale, *hw_enc]))
            # decode/rotate/scale on the CPU, encode on the GPU
            variants.append(
                ("vaapi-encode", ["-init_hw_device", f"vaapi=va:{self._vaapi_device}", "-filter_hw_device", "va"], ["-vf", ",".join(orient + cpu_scale + ["format=nv12", "hwupload"]), *hw_enc])
            )
        cpu_codec = ["-c:v", "mpeg4", "-q:v", "4"] if self._fourcc == "mpeg4" else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"]
        variants.append(("cpu", [], ["-vf", ",".join(orient + cpu_scale + ["format=yuv420p"]), *cpu_codec]))
        return variants

    def _encode_jpegs_ffmpeg(self, frames: List[str], video_filepath: str, fps: int, info_mess: Message, loop) -> None:
        """Build the time-lapse with ffmpeg directly from the JPEG files (GPU via VA-API when available, otherwise CPU)."""

        def esc(path: str) -> str:
            return path.replace("'", "'\\''")

        list_path = f"{Path(video_filepath).parent}/frames.txt"
        step = 1.0 / fps
        with open(list_path, "w", encoding="utf-8") as fh:
            for frame in frames:
                fh.write(f"file '{esc(frame)}'\nduration {step:.6f}\n")
            if self._last_frame_duration > 0:
                fh.write(f"file '{esc(frames[-1])}'\nduration {self._last_frame_duration}\n")
            # the concat demuxer ignores the duration of the very last entry
            fh.write(f"file '{esc(frames[-1])}'\n")

        total = len(frames) + fps * self._last_frame_duration
        errors = []
        try:
            for name, in_opts, out_opts in self._encoder_variants():
                cmd = [
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                    *in_opts, "-f", "concat", "-safe", "0", "-i", list_path,
                    *out_opts, *_ffmpeg_cfr_opts(), "-r", str(fps),
                    "-movflags", "+faststart", "-progress", "pipe:1", video_filepath,
                ]
                st_time = time.time()
                last_update = st_time
                with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
                    for line in proc.stdout:  # type: ignore
                        if line.startswith("frame=") and time.time() >= last_update + 10:
                            last_update = time.time()
                            with contextlib.suppress(Exception):
                                asyncio.run_coroutine_threadsafe(info_mess.edit_text(text=f"Encoding frames {line.strip()[6:]}/{total}"), loop).result()
                    err = proc.stderr.read()  # type: ignore
                    ok = proc.wait() == 0
                if ok and os.path.isfile(video_filepath) and os.path.getsize(video_filepath) > 1024:
                    logger.info("Time-lapse encoded with %s in %.1f s", name, time.time() - st_time)
                    return
                errors.append(f"{name}: {err.strip()[-300:]}")
                logger.warning("Time-lapse encoder %s failed, trying the next one: %s", name, err.strip()[-300:])
                if name.startswith("vaapi"):
                    if name == "vaapi-encode":
                        self._vaapi_ok = False  # GPU not usable, do not try it again until restart
            raise RuntimeError("ffmpeg failed: " + " | ".join(errors))
        finally:
            with contextlib.suppress(OSError):
                os.remove(list_path)

    def _fit_video_to_size(self, video_path: str, max_bytes: int, info_mess: Message, loop) -> bytes:
        """Re-encode a time-lapse with a bitrate that fits the Telegram upload limit."""
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width", "-select_streams", "v:0", "-of", "default=nw=1", video_path],
            capture_output=True, text=True, check=True,
        ).stdout
        info = dict(line.split("=", 1) for line in probe.splitlines() if "=" in line)
        duration = float(info.get("duration", 0) or 0)
        width = int(info.get("width", 0) or 0)
        if duration <= 0:
            raise ValueError("Can't read time-lapse duration")
        tmp_path = f"{video_path}.fit.mp4"
        factor = 0.9
        for _ in range(3):
            bitrate = int(max_bytes * 8 * factor / duration)  # bits per second, audio-free video
            # at low bitrates a smaller picture looks better than a blocky big one
            scale_to = 1280 if bitrate < 1_500_000 and width > 1280 else 0
            asyncio.run_coroutine_threadsafe(info_mess.edit_text(text=f"Time-lapse is bigger than {max_bytes // (1024 * 1024)} MB, re-encoding at {bitrate // 1000} kbit/s"), loop).result()
            variants = []
            if self._vaapi_ok:
                scale = f"scale_vaapi=w={scale_to}:h=-2:format=nv12" if scale_to else "scale_vaapi=format=nv12"
                variants.append(["-hwaccel", "vaapi", "-hwaccel_device", self._vaapi_device, "-hwaccel_output_format", "vaapi", "-i", video_path,
                                 "-vf", scale, "-c:v", "h264_vaapi", "-rc_mode", "VBR", "-b:v", str(bitrate), "-maxrate", str(bitrate)])
            cpu_vf = (f"scale={scale_to}:-2," if scale_to else "") + "format=yuv420p"
            variants.append(["-i", video_path, "-vf", cpu_vf, "-c:v", "libx264", "-preset", "veryfast",
                             "-b:v", str(bitrate), "-maxrate", str(bitrate), "-bufsize", str(bitrate * 2)])
            for opts in variants:
                res = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *opts, "-an", "-movflags", "+faststart", tmp_path], capture_output=True, text=True, check=False)
                if res.returncode == 0 and os.path.isfile(tmp_path) and os.path.getsize(tmp_path) > 1024:
                    break
                logger.warning("Re-encoding to fit the size limit failed: %s", res.stderr.strip()[-300:])
            else:
                raise RuntimeError("Can't re-encode time-lapse to fit the size limit")
            size = os.path.getsize(tmp_path)
            logger.info("Time-lapse re-encoded at %s bit/s: %s bytes (limit %s)", bitrate, size, max_bytes)
            if size <= max_bytes:
                os.replace(tmp_path, video_path)
                with open(video_path, "rb") as fh:
                    return fh.read()
            factor *= 0.8
        with contextlib.suppress(OSError):
            os.remove(tmp_path)
        raise RuntimeError("Time-lapse is still too big after re-encoding")

    async def fit_video_to_size(self, video_path: str, max_bytes: int, info_mess: Message) -> bytes:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, functools.partial(self._fit_video_to_size, video_path, max_bytes, info_mess, loop))

    @property
    def copies_to_ready_dir(self) -> bool:
        return bool(self._ready_dir) and os.path.isdir(self._ready_dir)

    def finish_lapse(self, lapse_filename: str, keep_video: bool = False) -> None:
        """Remove frames (and the video unless it must be kept) after a time-lapse was built, sent or failed."""
        if not self._cleanup:
            return
        lapse_dir = Path(self._base_dir) / lapse_filename
        if not lapse_dir.is_dir():
            return
        for item in lapse_dir.iterdir():
            if keep_video and item.suffix == ".mp4":
                continue
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            lapse_dir.rmdir()

    def prune_saved_videos(self) -> None:
        """Delete old videos in copy_finished_timelapse_dir and save_oversized_dir.

        saved_videos_keep_days removes videos older than that many days, saved_videos_max_size (MB) removes the oldest
        ones until the folder fits. The newest video is always kept. Only .mp4 files are touched.
        """
        if self._saved_keep_days <= 0 and self._saved_max_size_mb <= 0:
            return
        folders = {Path(d).expanduser().resolve() for d in (self._ready_dir, self._oversized_dir) if d}
        now = time.time()
        for folder in folders:
            if not folder.is_dir():
                continue
            try:
                videos = sorted((p for p in folder.rglob("*.mp4") if p.is_file()), key=lambda p: p.stat().st_mtime)
            except OSError as ex:
                logger.warning("Can't list saved videos in %s: %s", folder, ex)
                continue
            keep_newest = videos[-1:] if videos else []
            doomed = []
            if self._saved_keep_days > 0:
                doomed += [p for p in videos if now - p.stat().st_mtime > self._saved_keep_days * 86400]
            if self._saved_max_size_mb > 0:
                rest = [p for p in videos if p not in doomed]
                total = sum(p.stat().st_size for p in rest)
                for video in rest:
                    if total <= self._saved_max_size_mb * 1024 * 1024:
                        break
                    doomed.append(video)
                    total -= video.stat().st_size
            for video in doomed:
                if video in keep_newest:
                    continue
                logger.info("Removing old saved time-lapse %s", video)
                with contextlib.suppress(OSError):
                    video.unlink()

    def purge_stale_lapses(self, max_age_hours: int = 24) -> None:
        """Remove leftovers of time-lapses untouched for a day (crashes, errors, power loss)."""
        base = Path(self._base_dir)
        if not self._cleanup or not base.is_dir():
            return
        now = time.time()
        for lapse_dir in base.iterdir():
            if not lapse_dir.is_dir():
                continue
            try:
                newest = max([f.stat().st_mtime for f in lapse_dir.iterdir()] + [lapse_dir.stat().st_mtime])
            except OSError:
                continue
            if now - newest > max_age_hours * 3600:
                logger.info("Removing stale time-lapse dir %s", lapse_dir)
                shutil.rmtree(lapse_dir, ignore_errors=True)

    def cleanup(self, lapse_filename: str, force: bool = False) -> None:
        lapse_dir = f"{self._base_dir}/{lapse_filename}"
        if self._cleanup or force:
            for filename in glob.glob(f"{glob.escape(lapse_dir)}/*.{self._img_extension}"):
                os.remove(filename)
            for filename in glob.glob(f"{glob.escape(lapse_dir)}/*.{self._raw_frame_extension}"):
                os.remove(filename)
            for filename in glob.glob(f"{glob.escape(lapse_dir)}/*"):
                os.remove(filename)
            Path(lapse_dir).rmdir()

    def clean(self) -> None:
        if self._cleanup and self._klippy.printing_filename and os.path.isdir(self.lapse_dir):
            for filename in glob.glob(f"{glob.escape(self.lapse_dir)}/*"):
                os.remove(filename)
            with contextlib.suppress(OSError):
                os.rmdir(self.lapse_dir)

    # Todo: check if lapse was in subfolder ( alike gcode folders)
    # Todo: refactor into timelapse class
    # Todo: check for 64 symbols length in lapse names
    def detect_unfinished_lapses(self) -> List[str]:
        # Todo: detect unstarted timelapse builds? folder with pics and no mp4 files
        return list(
            map(
                lambda el: pathlib.PurePath(el).parent.name,
                glob.glob(f"{self._base_dir}/*/*.lock"),
            )
        )

    def cleanup_unfinished_lapses(self):
        for lapse_name in self.detect_unfinished_lapses():
            self.cleanup(lapse_name, force=True)


class FFmpegCamera(Camera):

    def __init__(self, config: ConfigWrapper, klippy: Klippy, logging_handler: logging.Handler):
        super().__init__(config, klippy, logging_handler)

        self._cam_timeout: int = 5
        self.videoinfo = get_info(self._host, self._cam_timeout)
        self.cam_cam: FFmpegReader

    def _init_cam(self):
        self.cam_cam = FFmpegReaderStreamRTCustomInit(self._host, timeout=self._cam_timeout, videoinfo=self.videoinfo)


class MjpegCamera(Camera):
    def __init__(self, config: ConfigWrapper, klippy: Klippy, logging_handler: logging.Handler):
        super().__init__(config, klippy, logging_handler)
        self._img_extension = "jpeg"
        self._raw_frame_extension: str = "jpeg"
        self._host = config.camera.host
        self._host_snapshot = config.camera.host_snapshot if config.camera.host_snapshot else self._host.replace("stream", "snapshot")

        self._rotate_code_mjpeg: Image.Transpose
        if config.camera.rotate == "90_cw":
            self._rotate_code_mjpeg = Image.Transpose.ROTATE_270
        elif config.camera.rotate == "90_ccw":
            self._rotate_code_mjpeg = Image.Transpose.ROTATE_90
        elif config.camera.rotate == "180":
            self._rotate_code_mjpeg = Image.Transpose.ROTATE_180
        else:
            self._rotate_code_mjpeg = None  # type: ignore

    def _rotate_img(self, img: Image.Image) -> Image.Image:
        if self._flip_vertically or self._flip_horizontally or self._rotate_code_mjpeg:
            if self._flip_vertically:
                img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            if self._flip_horizontally:
                img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            if self._rotate_code_mjpeg:
                img = img.transpose(self._rotate_code_mjpeg)
        return img

    @cam_light_toggle
    def take_photo(self, ndarr: ndarray = None, force_rotate: bool = True) -> BytesIO:
        bio = BytesIO()
        os_nice(15)
        try:
            # Todo: speedup coonections?
            response = httpx.get(f"{self._host_snapshot}", timeout=5, verify=False)

            os_nice(15)
            if response.is_success and response.headers["Content-Type"] == "image/jpeg":

                if force_rotate:
                    img = self._stamp(self._rotate_img(Image.open(BytesIO(response.content)).convert("RGB")))
                    img.save(bio, format="JPEG", quality=90)
                    img.close()
                    del img
                else:
                    bio.write(response.content)
            else:
                response.raise_for_status()
        except HTTPError as err:
            logger.error("Streamer snapshot get failed\n%s", err)
            if force_rotate:
                with Image.open("../imgs/nosignal.png").convert("RGB") as img:
                    img.save(bio, format="JPEG")

        os_nice(0)
        bio.seek(0)
        return bio

    def take_lapse_photo(self, gcode: str = "") -> None:
        logger.debug("Take_lapse_photo called with gcode `%s`", gcode)
        # Todo: check for space available?
        self.freeze_lapse_name()
        Path(self.lapse_dir).mkdir(parents=True, exist_ok=True)
        with self.take_photo(force_rotate=False) as photo:
            if gcode:
                try:
                    self._klippy.execute_gcode_script_sync(gcode.strip())
                except Exception as ex:
                    logger.error(ex)

            if photo.getbuffer().nbytes > 0:
                filename = f"{self.lapse_dir}/{time.time()}.{self._img_extension}"
                data = photo.getvalue()
                if self._lapse_timestamp:
                    data = stamp_raw_frame(data, self._flip_vertically, self._flip_horizontally, getattr(self, "_rotate_code_mjpeg", None))
                with open(filename, "wb") as outfile:
                    outfile.write(data)
            else:
                self._lapse_missed_frames += 1

    def _image_to_frame(self, image_bio: BytesIO):
        image_bio.seek(0)
        img = self._rotate_img(Image.open(image_bio))
        res = numpy.array(img)
        img.close()
        del img
        return res[:, :, [2, 1, 0]].copy()

    # Todo: apply frames rotation during ffmpeg call!
    def _get_frame(self, path: str):
        with open(path, "rb") as image_file:
            buff = BytesIO(image_file.read())
            res = self._image_to_frame(buff)
            buff.close()
            return res

    @cam_light_toggle
    def take_video(self) -> Tuple[BytesIO, BytesIO, int, int]:

        with self._camera_lock:
            os_nice(15)
            frame = self._image_to_frame(self.take_photo(force_rotate=False))
            height, width, channels = frame.shape
            thumb_bio = self._create_thumb(frame)
            del frame, channels

            # Todo: maybe there is another way to get fps from a streamer
            fps_cam = 15 if self._stream_fps == 0 else self._stream_fps
            frame_time = 1.0 / fps_cam

            filepath = os.path.join("/tmp/", "video.mp4")
            frame_list = []

            t_end = time.time() + self._video_duration
            time_last_frame = time.time()
            while time.time() <= t_end:
                st_time = time.time()
                frame_loc = self.take_photo(force_rotate=False)
                logger.debug("take_video cam read  frame execution time: %s millis", (time.time() - st_time) * 1000)
                if time.time() > time_last_frame + frame_time:
                    time_last_frame = time.time()
                    if frame_loc.getbuffer().nbytes > 0:
                        frame_list.append(pickle.dumps(frame_loc))
                del frame_loc

            res_fps = len(frame_list) / self._video_duration

            logger.debug("res fps - %s", res_fps)

            out = ffmpegcv.VideoWriter(
                filepath,
                codec=self._fourcc,
                fps=res_fps,
            )

            for el in frame_list:
                loc_loc = pickle.loads(el)
                out.write(self._image_to_frame(loc_loc))
                del loc_loc

            out.release()
            del out
            os_nice(0)

            frame_list.clear()
            del frame_list

        video_bio = BytesIO()
        video_bio.name = "video.mp4"
        with open(filepath, "rb") as video_file:
            video_bio.write(video_file.read())
        os.remove(filepath)
        video_bio.seek(0)
        return video_bio, thumb_bio, width, height
