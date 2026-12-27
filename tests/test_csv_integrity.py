"""Synthetic CSV export fixtures; no market/provider/account imports."""
import ast
import csv
from dataclasses import asdict, dataclass
from datetime import datetime
import os
import stat
from pathlib import Path
import tempfile
from typing import List, Optional
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'narrative_watch_v4.py'


@dataclass
class FixtureRow:
    label: str
    value: str


@dataclass
class InvalidFixtureRow:
    label: str
    value: str
    extra: str


def exporter():
    tree = ast.parse(SOURCE.read_text())
    node = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'export_csv')
    namespace = {'__name__': __name__, 'List': List, 'Optional': Optional, 'Row': FixtureRow,
                 'Path': Path, 'datetime': datetime, 'csv': csv, 'asdict': asdict, 'os': os, 'tempfile': tempfile}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), 'exec'), namespace)
    return namespace['export_csv']


class CsvIntegrityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.previous_cwd = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.previous_cwd)
        self.path = self.root / 'sample.csv'
        self.export = exporter()

    def test_partial_serialization_failure_preserves_previous_file(self):
        previous = 'previous synthetic content\n'
        self.path.write_text(previous, encoding='utf-8')
        with self.assertRaises(ValueError):
            self.export([FixtureRow('one', 'sample'), InvalidFixtureRow('two', 'sample', 'extra')], self.path)
        self.assertEqual(self.path.read_text(), previous)
        self.assertEqual(set(self.root.iterdir()), {self.path})

    def test_replace_failure_preserves_previous_file_and_cleans_temp(self):
        self.path.write_text('previous synthetic content\n', encoding='utf-8')
        with patch.object(os, 'replace', side_effect=OSError('synthetic publish failure')):
            with self.assertRaises(OSError):
                self.export([FixtureRow('sample', 'value')], self.path)
        self.assertEqual(self.path.read_text(), 'previous synthetic content\n')
        self.assertEqual(set(self.root.iterdir()), {self.path})

    def test_destination_symlink_does_not_modify_unrelated_target(self):
        unrelated = self.root / 'unrelated.txt'
        unrelated.write_text('keep original')
        self.path.symlink_to(unrelated)
        self.export([FixtureRow('sample', 'value')], self.path)
        self.assertEqual(unrelated.read_text(), 'keep original')
        self.assertFalse(self.path.is_symlink())

    def test_successful_csv_roundtrip_without_extra_directory(self):
        self.assertEqual(self.export([FixtureRow('sample, comma', 'unicode ✓')], self.path), self.path)
        with self.path.open(encoding='utf-8', newline='') as stream:
            self.assertEqual(list(csv.DictReader(stream)), [{'label': 'sample, comma', 'value': 'unicode ✓'}])
        self.assertEqual(set(self.root.iterdir()), {self.path})
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)


if __name__ == '__main__':
    unittest.main()
