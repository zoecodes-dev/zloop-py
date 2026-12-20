from pathlib import Path

import zloop
from zloop.core import paths
from zloop.session import launch

TEMPLATE = Path(zloop.__file__).parent / "templates" / "roles.example.toml"


def test_example_roles_launch():
    paths.roles_file().write_text(TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")
    assert launch.always_on() == ["lead", "worker1", "worker2", "worker3", "research", "design", "run"]
    for role in [*launch.always_on(), "review"]:
        assert f" -n {role}" in launch.line_for(role)
