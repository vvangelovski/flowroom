"""Run with comparison on PYTHONPATH and Backroom + Frontroom installed."""

from django.conf import settings


def main():
    import django

    settings.configure(
        SECRET_KEY="demo",
        INSTALLED_APPS=[
            "django.contrib.contenttypes",
            "django.contrib.auth",
            "wagtail",
            "taggit",
            "modelcluster",
            "backroom",
            "frontroom",
        ],
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
        STATIC_URL="/static/",
    )
    django.setup()
    from policies import build

    from flowroom import Rooms, Store, Team
    from flowroom.samples import example

    with Store() as db:
        rooms = Rooms(db)
        for name, seat, facts in [
            ("maintenance", "safety", {"repairs": 4, "urgent": True}),
            ("purchase", "director", {"cents": 200, "high": True}),
        ]:
            s = rooms.decisionroom(
                name,
                example("procurement" if name == "purchase" else name),
                build(name, 1),
                facts,
                now=0,
                project=(lambda route: {"high": route == "safety"})
                if name == "maintenance"
                else None,
            )
            assert s.data["facts"]["route"] == seat
            desk = Team({seat: frozenset(["Ada"])}).desk(db, now=0)
            assert rooms.backroom(desk, "Ada", seat)[0]["run"].raw == name
            block = rooms.frontroom(desk, lambda r: r, seat)
            assert block.get_records(None, "Ada")[0]["run"] == name
            assert not block.get_records(None, "Bob")
            assert not block.get_records(None, None)
    print("Decisionroom, Backroom and Frontroom checked in both domains")


if __name__ == "__main__":
    main()
