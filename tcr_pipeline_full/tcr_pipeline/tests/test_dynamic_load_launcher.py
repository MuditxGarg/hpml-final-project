"""Regression coverage for the cluster launcher's hardware discovery."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

SPEC = importlib.util.spec_from_file_location(
    'dynamic_load_launcher', Path(__file__).resolve().parents[3] / 'cluster/run_dynamic_load.py')
launcher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(launcher)

BARE_UUID = '486dead2-0849-96f5-3f15-171451256fee'


@pytest.mark.parametrize('torch_uuid', [BARE_UUID, UUID(BARE_UUID), 'GPU-' + BARE_UUID])
def test_hardware_discovery_uses_nvidia_uuid_format(monkeypatch, torch_uuid):
    calls = []
    def query(command, **kwargs):
        calls.append(command)
        assert command == ['nvidia-smi', '--id=GPU-' + BARE_UUID,
                           '--query-gpu=driver_version', '--format=csv,noheader']
        return '580.95.05\n'
    monkeypatch.setattr(launcher.subprocess, 'check_output', query)
    gpu = SimpleNamespace(uuid=torch_uuid, name='RTX A6000', total_memory=48 * 2**30)
    hardware = launcher.gpu_hardware(gpu)
    assert len(calls) == 1
    assert hardware['uuid'] == 'GPU-' + BARE_UUID
    assert hardware['driver'] == '580.95.05'
