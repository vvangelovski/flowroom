"""Write the finite evidence transcript to stdout."""

import json

from . import hazards, lineage, orders, panels, upgrades


def main() -> None:
    evidence = panels.run()
    evidence.update(
        signals=panels.signals(),
        order=orders.run(),
        migrations=upgrades.run(),
        hazards=hazards.run(),
        lineage=lineage.run(),
    )
    for name, group in evidence.items():
        for i, row in enumerate(group if isinstance(group, list) else [group]):
            print(
                json.dumps(
                    {"group": name, "id": i, **row}, sort_keys=True, separators=(",", ":")
                )
            )


if __name__ == "__main__":
    main()
