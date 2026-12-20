"""Windows 쪽 Claude 세션과 win/ 파일로 묻고 답함(WSL). 회신_win세션_<날짜>_<역할>_… 은 watch 가 잡음."""
from . import send


def question(sender, topic):
    base = send.root() / "win"
    base.mkdir(parents=True, exist_ok=True)
    return base / send.fit_name(f"질의_win세션_{send.today()}_{send.reserve('win')}_{sender}_", topic)
