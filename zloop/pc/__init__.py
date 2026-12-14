"""PC 환경. OS 가 다른 부분은 wsl.py·macos.py 가 같은 이름으로 냄."""
import sys


def host():
    if sys.platform == "darwin":
        from . import macos
        return macos
    from . import wsl
    return wsl
