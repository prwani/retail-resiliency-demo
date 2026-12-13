import importlib.util
import unittest
from pathlib import Path


class PersonalDataGuardTests(unittest.TestCase):
    def test_tracked_files_have_no_personal_data(self):
        path = Path(__file__).resolve().parent.parent / "scripts" / "check-personal-data.py"
        spec = importlib.util.spec_from_file_location("check_personal_data", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.scan(), [])


if __name__ == "__main__":
    unittest.main()
