import sys
import tempfile
import unittest
from pathlib import Path
from verify_backup import verify


class BackupTest(unittest.TestCase):
    def test_read_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = (Path(tmp) / n for n in ("a", "b"))
            table = gen.PartitionTable.from_csv("factory,app,factory,0x10000,0x10000,\n")
            data = bytearray(b"\xff" * 0x20000)
            data[0x8000:0x8c00] = table.to_binary()
            data[0x10000] = 0xe9
            a.write_bytes(data)
            b.write_bytes(data)
            self.assertFalse(verify(a, b, len(data), 0x8000, gen)["restore_tested"])
            with self.assertRaises(ValueError):
                verify(a, a, len(data), 0x8000, gen)
            for invalid in (data[:-1], data[:-1] + b"x"):
                b.write_bytes(invalid)
                with self.assertRaises(ValueError):
                    verify(a, b, len(data), 0x8000, gen)
            data[0x8004] ^= 1
            a.write_bytes(data)
            b.write_bytes(data)
            with self.assertRaises(gen.InputError):
                verify(a, b, len(data), 0x8000, gen)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(sys.argv.pop()) / "components/partition_table"))
    import gen_esp32part as gen
    unittest.main()
