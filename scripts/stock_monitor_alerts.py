"""Small import bridge for the stock-monitor/alerts package."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stock-monitor" / "alerts"))
from delivery import process as process_alerts
