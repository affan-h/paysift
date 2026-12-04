"""PaySift: payment risk analytics for internal audit.

Upload a file of outgoing payments, map it to a standard structure, check data
quality, clean vendor names, run classic audit analytics tests and get a
risk-ranked list of vendors to review first.
"""

from paysift.config import AnalysisConfig
from paysift.pipeline import AnalysisResult, run_analysis

__all__ = ["AnalysisConfig", "AnalysisResult", "run_analysis"]
__version__ = "1.0.0"
