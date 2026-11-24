"""Image quality assessment and blur detection."""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple, Union
import numpy as np
from PIL import Image

try:
    import cv2
except ImportError:
    cv2 = None


@dataclass
class ImageQualityAssessment:
    """Quality metrics for uploaded screenshots or invoices."""
    is_low_quality: bool
    blur_score: float
    width: int
    height: int
    megapixels: float
    rejection_reason: Optional[str] = None
    clarification_message: Optional[str] = None


class ImageQualityInspector:
    """Inspects uploaded images for blurriness, resolution, and legibility."""

    MIN_WIDTH = 150
    MIN_HEIGHT = 150
    DEFAULT_BLUR_THRESHOLD = 50.0  # Laplacian variance threshold

    @classmethod
    def assess_image(
        cls,
        image_path: Union[str, Path],
        blur_threshold: Optional[float] = None,
    ) -> ImageQualityAssessment:
        """Evaluate image sharpness and resolution."""
        path = Path(image_path)
        threshold = blur_threshold if blur_threshold is not None else cls.DEFAULT_BLUR_THRESHOLD

        if not path.exists():
            return ImageQualityAssessment(
                is_low_quality=True,
                blur_score=0.0,
                width=0,
                height=0,
                megapixels=0.0,
                rejection_reason="FILE_NOT_FOUND",
                clarification_message="Image file was not found. Please upload a valid image.",
            )

        try:
            with Image.open(path) as pil_img:
                width, height = pil_img.size
                mp = round((width * height) / 1_000_000, 3)

                # Check minimum resolution
                if width < cls.MIN_WIDTH or height < cls.MIN_HEIGHT:
                    return ImageQualityAssessment(
                        is_low_quality=True,
                        blur_score=0.0,
                        width=width,
                        height=height,
                        megapixels=mp,
                        rejection_reason="RESOLUTION_TOO_LOW",
                        clarification_message=f"Image resolution ({width}x{height}) is too small to read clearly. Please upload a higher-resolution file.",
                    )

                # Convert to grayscale numpy array for sharpness assessment
                gray_img = pil_img.convert("L")
                np_img = np.array(gray_img)

        except Exception as exc:
            return ImageQualityAssessment(
                is_low_quality=True,
                blur_score=0.0,
                width=0,
                height=0,
                megapixels=0.0,
                rejection_reason=f"INVALID_IMAGE: {str(exc)}",
                clarification_message="The uploaded file is not a valid or readable image. Please provide another file.",
            )

        # Calculate sharpness / blur score
        blur_score = cls._compute_sharpness_score(np_img)
        is_blurry = blur_score < threshold

        if is_blurry:
            return ImageQualityAssessment(
                is_low_quality=True,
                blur_score=round(blur_score, 2),
                width=width,
                height=height,
                megapixels=mp,
                rejection_reason="IMAGE_TOO_BLURRY",
                clarification_message="The uploaded image is blurry or illegible. Please upload a clearer screenshot or document.",
            )

        return ImageQualityAssessment(
            is_low_quality=False,
            blur_score=round(blur_score, 2),
            width=width,
            height=height,
            megapixels=mp,
            rejection_reason=None,
            clarification_message=None,
        )

    @classmethod
    def _compute_sharpness_score(cls, gray_array: np.ndarray) -> float:
        """Compute variance of the Laplacian to evaluate sharpness."""
        if cv2 is not None:
            laplacian = cv2.Laplacian(gray_array, cv2.CV_64F)
            return float(laplacian.var())
        else:
            # Fallback high-pass filter variance using numpy gradients
            gy, gx = np.gradient(gray_array.astype(np.float64))
            gnorm = np.sqrt(gx**2 + gy**2)
            return float(np.var(gnorm))
