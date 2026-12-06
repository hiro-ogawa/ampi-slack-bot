import pathlib
import re
from dataclasses import dataclass

import yaml


@dataclass
class Member:
    employee_id: int
    slack_user_id: str


@dataclass
class SafetyCheck:
    channel_id: str
    members: list[Member]


@dataclass
class Settings:
    safety_check: SafetyCheck


def load_settings() -> Settings:
    with open("settings.yaml") as f:
        data = yaml.safe_load(f)
    sc = data["safety_check"]
    return Settings(
        safety_check=SafetyCheck(
            channel_id=sc["channel_id"],
            members=[Member(**m) for m in sc["members"]],
        )
    )


settings = load_settings()


def gen_example():
    text = pathlib.Path("settings.yaml").read_text()
    text = re.sub(r"(?<=: )\S+", "XXXXXXXXX", text)
    pathlib.Path("settings.example.yaml").write_text(text)
    print("Generated settings.example.yaml")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--gen-example", action="store_true")
    args = parser.parse_args()
    if args.gen_example:
        gen_example()
