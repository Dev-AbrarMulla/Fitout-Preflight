import sys
from pathlib import Path

# Make `import rules` work however pytest is started.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
