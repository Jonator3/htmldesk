# So that a single file can be run too (python -m unittest tests.test_docs): the tests import
# their shared helper, examples_loader, from this folder.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
