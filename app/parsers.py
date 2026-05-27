import re
from dataclasses import dataclass
from typing import Optional


@dataclass
class ParseResult:
    progress: Optional[float] = None
    detail: Optional[dict] = None


_ffmpeg_frame_re = re.compile(r"frame=\s*(\d+)")
_ffmpeg_duration_re = re.compile(r"Duration:\s*(\d+):(\d+):(\d+)\.(\d+)")
_ffmpeg_speed_re = re.compile(r"speed=\s*([\d.]+)x")
_colmap_feature_re = re.compile(r"Processed file \[(\d+)/(\d+)\]")
_colmap_match_re = re.compile(r"(?:Matching|Matching block)\s+\[(\d+)/(\d+)\]")
_colmap_mapper_re = re.compile(r"Registering image \[(\d+)/(\d+)\]")
_colmap_undistort_re = re.compile(r"Undistorted image \[(\d+)/(\d+)\]")
_gsplat_step_re = re.compile(r"(?:Step|Iter)\s+(\d+)\s*/\s*(\d+).*?(?:Loss|loss)[=:]\s*([\d.]+)")


class FFmpegParser:
    def __init__(self) -> None:
        self.total_frames: Optional[int] = None
        self._fps: int = 2

    def set_duration(self, duration_sec: float, fps: int) -> None:
        self._fps = fps
        self.total_frames = int(duration_sec * fps)

    def parse(self, line: str) -> Optional[ParseResult]:
        m = _ffmpeg_duration_re.search(line)
        if m:
            h, mi, s, cs = int(m[1]), int(m[2]), int(m[3]), int(m[4])
            duration = h * 3600 + mi * 60 + s + cs / 100
            self.total_frames = int(duration * self._fps)
            return None

        m = _ffmpeg_frame_re.search(line)
        if m:
            frame = int(m[1])
            if self.total_frames and self.total_frames > 0:
                return ParseResult(progress=min(frame / self.total_frames, 1.0))
        return None


class ColmapFeatureParser:
    def parse(self, line: str) -> Optional[ParseResult]:
        m = _colmap_feature_re.search(line)
        if m:
            current, total = int(m[1]), int(m[2])
            return ParseResult(progress=current / total if total > 0 else None)
        return None


class ColmapMatchParser:
    def parse(self, line: str) -> Optional[ParseResult]:
        m = _colmap_match_re.search(line)
        if m:
            current, total = int(m[1]), int(m[2])
            return ParseResult(progress=current / total if total > 0 else None)
        return None


class ColmapMapperParser:
    def parse(self, line: str) -> Optional[ParseResult]:
        m = _colmap_mapper_re.search(line)
        if m:
            current, total = int(m[1]), int(m[2])
            return ParseResult(progress=current / total if total > 0 else None)
        return None


class ColmapUndistortParser:
    def parse(self, line: str) -> Optional[ParseResult]:
        m = _colmap_undistort_re.search(line)
        if m:
            current, total = int(m[1]), int(m[2])
            return ParseResult(progress=current / total if total > 0 else None)
        return None


class GsplatParser:
    def __init__(self) -> None:
        self._total: Optional[int] = None

    def parse(self, line: str) -> Optional[ParseResult]:
        m = _gsplat_step_re.search(line)
        if m:
            step, total, loss = int(m[1]), int(m[2]), float(m[3])
            self._total = total
            return ParseResult(
                progress=step / total if total > 0 else None,
                detail={"step": step, "total": total, "loss": loss},
            )
        return None


class SplatTransformParser:
    def __init__(self) -> None:
        self._last_line: str = ""

    def parse(self, line: str) -> Optional[ParseResult]:
        self._last_line = line
        if "%" in line:
            m = re.search(r"(\d+)%", line)
            if m:
                return ParseResult(progress=int(m[1]) / 100)
        if "writing" in line.lower() or "saving" in line.lower():
            return ParseResult(progress=0.9)
        if "done" in line.lower() or "complete" in line.lower():
            return ParseResult(progress=1.0)
        return None
