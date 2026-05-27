import json
import shutil
import subprocess
import sys
import time
import zipfile
from collections import deque
from pathlib import Path
from typing import Callable, Optional

from .config import Settings
from .parsers import (
    ColmapFeatureParser,
    ColmapMatchParser,
    ColmapMapperParser,
    ColmapUndistortParser,
    FFmpegParser,
    GsplatParser,
    ParseResult,
    SplatTransformParser,
)

ProgressCallback = Callable[[str, float, Optional[dict]], None]


class PipelineError(Exception):
    pass


class PipelineRunner:
    def __init__(
        self,
        task_id: str,
        project_dir: Path,
        config: Settings,
        on_progress: Optional[ProgressCallback] = None,
    ) -> None:
        self.task_id = task_id
        self.project_dir = project_dir
        self.config = config
        self.on_progress = on_progress
        self.raw_dir = project_dir / "raw"
        self.frames_dir = project_dir / "frames"
        self.colmap_dir = project_dir / "colmap"
        self.output_dir = project_dir / "output"
        self.input_type: str = ""

    def _emit(self, stage: str, progress: float, detail: Optional[dict] = None) -> None:
        if self.on_progress:
            self.on_progress(stage, progress, detail)

    def _run_subprocess(
        self, cmd: list, parser: object, parse_method: str = "parse"
    ) -> int:
        creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        last_lines: deque[str] = deque(maxlen=20)

        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            creationflags=creationflags,
        )
        last_progress = 0.0
        try:
            for line in process.stdout:
                line = line.strip()
                if not line:
                    continue
                last_lines.append(line)
                fn = getattr(parser, parse_method)
                result: Optional[ParseResult] = fn(line)
                if result and result.progress is not None:
                    prog = max(last_progress, min(result.progress, 1.0))
                    last_progress = prog
                    self._emit("", prog, result.detail)
        except Exception as e:
            process.kill()
            raise PipelineError(f"Subprocess error: {e}") from e

        process.wait()
        if process.returncode != 0:
            context = "\n".join(last_lines)
            raise PipelineError(
                f"Command failed (exit {process.returncode}): {' '.join(cmd[:3])}\n"
                f"Last output:\n{context}"
            )
        return process.returncode

    def _find_video_file(self) -> Optional[Path]:
        for ext in ("*.mp4", "*.mov", "*.avi", "*.mkv", "*.MP4", "*.MOV", "*.webm"):
            files = list(self.raw_dir.glob(ext))
            if files:
                return files[0]
        return None

    def _find_images(self) -> list[Path]:
        exts = ("*.jpg", "*.jpeg", "*.png", "*.JPG", "*.JPEG", "*.PNG")
        result = []
        for ext in exts:
            result.extend(self.raw_dir.rglob(ext))
        return sorted(result)

    # ── Stage 1: Frame extraction ──────────────────────────────────

    def run_ffmpeg(self, video_path: Path) -> None:
        self._emit("extracting_frames", 0.0)
        self.frames_dir.mkdir(parents=True, exist_ok=True)

        # Probe duration first
        duration = self._probe_duration(video_path)

        parser = FFmpegParser()
        if duration > 0:
            parser.set_duration(duration, self.config.frame_fps)

        cmd = [
            self.config.ffmpeg_path,
            "-i", str(video_path),
            "-vf", f"fps={self.config.frame_fps}",
            "-qscale:v", "2",
            "-vsync", "vfr",
            str(self.frames_dir / "frame_%04d.jpg"),
            "-y",
        ]
        self._run_subprocess(cmd, parser)

        frame_count = len(list(self.frames_dir.glob("frame_*.jpg")))
        if frame_count == 0:
            raise PipelineError("FFmpeg extracted 0 frames from video")
        self._emit("extracting_frames", 1.0)

    def _probe_duration(self, video_path: Path) -> float:
        cmd = [
            self.config.ffprobe_path,
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ]
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            return float(result.stdout.strip())
        except Exception:
            return 0.0

    def prepare_frames(self) -> None:
        video = self._find_video_file()
        if video:
            self.input_type = "video"
            self.run_ffmpeg(video)
            return

        images = self._find_images()
        if images:
            self.input_type = "images"
            self.frames_dir.mkdir(parents=True, exist_ok=True)
            for i, img in enumerate(images):
                dst = self.frames_dir / f"frame_{i:04d}{img.suffix}"
                if not dst.exists():
                    shutil.copy2(img, dst)
            return

        raise PipelineError("No video or image files found in uploaded data")

    # ── Stage 2: COLMAP SfM ───────────────────────────────────────

    def run_colmap(self) -> None:
        self.colmap_dir.mkdir(parents=True, exist_ok=True)
        db_path = self.colmap_dir / "database.db"
        sparse_dir = self.colmap_dir / "sparse" / "0"
        sparse_dir.mkdir(parents=True, exist_ok=True)

        # 2a: Feature extraction
        self._emit("feature_extraction", 0.0)
        self._run_subprocess(
            [
                self.config.colmap_path, "feature_extractor",
                "--database_path", str(db_path),
                "--image_path", str(self.frames_dir),
                "--ImageReader.camera_model", "OPENCV",
                "--ImageReader.single_camera", "0",
                "--SiftExtraction.use_gpu", "1",
                "--SiftExtraction.gpu_index", str(self.config.gpu_index),
                "--SiftExtraction.max_num_features", "8192",
            ],
            ColmapFeatureParser(),
        )
        self._emit("feature_extraction", 1.0)

        # 2b: Matching
        self._emit("matching", 0.0)
        if self.input_type == "video":
            matcher = "sequential_matcher"
            match_args = [
                "--SequentialMatching.overlap", "10",
                "--SequentialMatching.loop_detection", "1",
            ]
        else:
            matcher = "exhaustive_matcher"
            match_args = []

        self._run_subprocess(
            [
                self.config.colmap_path, matcher,
                "--database_path", str(db_path),
                "--SiftMatching.use_gpu", "1",
                "--SiftMatching.gpu_index", str(self.config.gpu_index),
                *match_args,
            ],
            ColmapMatchParser(),
        )
        self._emit("matching", 1.0)

        # 2c: Sparse reconstruction (mapper)
        self._emit("mapping", 0.0)
        self._run_subprocess(
            [
                self.config.colmap_path, "mapper",
                "--database_path", str(db_path),
                "--image_path", str(self.frames_dir),
                "--output_path", str(self.colmap_dir),
                "--Mapper.ba_global_function_tolerance", "0.00001",
            ],
            ColmapMapperParser(),
        )

        # Verify sparse reconstruction succeeded
        if not (sparse_dir / "cameras.bin").exists():
            raise PipelineError(
                "COLMAP mapper failed: no sparse reconstruction produced. "
                "Check if images have enough overlap."
            )
        self._emit("mapping", 1.0)

        # 2d: Undistort images (required for gsplat)
        self._emit("undistorting", 0.0)
        undistort_dir = self.colmap_dir / "dense"
        undistort_dir.mkdir(parents=True, exist_ok=True)
        self._run_subprocess(
            [
                self.config.colmap_path, "image_undistorter",
                "--image_path", str(self.frames_dir),
                "--input_path", str(self.colmap_dir / "sparse" / "0"),
                "--output_path", str(undistort_dir),
                "--output_type", "COLMAP",
            ],
            ColmapUndistortParser(),
        )
        self._emit("undistorting", 1.0)

    # ── Stage 3: gsplat training ──────────────────────────────────

    def run_gsplat(self) -> None:
        self._emit("training", 0.0)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # gsplat expects data_dir with images/ and sparse/ subdirs
        # After undistort, COLMAP writes to dense/images and dense/sparse
        # We need to point gsplat at the right location
        data_dir = self._resolve_gsplat_data_dir()

        gsplat_script = self._find_gsplat_script()
        cmd = [
            sys.executable,
            str(gsplat_script),
            "default",
            "--data_dir", str(data_dir),
            "--result_dir", str(self.output_dir),
            "--max_steps", str(self.config.gsplat_max_steps),
        ]
        self._run_subprocess(cmd, GsplatParser())

        # Find the output .ply file
        ply_path = self._find_output_ply()
        if not ply_path:
            raise PipelineError("gsplat completed but no .ply output found")
        self._emit("training", 1.0)

    def _resolve_gsplat_data_dir(self) -> Path:
        """Determine the data directory gsplat should use.

        gsplat expects: data_dir/images/ and data_dir/sparse/0/
        After COLMAP undistort, output is in colmap/dense/ with
        dense/images/ and dense/sparse/.
        """
        dense_dir = self.colmap_dir / "dense"
        if (dense_dir / "images").is_dir():
            return dense_dir

        # Fallback: use colmap_dir directly (some setups)
        if (self.colmap_dir / "sparse" / "0").is_dir():
            return self.colmap_dir

        raise PipelineError("Cannot find COLMAP output directory for gsplat")

    def _find_gsplat_script(self) -> Path:
        if self.config.gsplat_script:
            p = Path(self.config.gsplat_script)
            if p.exists():
                return p

        # Try common locations
        candidates = [
            Path("/opt/gsplat/examples/simple_trainer.py"),
            Path.home() / "gsplat" / "examples" / "simple_trainer.py",
            Path("/app/gsplat/examples/simple_trainer.py"),
        ]
        for c in candidates:
            if c.exists():
                return c

        # Try finding via pip package
        try:
            import gsplat
            gsplat_dir = Path(gsplat.__file__).parent
            trainer = gsplat_dir.parent / "examples" / "simple_trainer.py"
            if trainer.exists():
                return trainer
        except ImportError:
            pass

        raise PipelineError(
            "gsplat simple_trainer.py not found. "
            "Set ONEKEYGS_GSPLAT_SCRIPT or install gsplat from source."
        )

    def _find_output_ply(self) -> Optional[Path]:
        """Find the .ply output from gsplat training."""
        # Check common output locations
        candidates = [
            self.output_dir / "point_cloud.ply",
            self.output_dir / "point_cloud" / "point_cloud.ply",
        ]
        for c in candidates:
            if c.exists():
                return c

        # Search recursively
        ply_files = list(self.output_dir.rglob("*.ply"))
        return ply_files[0] if ply_files else None

    # ── Stage 4: splat-transform compression ─────────────────────

    def run_splat_transform(self) -> None:
        self._emit("compressing", 0.0)

        ply_path = self._find_output_ply()
        if not ply_path:
            raise PipelineError("No .ply file found for compression")

        sog_path = self.output_dir / "scene.sog"

        # splat-transform: splat-transform input.ply output.sog
        self._run_subprocess(
            [self.config.splat_transform_path, str(ply_path), str(sog_path)],
            SplatTransformParser(),
        )

        if not sog_path.exists():
            raise PipelineError("splat-transform did not produce scene.sog")

        # Extract .sog (it's a ZIP) for progressive loading
        sog_extract_dir = self.output_dir / "scene"
        sog_extract_dir.mkdir(parents=True, exist_ok=True)
        try:
            with zipfile.ZipFile(sog_path, "r") as zf:
                zf.extractall(sog_extract_dir)
        except zipfile.BadZipFile:
            pass  # Some splat-transform versions output unbundled directly

        self._emit("compressing", 1.0)

    # ── Post-processing ───────────────────────────────────────────

    def generate_thumbnail(self) -> None:
        thumbnail = self.output_dir / "thumbnail.jpg"
        if thumbnail.exists():
            return

        # Try first frame from frames dir (before cleanup)
        if self.frames_dir.exists():
            candidates = sorted(self.frames_dir.glob("frame_0001.*"))
            if not candidates:
                candidates = sorted(self.frames_dir.glob("frame_*.*"))
            if candidates:
                shutil.copy2(candidates[0], thumbnail)
                return

        # Fallback: use raw dir
        images = self._find_images()
        if images:
            shutil.copy2(images[0], thumbnail)

    def cleanup(self) -> None:
        if self.config.cleanup_intermediate:
            if self.frames_dir.exists():
                shutil.rmtree(self.frames_dir, ignore_errors=True)
            # Keep colmap/sparse for potential reuse, remove dense
            dense = self.colmap_dir / "dense"
            if dense.exists():
                shutil.rmtree(dense, ignore_errors=True)

    # ── Main entry ────────────────────────────────────────────────

    def execute(self) -> None:
        if self.config.mock_pipeline:
            self._mock_execute()
            return

        self.prepare_frames()
        self.run_colmap()
        self.run_gsplat()
        self.run_splat_transform()
        self.generate_thumbnail()  # Must be BEFORE cleanup
        self.cleanup()

    def _mock_execute(self) -> None:
        stages = [
            ("extracting_frames", 20),
            ("feature_extraction", 15),
            ("matching", 10),
            ("mapping", 10),
            ("undistorting", 8),
            ("training", 30),
            ("compressing", 15),
        ]
        for stage, steps in stages:
            self._emit(stage, 0.0)
            for i in range(1, steps + 1):
                time.sleep(0.3)
                detail = None
                if stage == "training":
                    detail = {"step": i * 100, "total": steps * 100, "loss": 0.05 - i * 0.001}
                self._emit(stage, i / steps, detail)
            self._emit(stage, 1.0)

        self.output_dir.mkdir(parents=True, exist_ok=True)
        # Create a minimal mock .sog (ZIP with meta.json)
        import io
        sog_path = self.output_dir / "scene.sog"
        with zipfile.ZipFile(sog_path, "w") as zf:
            zf.writestr("meta.json", '{"version":2,"name":"mock","elements":[]}')
        with zipfile.ZipFile(sog_path, "r") as zf:
            zf.extractall(self.output_dir / "scene")
        (self.output_dir / "thumbnail.jpg").write_bytes(
            # 1x1 red JPEG
            bytes([
                0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46, 0x00, 0x01,
                0x01, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00, 0xFF, 0xDB, 0x00, 0x43,
                0x00, 0x08, 0x06, 0x06, 0x07, 0x06, 0x05, 0x08, 0x07, 0x07, 0x07, 0x09,
                0x09, 0x08, 0x0A, 0x0C, 0x14, 0x0D, 0x0C, 0x0B, 0x0B, 0x0C, 0x19, 0x12,
                0x13, 0x0F, 0x14, 0x1D, 0x1A, 0x1F, 0x1E, 0x1D, 0x1A, 0x1C, 0x1C, 0x20,
                0x24, 0x2E, 0x27, 0x20, 0x22, 0x2C, 0x23, 0x1C, 0x1C, 0x28, 0x37, 0x29,
                0x2C, 0x30, 0x31, 0x34, 0x34, 0x34, 0x1F, 0x27, 0x39, 0x3D, 0x38, 0x32,
                0x3C, 0x2E, 0x33, 0x34, 0x32, 0xFF, 0xC0, 0x00, 0x0B, 0x08, 0x00, 0x01,
                0x00, 0x01, 0x01, 0x01, 0x11, 0x00, 0xFF, 0xC4, 0x00, 0x1F, 0x00, 0x00,
                0x01, 0x05, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00,
                0x00, 0x00, 0x00, 0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08,
                0x09, 0x0A, 0x0B, 0xFF, 0xC4, 0x00, 0xB5, 0x10, 0x00, 0x02, 0x01, 0x03,
                0x03, 0x02, 0x04, 0x03, 0x05, 0x05, 0x04, 0x04, 0x00, 0x00, 0x01, 0x7D,
                0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06,
                0x13, 0x51, 0x61, 0x07, 0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xA1, 0x08,
                0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1, 0xF0, 0x24, 0x33, 0x62, 0x72,
                0x82, 0x09, 0x0A, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x25, 0x26, 0x27, 0x28,
                0x29, 0x2A, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3A, 0x43, 0x44, 0x45,
                0x46, 0x47, 0x48, 0x49, 0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59,
                0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69, 0x6A, 0x73, 0x74, 0x75,
                0x76, 0x77, 0x78, 0x79, 0x7A, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
                0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3,
                0xA4, 0xA5, 0xA6, 0xA7, 0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6,
                0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5, 0xC6, 0xC7, 0xC8, 0xC9,
                0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE1, 0xE2,
                0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA, 0xF1, 0xF2, 0xF3, 0xF4,
                0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA, 0xFF, 0xDA, 0x00, 0x08, 0x01, 0x01,
                0x00, 0x00, 0x3F, 0x00, 0x7B, 0x94, 0x11, 0x00, 0x00, 0x00, 0x00, 0x00,
                0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xFF, 0xD9,
            ])
        )
