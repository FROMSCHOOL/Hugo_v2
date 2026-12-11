"""Unit tests for the central brain spine (config/, bus/, memory/, simulators/)."""

import unittest

from simulators.dry_runs import run_all_dry_runs


class TestCentralBrainSpine(unittest.IsolatedAsyncioTestCase):
    async def test_all_four_dry_runs(self) -> None:
        await run_all_dry_runs()


if __name__ == "__main__":
    unittest.main()
